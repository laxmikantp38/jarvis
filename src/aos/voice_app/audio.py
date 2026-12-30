"""Mic and speaker through `sounddevice` (PortAudio), and the echo gate between them.

The mic is 16 kHz mono 16-bit in 1024-sample chunks (Live's input format); the speaker plays
Live's 24 kHz mono 16-bit output. Turning the mic off closes its stream entirely. Nothing is
written to disk; recovery of a lost mic is `mic_watch`. `sounddevice` is imported on first
use, so a missing PortAudio library is reported with the command that installs it rather than
a traceback.
"""

from __future__ import annotations

import io
import logging
import sys
import threading
import time
import wave
from array import array
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aos.voice_app.dc import DcBlocker, HumFilter
from aos.voice_app.wake import BLOCK_SAMPLES, SAMPLE_RATE, rms

log = logging.getLogger(__name__)

OUTPUT_RATE = 24_000
OUTPUT_BLOCK = 1024
OUTPUT_LATENCY_S = 0.2
"""The least the sound device keeps ready. A Mac's own default is about a hundredth of a second,
so the voice broke up whenever Python was busy for a moment; Windows keeps about this much."""
RESERVE_S = 0.2
"""Speech gathered before it starts, and again after it ran dry: the stream comes in uneven
pieces, and one short wait is better than a hole in the middle of every word."""
RESERVE_BYTES = int(OUTPUT_RATE * RESERVE_S) * 2
RESERVE_WAIT_S = 0.3
"""A short answer never fills the reserve: it is played after this long anyway."""
LINUX_HINT = "sudo apt install libportaudio2"
NO_MIC = "no microphone found"
SILENT_RMS = 5.0
"""A working mic in a quiet room is above this once its offset is taken out."""
PORTAUDIO = threading.RLock()
"""Held while a stream opens or a whole reply plays, so a device rescan never cuts one off."""


class AudioUnavailable(RuntimeError):
    """No usable audio library or device; the message says what to do."""


def sound_device() -> Any:
    try:
        import sounddevice
    except (OSError, ImportError) as missing:
        hint = f" Install it with: {LINUX_HINT}" if sys.platform.startswith("linux") else ""
        raise AudioUnavailable(f"The PortAudio audio library is missing.{hint}") from missing
    return sounddevice


@dataclass
class EchoGate:
    """Whether a mic chunk may go to the live session while the voice is (or just was) playing.

    While the voice plays, nothing is sent unless barge-in is enabled and the owner is really
    speaking (loud, near the mic). After playback a tail of the measured output latency plus
    `tail_s` is kept; real speech above the barge threshold ends the tail early.
    """

    tail_s: float = 0.25
    latency_s: float = 0.0
    barge_in: bool = False
    barge_threshold: float = 2500.0

    @property
    def total_tail_s(self) -> float:
        return self.latency_s + self.tail_s

    def allows(self, level: float, playing: bool, since_end_s: float) -> bool:
        loud = level >= self.barge_threshold
        if playing:
            return self.barge_in and loud
        if since_end_s < self.total_tail_s:
            return loud
        return True


def _inputs(sd: Any) -> list[tuple[int, str]]:
    """(index, name) of each input of the default host system, so no device is listed twice."""
    devices = list(sd.query_devices())
    try:
        host = sd.query_devices(kind="input")["hostapi"]
    except Exception:  # no default input: list them all
        host = None
    found: dict[str, int] = {}
    for index, device in enumerate(devices):
        if device["max_input_channels"] > 0 and host in (None, device["hostapi"]):
            found.setdefault(str(device["name"]), index)
    return [(index, name) for name, index in found.items()]


