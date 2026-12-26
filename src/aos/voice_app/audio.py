"""Mic and speaker through `sounddevice` (PortAudio), and the echo gate between them.

The mic is 16 kHz mono 16-bit in 1024-sample chunks (Live's input format); the speaker plays
Live's 24 kHz mono 16-bit output. Turning the mic off closes its stream entirely. Nothing is
written to disk. `sounddevice` is imported on first use, so a missing PortAudio library is
reported with the command that installs it rather than a traceback.
"""

from __future__ import annotations

import io
import sys
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aos.voice_app.wake import BLOCK_SAMPLES, SAMPLE_RATE, rms

OUTPUT_RATE = 24_000
OUTPUT_BLOCK = 1024
LINUX_HINT = "sudo apt install libportaudio2"
NO_MIC = "no microphone found"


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


class Microphone:
    """Opens a 16 kHz input stream and hands each chunk to `on_chunk` (on PortAudio's thread)."""

    def __init__(self, on_chunk: Callable[[bytes], None]) -> None:
        self._on_chunk = on_chunk
        self._stream: Any = None

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    def open(self) -> None:
        if self._stream is not None:
            return
        sd = sound_device()
        try:
            sd.query_devices(kind="input")
        except Exception as missing:  # PortAudio says there is no default input device
            raise AudioUnavailable(NO_MIC) from missing

        def callback(data: Any, _frames: int, _time: Any, _status: Any) -> None:
            self._on_chunk(bytes(data))

        try:
            stream = sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=BLOCK_SAMPLES,
                callback=callback,
            )
            stream.start()
        except Exception as failure:  # PortAudioError and friends
            raise AudioUnavailable(f"The microphone could not be opened ({failure}).") from failure
        self._stream = stream

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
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

    def open(self) -> None:
        if self._stream is not None:
            return
        sd = sound_device()
        try:
            stream = sd.RawOutputStream(
                samplerate=OUTPUT_RATE,
                channels=1,
                dtype="int16",
                blocksize=OUTPUT_BLOCK,
                callback=self._fill,
            )
            stream.start()
        except Exception as failure:
            raise AudioUnavailable(f"The speaker could not be opened ({failure}).") from failure
        if not self._measured:
            self.latency_s = float(stream.latency or 0.0)
            self._measured = True
        self._stream = stream

    def _fill(self, out: Any, frames: int, _time: Any, _status: Any) -> None:
        wanted = frames * 2
        with self._lock:
            chunk = bytes(self._buffer[:wanted])
            del self._buffer[:wanted]
        if chunk:
            self.level = rms(chunk)
            self._was_playing = True
        elif self._was_playing:
            self.level = 0.0
            self._was_playing = False
            self._ended_at = time.monotonic()
        out[: len(chunk)] = chunk
        out[len(chunk) :] = b"\x00" * (wanted - len(chunk))

    def play(self, pcm: bytes) -> None:
        with self._lock:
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
        play_wav(data)

    def close(self) -> None:
        self.clear()
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()


def play_wav(data: bytes) -> None:
    """Play a whole WAV file (the fallback voice) and wait for it to finish."""
    sd = sound_device()
    with wave.open(io.BytesIO(data), "rb") as wav:
        rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
        frames = wav.readframes(wav.getnframes())
    if width != 2:  # noqa: PLR2004 - 16-bit is all the service produces
        raise AudioUnavailable("the spoken reply was not 16-bit audio")
    with sd.RawOutputStream(samplerate=rate, channels=channels, dtype="int16") as stream:
        stream.write(frames)
