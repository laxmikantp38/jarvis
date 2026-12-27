"""Echo cancellation and noise suppression for the desk mic, and what it hears in each chunk.

The far end is what the speaker really played (`played`, on the output thread: 24 kHz,
zeros when silent), resampled to 16 kHz and queued; each mic chunk takes the same number of
samples, so the two stay in step. `capture` runs on the mic's thread, the only one that
touches the processor. Nothing is written anywhere. Without the package, or if it fails,
`available` is False and the voice keeps the half-duplex gate.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aos.voice_app.wake import SAMPLE_RATE

log = logging.getLogger(__name__)

FRAME = 160
"""10 ms at 16 kHz, the processor's frame."""
CUSHION_MAX = SAMPLE_RATE * 3 // 10
"""Far-end audio queued beyond this is old: the oldest is dropped."""
PITCH_WINDOW = 480
PITCH_LAGS = (40, 267)
"""60 to 400 Hz, the range of a speaking voice."""
PITCHED = 0.4
FAR_SILENT = 100.0
PITCH_FROM = 200.0
"""Quieter frames are not checked for pitch, to spare the processor."""
SETTLE_FRAMES = 50
"""Echo frames the canceller needs after it starts before a voice over it is believed."""


@dataclass(frozen=True, slots=True)
class Heard:
    """What one 10 ms frame of the cleaned mic holds."""

    level: float
    speech: float
    pitched: bool
    settling: bool
    """The speaker is playing and the canceller has not learnt the room yet."""


class Cleaned(bytes):
    """A mic chunk after echo cancellation, with what each of its frames held."""

    frames: tuple[Heard, ...] = ()


Build = Callable[[int], Any]


def _build(delay_ms: int) -> Any:
    from pywebrtc_audio import AudioProcessor

    return AudioProcessor(
        sample_rate=SAMPLE_RATE,
        echo_cancellation=True,
        noise_suppression=True,
        high_pass_filter=True,
        stream_delay_ms=delay_ms,
    )


class EchoStage:
    def __init__(self, build: Build = _build) -> None:
        self.problem = ""
        self.on_fail: Callable[[str], None] = lambda _problem: None
        self.mic_latency_s: Callable[[], float] = lambda: 0.0
        self._build = build
        self._processor: Any = None
        self._np: Any = None
        self._lock = threading.Lock()
        self._far_lock = threading.Lock()
        self.active = False
        try:
            import numpy

            self._np = numpy
            self._processor = build(0)
        except Exception as failure:  # not installed, or it cannot run here
            self._fail(failure)

    @property
    def available(self) -> bool:
        return self._processor is not None

    def _fail(self, failure: BaseException) -> None:
        self.problem = f"No echo cancellation ({failure}); the mic waits while the voice plays"
        self._processor, self.active = None, False
        log.warning("%s", self.problem)
        with contextlib.suppress(Exception):
            self.on_fail(self.problem)

    def start(self, out_latency_s: float) -> None:
        """A talk begins: a fresh filter, told how late the echo arrives."""
        if self._processor is None:
            return
        np = self._np
        delay = int((out_latency_s + self.mic_latency_s()) * 1000)
        with self._lock:
            try:
                self._processor = self._build(delay)
            except Exception as failure:
                self._fail(failure)
                return
            with self._far_lock:
                self._far = np.zeros(0, np.int16)
                self._odd = np.zeros(0, np.float32)
            self._near = np.zeros(0, np.int16)
            self._history = np.zeros(PITCH_WINDOW, np.float32)
            self._echo_frames = 0
            self.active = True

    def stop(self) -> None:
        with self._lock:
            self.active = False

    def played(self, pcm: bytes) -> None:
        """What the speaker just played (24 kHz), silence included."""
        if not self.active:
            return
        np = self._np
        with self._far_lock:
            samples = np.concatenate((self._odd, np.frombuffer(pcm, np.int16).astype(np.float32)))
            whole = len(samples) // 3 * 3  # 3 samples in give 2 out
            self._odd = samples[whole:]
            three = samples[:whole].reshape(-1, 3)
            two = np.empty((len(three), 2), np.float32)
            two[:, 0] = three[:, 0]
            two[:, 1] = (three[:, 1] + three[:, 2]) / 2
            self._far = np.concatenate((self._far, two.ravel().astype(np.int16)))[-CUSHION_MAX:]

    def _take_far(self, count: int) -> Any:
        np = self._np
        with self._far_lock:
            taken, self._far = self._far[:count], self._far[count:]
        # Short: silence goes in front, which leaves a cushion for the next chunk.
        return np.concatenate((np.zeros(count - len(taken), np.int16), taken))

    def capture(self, pcm: bytes) -> bytes:
        """The mic chunk, cleaned while a talk is on; untouched otherwise."""
        if not self.active:
            return pcm
        with self._lock:
            if self._processor is None:
                return pcm
            try:
                return self._process(pcm)
            except Exception as failure:  # never take the voice down
                self._fail(failure)
                return pcm

    def _process(self, pcm: bytes) -> Cleaned:
        np = self._np
        near = np.concatenate((self._near, np.frombuffer(pcm, np.int16)))
        whole = len(near) // FRAME * FRAME
        self._near = near[whole:]  # carried to the next chunk
        far = self._take_far(whole)
        out, frames = [], []
        for start in range(0, whole, FRAME):
            reference = far[start : start + FRAME]
            clean = self._processor.process(near[start : start + FRAME], reference)
            out.append(clean)
            frames.append(self._judge(clean, reference))
        chunk = Cleaned(np.concatenate(out).tobytes() if out else b"")
        chunk.frames = tuple(frames)
        return chunk

    def _judge(self, clean: Any, reference: Any) -> Heard:
        np = self._np
        frame = clean.astype(np.float32)
        level = float(np.sqrt(np.mean(frame * frame)))
        self._history = np.concatenate((self._history[FRAME:], frame))
        playing = float(np.abs(reference).mean()) > FAR_SILENT
        if playing:
            self._echo_frames += 1
        return Heard(
            level,
            float(self._processor.speech_probability),
            level >= PITCH_FROM and self._pitched(),
            playing and self._echo_frames <= SETTLE_FRAMES,
        )

    def _pitched(self) -> bool:
        """Whether the last 30 ms repeat at a voice's pitch: a cough or a click does not."""
        np = self._np
        window = self._history - self._history.mean()
        spectrum = np.fft.rfft(window, 1024)
        power = (spectrum * spectrum.conj()).real
        # Above 1 kHz mostly noise: left out, so a voice's pitch stands out.
        power[64:] *= 0.1
        power[:4] = 0.0
        auto = np.fft.irfft(power)
        if auto[0] <= 0:
            return False
        lags = np.arange(*PITCH_LAGS)
        # each lag overlaps less of the window: scaled back up
        return bool(np.max(auto[lags] * PITCH_WINDOW / (PITCH_WINDOW - lags)) / auto[0] > PITCHED)