class Microphone:
    """Opens a 16 kHz input stream and hands each chunk to `on_chunk` (on PortAudio's thread)."""

    def __init__(self, on_chunk: Callable[[bytes], None]) -> None:
        self._on_chunk = on_chunk
        self._stream: Any = None
        self.last_chunk = 0.0
        """When audio last arrived (monotonic), for noticing a dead stream."""
        self.latency_s = 0.0
        self.through: Callable[[bytes], bytes] = lambda chunk: chunk
        """What each chunk goes through first (echo cancellation during a talk)."""
        self.sounded_at = 0.0
        """When real sound last arrived (monotonic), for noticing a silent mic."""
        self._dc = DcBlocker()
        self._hum = HumFilter()

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    @property
    def active(self) -> bool:
        """False once PortAudio has stopped or lost the stream."""
        try:
            return self._stream is not None and bool(self._stream.active)
        except Exception:
            return False

    def devices(self) -> list[str]:
        try:
            return [name for _index, name in _inputs(sound_device())]
        except Exception:
            return []

    def refresh(self) -> None:
        """Make PortAudio look at the devices again (it only does when it starts).

        Only with every stream closed: skipped while this one is open or a reply plays.
        """
        if self._stream is not None or not PORTAUDIO.acquire(blocking=False):
            return
        try:
            sd = sound_device()
            sd._terminate()
            sd._initialize()
        except Exception:
            log.debug("the audio devices could not be rescanned", exc_info=True)
        finally:
            PORTAUDIO.release()

    def open(self, device: str = "") -> None:
        """The named input, or the system default for ""."""
        if self._stream is not None:
            return
        sd = sound_device()
        try:
            if device:
                index = next(i for i, name in _inputs(sd) if name == device)
            else:
                index = None
                sd.query_devices(kind="input")
        except Exception as missing:  # not there, or PortAudio has no default input
            raise AudioUnavailable(f"{device} is not connected" if device else NO_MIC) from missing

        def callback(data: Any, _frames: int, _time: Any, _status: Any) -> None:
            self.deliver(bytes(data))

        self._dc.reset()
        self._hum.reset()
        try:
            with PORTAUDIO:
                stream = sd.RawInputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=BLOCK_SAMPLES,
                    device=index,
                    callback=callback,
                )
                stream.start()
        except Exception as failure:  # PortAudioError and friends
            raise AudioUnavailable(f"The microphone could not be opened ({failure}).") from failure
        self.last_chunk = time.monotonic()
        self.latency_s = float(getattr(stream, "latency", 0.0) or 0.0)
        self._stream = stream

    def deliver(self, data: bytes) -> None:
        """One chunk from the device: offset and hum are removed once, here, for every listener."""
        self.last_chunk = time.monotonic()
        clean = self._hum.process(self._dc.process(data))
        if rms(clean) >= SILENT_RMS:
            self.sounded_at = self.last_chunk
        self._on_chunk(self.through(clean))

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            except Exception:  # a vanished device may refuse to stop; it is closed anyway
                log.debug("the mic stream did not stop cleanly", exc_info=True)
            finally:
                stream.close()


