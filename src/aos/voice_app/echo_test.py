"""`run.py voice-test --echo`: how much of the voice's own sound reaches the mic here.

Plays a phrase on the speaker and listens through the mic, then says how late the echo
arrives, how much the canceller takes off and whether the voice would have interrupted
itself. Stay quiet meanwhile. The audio lives in memory only.
"""

from __future__ import annotations

import io
import math
import time
import wave
from typing import Any

from aos.voice_app.audio import AudioUnavailable, Microphone, Speaker
from aos.voice_app.barge import Interrupter
from aos.voice_app.echo import Cleaned, EchoStage
from aos.voice_app.tools import ServiceApi
from aos.voice_app.wake import SAMPLE_RATE

OUT_RATE = 24_000
PHRASE = (
    "This is a test of the echo canceller. Please stay quiet for a few seconds while I "
    "speak, so that I can measure how much of my own voice comes back to the microphone."
)
QUIET_S = 1.0
SETTLE_S = 1.0
MAX_DELAY_S = 1.0


def synthetic(seconds: float = 8.0) -> bytes:
    """Speech-like sound at 24 kHz, for when the service's voice cannot be asked."""
    import numpy as np

    t = np.arange(int(OUT_RATE * seconds)) / OUT_RATE
    pitch = 140 + 30 * np.sin(2 * math.pi * 0.7 * t)
    angle = 2 * math.pi * np.cumsum(pitch) / OUT_RATE
    tone = sum(np.sin(k * angle) / k for k in range(1, 20))
    syllables = np.clip(np.sin(2 * math.pi * 3.3 * t), 0, None) ** 0.5
    return bytes((tone * syllables * 5000).astype(np.int16).tobytes())


def phrase(api: Any) -> bytes:
    """The phrase in the service's voice as 24 kHz mono, else the synthetic sound."""
    import numpy as np

    try:
        with wave.open(io.BytesIO(api.speak(PHRASE)), "rb") as wav:
            rate, channels = wav.getframerate(), wav.getnchannels()
            samples = np.frombuffer(wav.readframes(wav.getnframes()), np.int16)[::channels]
        count = int(len(samples) * OUT_RATE / rate)
        at = np.arange(count) * rate / OUT_RATE
        return bytes(np.interp(at, np.arange(len(samples)), samples).astype(np.int16).tobytes())
    except Exception as failure:  # no service, or not a WAV: still measurable
        print(f"  the service's voice is not available ({failure}); playing a test sound")
        return synthetic()


def delay_of(heard: Any, sent: Any) -> float:
    """Seconds by which `sent` shows up in `heard` (both 16 kHz), by cross-correlation."""
    import numpy as np

    size = 1 << (len(heard) + len(sent)).bit_length()
    mixed = np.fft.rfft(heard, size) * np.conj(np.fft.rfft(sent, size))
    found = np.fft.irfft(mixed, size)[: int(MAX_DELAY_S * SAMPLE_RATE)]
    return float(np.argmax(np.abs(found))) / SAMPLE_RATE


def level_db(samples: Any) -> float:
    import numpy as np

    power = float(np.mean(samples.astype(np.float64) ** 2)) if len(samples) else 0.0
    return 10 * math.log10(max(power, 1.0))


def report(raw: bytes, cleaned: bytes, sent: bytes, start: int) -> dict[str, float]:
    """The figures from what was recorded; `start` is the mic sample when playing began."""
    import numpy as np

    near = np.frombuffer(raw, np.int16)
    clean = np.frombuffer(cleaned, np.int16)
    played = np.frombuffer(sent, np.int16).astype(np.float64)
    at = np.arange(int(len(played) * SAMPLE_RATE / OUT_RATE)) * OUT_RATE / SAMPLE_RATE
    reference = np.interp(at, np.arange(len(played)), played)
    delay = delay_of(near[start:].astype(np.float64), reference)
    begin = start + int((delay + SETTLE_S) * SAMPLE_RATE)
    end = min(len(clean), start + int(delay * SAMPLE_RATE) + len(reference))
    return {
        "delay_ms": delay * 1000,
        "room_db": level_db(near[:start]),
        "echo_db": level_db(near[begin:end]),
        "left_db": level_db(clean[begin:end]),
    }


def measure(speaker: Speaker, stage: EchoStage, sound: bytes, device: str) -> None:
    raw: list[bytes] = []
    cleaned: list[bytes] = []
    hits = 0
    interrupter = Interrupter(700.0)

    def through(chunk: bytes) -> bytes:
        raw.append(chunk)
        return stage.capture(chunk)

    def keep(chunk: bytes) -> None:
        nonlocal hits
        if isinstance(chunk, Cleaned):
            cleaned.append(bytes(chunk))
            hits += interrupter.feed(chunk.frames)

    mic = Microphone(keep)
    mic.through = through
    stage.mic_latency_s = lambda: mic.latency_s
    speaker.tap = stage.played
    speaker.open()
    try:
        mic.open(device)
        stage.start(speaker.latency_s)
        time.sleep(QUIET_S)
        start = sum(len(c) for c in raw) // 2
        speaker.play(sound)
        time.sleep(len(sound) / 2 / OUT_RATE + MAX_DELAY_S)
    finally:
        stage.stop()
        mic.close()
        speaker.close()
    found = report(b"".join(raw), b"".join(cleaned), sound, start)
    print(f"  stream latency: speaker {speaker.latency_s * 1000:.0f} ms, "
          f"mic {mic.latency_s * 1000:.0f} ms")  # fmt: skip
    print(f"  echo delay measured: {found['delay_ms']:.0f} ms")
    print(f"  room {found['room_db']:.0f} dB, echo {found['echo_db']:.0f} dB, "
          f"after cancelling {found['left_db']:.0f} dB")  # fmt: skip
    print(f"  echo reduced by {found['echo_db'] - found['left_db']:.0f} dB")
    print(f"  the voice would have interrupted itself {hits} times")


def run(api_base: str, device: str = "") -> int:
    stage = EchoStage()
    if not stage.available:
        print(f"  {stage.problem}")
        return 1
    try:
        sound = phrase(ServiceApi(api_base))
        print("  Playing now. Stay quiet.")
        measure(Speaker(), stage, sound, device)
    except AudioUnavailable as failure:
        print(f"  {failure}")
        return 1
    return 0
