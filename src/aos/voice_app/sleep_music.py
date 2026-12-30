"""Soft music under a bedtime or business story: a warm slow pad and a few far piano notes.

It is made here with sums of sines, so there is no file and nobody's rights in it. One minute
that joins its own end is worked out in the background when a story starts (a few seconds on a
busy computer; the story does not wait for it) and let go when the talk closes. The speaker
mixes it in (`Speaker.under`), so the echo canceller hears it too and takes it out of the mic.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

RATE = 24_000
CHORD_S = 8
CHORDS = (
    (130.81, 196.00, 246.94, 329.63),  # C major 7
    (110.00, 164.81, 196.00, 261.63),  # A minor 7
    (87.31, 174.61, 220.00, 329.63),  # F major 7
    (98.00, 146.83, 220.00, 293.66),  # G, open
)
ROUNDS = 2
NOTES = (
    (1.0, 659.26), (4.5, 587.33), (9.5, 523.25), (13.0, 392.00), (17.5, 440.00), (21.0, 523.25),
    (26.0, 392.00), (33.5, 783.99), (37.0, 659.26), (42.0, 523.25), (50.0, 440.00),
    (54.5, 392.00), (59.0, 293.66),
)  # fmt: skip
"""Second and pitch of each piano note: slow, few, and never on a beat."""
ROOM_S = 2.5
LOUDNESS = 520.0
"""RMS of 32767: far under a voice (about 3000), so every word stays clear."""
FADE_IN_S = 5.0
FADE_OUT_S = 8.0


def compose() -> Any:
    """The loop as float32 samples. Everything is added round the end, so it has no seam."""
    length = RATE * CHORD_S * len(CHORDS) * ROUNDS
    loop = np.zeros(length, np.float32)

    def add(at_s: float, sound: Any) -> None:
        where = (int(at_s * RATE) + np.arange(len(sound))) % length
        loop[where] += sound

    span = np.arange(RATE * CHORD_S * 2, dtype=np.float32) / RATE
    swell = np.sin(np.pi * span / (CHORD_S * 2)) ** 2  # each chord melts into the next
    for turn in range(len(CHORDS) * ROUNDS):
        for pitch in CHORDS[turn % len(CHORDS)]:
            for detune, share in ((0.998, 0.5), (1.002, 0.5), (2.0, 0.08)):
                wave = np.sin(2 * np.pi * pitch * detune * span + turn)
                add(turn * CHORD_S, swell * share * wave * (130 / pitch) ** 0.5)
    ring = np.arange(RATE * 4, dtype=np.float32) / RATE
    for at_s, pitch in NOTES:
        touch = np.minimum(ring / 0.03, 1.0) * np.exp(-ring * 1.3)
        add(at_s, 0.5 * touch * np.sin(2 * np.pi * pitch * ring))
        add(at_s, 0.08 * touch**2 * np.sin(4 * np.pi * pitch * ring))
    tail = np.arange(int(RATE * ROOM_S), dtype=np.float32) / RATE
    noise = np.random.default_rng(7).standard_normal(len(tail)).astype(np.float32)
    room = np.convolve(noise, np.ones(12, np.float32) / 12, "same") * np.exp(-tail * 2.5)
    room *= 0.7 / np.sqrt(np.sum(room**2))
    wet = np.fft.irfft(np.fft.rfft(loop) * np.fft.rfft(room, length), length)
    mixed = loop + wet
    return (mixed * (LOUDNESS / np.sqrt(np.mean(mixed**2)))).astype(np.float32)


class SleepMusic:
    """Plays the loop under whatever the speaker plays, fading in and out."""

    def __init__(self, loop: Any = None) -> None:
        self._loop = loop
        self._at = 0
        self._gain = 0.0
        self._target = 1.0
        self._step = 1.0 / (FADE_IN_S * RATE)
        if loop is None:
            threading.Thread(target=self._prepare, name="sleep-music", daemon=True).start()

    def _prepare(self) -> None:
        try:
            self._loop = compose()
        except Exception:  # the story is told without it
            log.warning("the sleep music could not be made", exc_info=True)

    @property
    def leaving(self) -> bool:
        return self._target == 0.0

    def fade_out(self, seconds: float = FADE_OUT_S) -> None:
        self._target, self._step = 0.0, 1.0 / (seconds * RATE)

    def fade_in(self) -> None:
        self._target, self._step = 1.0, 1.0 / (FADE_IN_S * RATE)

    def mix(self, voice: bytes, volume: float) -> bytes:
        """`voice` (silence included) with the music under it; called on the sound thread."""
        if self._loop is None or self._gain == self._target == 0.0:
            return voice
        count = len(voice) // 2
        ramp = np.arange(1, count + 1, dtype=np.float32) * self._step
        if self._target > self._gain:
            gains = np.minimum(self._gain + ramp, self._target)
        else:
            gains = np.maximum(self._gain - ramp, self._target)
        music = self._loop[(self._at + np.arange(count)) % len(self._loop)] * gains * volume
        self._at = (self._at + count) % len(self._loop)
        self._gain = float(gains[-1]) if count else self._gain
        both = np.frombuffer(voice, np.int16).astype(np.float32) + music
        return bytes(np.clip(both, -32768, 32767).astype(np.int16).tobytes())