class Speaker:
    """The desktop's `AudioPort` out side: a 24 kHz output stream fed from a buffer.

    `clear()` stops the voice at once; `play_wav()` plays a whole fallback reply on its own stream.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._lock = threading.Lock()
        self._stream: Any = None
        self.level = 0.0
        """Loudness of the chunk playing now, for the screen's speaking pulse."""
        self.latency_s = 0.0
        self._measured = False
        """The output latency is measured on the first open only, then kept for the process."""
        self._ended_at = 0.0
        self._was_playing = False
        self._gathering_since = 0.0
        """When the first piece of the reserve arrived; 0 while nothing is being gathered."""
        self.gaps = self.late = 0
        """Since it was opened: times the speech ran dry, and blocks the device missed."""
        self.volume = 1.0
        self.under: Callable[[bytes, float], bytes] | None = None
        """Mixes something soft under what is played (a bedtime story's music), until closed."""
        self.tap: Callable[[bytes], None] | None = None
        """Told what was just played, silence included (the echo canceller's far end)."""

    def open(self) -> None:
        if self._stream is not None:
            return
        sd = sound_device()
        self.gaps = self.late = 0
        try:
            with PORTAUDIO:
                stream = sd.RawOutputStream(
                    samplerate=OUTPUT_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=OUTPUT_BLOCK,
                    latency=_output_latency(sd),
                    callback=self._fill,
                )
                stream.start()
        except Exception as failure:
            raise AudioUnavailable(f"The speaker could not be opened ({failure}).") from failure
        if not self._measured:
            self.latency_s = float(stream.latency or 0.0)
            self._measured = True
        self._stream = stream

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    def _gathering(self) -> bool:
        """Whether the reserve is still filling (called with the lock held)."""
        if self._was_playing or not self._buffer:
            return False
        if len(self._buffer) >= RESERVE_BYTES:
            return False
        return time.monotonic() - self._gathering_since < RESERVE_WAIT_S

    def _fill(self, out: Any, frames: int, _time: Any, status: Any) -> None:
        wanted = frames * 2
        if status and getattr(status, "output_underflow", False):
            self.late += 1
        with self._lock:
            chunk = b"" if self._gathering() else bytes(self._buffer[:wanted])
            del self._buffer[: len(chunk)]
        if chunk:
            self.level = rms(chunk)
            self._was_playing = True
        elif self._was_playing:
            self.level = 0.0
            self._was_playing = False
            self._ended_at = time.monotonic()
        played = chunk + b"\x00" * (wanted - len(chunk))
        under = self.under
        if under is not None:
            played = under(played, self.volume)
        out[:] = played
        if self.tap is not None:
            self.tap(played)

    def play(self, pcm: bytes) -> None:
        pcm = scaled(pcm, self.volume)
        now = time.monotonic()
        with self._lock:
            if not self._buffer and not self._was_playing:
                self._gathering_since = now
                self.gaps += now - self._ended_at < RESERVE_WAIT_S
            self._buffer.extend(pcm)

    def clear(self) -> None:
        with self._lock:
            had = bool(self._buffer)
            self._buffer.clear()
        if had:
            self._ended_at = time.monotonic()
        self.level = 0.0

    @property
    def playing(self) -> bool:
        with self._lock:
            return bool(self._buffer) or self._was_playing

    def since_end_s(self) -> float:
        return time.monotonic() - self._ended_at if self._ended_at else 1e9

    def play_wav(self, data: bytes) -> None:
        play_wav(data, self.volume)

    def close(self) -> None:
        self.clear()
        self.under = None
        stream, self._stream = self._stream, None
        if stream is not None:
            if self.gaps or self.late:
                log.info(
                    "the voice ran dry %d times and the device waited %d times in this talk",
                    self.gaps,
                    self.late,
                )
            try:
                stream.stop()
            finally:
                stream.close()


def _output_latency(sd: Any) -> float:
    """The device's own comfortable latency, but never less than ours."""
    try:
        usual = float(sd.query_devices(kind="output")["default_high_output_latency"])
    except Exception:  # the device does not say
        usual = 0.0
    return max(usual, OUTPUT_LATENCY_S)


def scaled(pcm: bytes, volume: float) -> bytes:
    """16-bit audio made softer (the quiet hours)."""
    if volume >= 1.0:
        return pcm
    samples = array("h", pcm[: len(pcm) // 2 * 2])
    return array("h", (int(s * volume) for s in samples)).tobytes()


def play_wav(data: bytes, volume: float = 1.0) -> None:
    """Play a whole WAV file (the fallback voice) and wait for it to finish."""
    sd = sound_device()
    with wave.open(io.BytesIO(data), "rb") as wav:
        rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
        frames = wav.readframes(wav.getnframes())
    if width != 2:  # noqa: PLR2004 - 16-bit is all the service produces
        raise AudioUnavailable("the spoken reply was not 16-bit audio")
    with (
        PORTAUDIO,
        sd.RawOutputStream(
            samplerate=rate, channels=channels, dtype="int16", latency=_output_latency(sd)
        ) as out,
    ):
        out.write(scaled(frames, volume))
