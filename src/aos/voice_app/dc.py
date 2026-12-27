"""Takes a microphone's constant offset and mains hum out, before anything measures a level.

Some USB mics add a steady value to every sample, so silence reads as loud as quiet speech.
A one-pole high-pass at about 30 Hz removes it. A poorly shielded mic also picks up the 50 or
60 Hz of the mains, as loud as quiet speech; a steeper high-pass below the voice removes that.
Plain Python (no numpy on the idle path), with the state carried from chunk to chunk.
"""

from __future__ import annotations

import math
import sys
from array import array
from itertools import accumulate, pairwise

from aos.voice_app.wake import SAMPLE_RATE

CUTOFF_HZ = 30.0
POLE = 1.0 - 2.0 * math.pi * CUTOFF_HZ / SAMPLE_RATE

HUM_CUTOFF_HZ = 100.0
"""50 Hz drops by about 24 dB, 60 Hz by 18; a deep voice at 120 Hz loses 1 dB."""
_BUTTERWORTH_Q = (0.54119610, 1.30656296)
"""The two sections of a fourth-order Butterworth filter."""


class DcBlocker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """A newly opened stream: its first sample is taken as the starting offset."""
        self._last_in: int | None = None
        self._last_out = 0.0

    def process(self, pcm: bytes) -> bytes:
        samples = array("h")
        samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        if not samples:
            return pcm
        if sys.byteorder == "big":
            samples.byteswap()
        previous = samples[0] if self._last_in is None else self._last_in
        steps = [samples[0] - previous]
        steps += [b - a for a, b in pairwise(samples)]
        values = accumulate(steps, lambda out, step: POLE * out + step, initial=self._last_out)
        next(values)  # the carried value itself
        kept = list(values)
        self._last_in, self._last_out = samples[-1], kept[-1]
        out = array("h", [max(-32768, min(32767, round(v))) for v in kept])
        if sys.byteorder == "big":
            out.byteswap()
        return out.tobytes()


def _high_pass(q: float) -> tuple[float, float, float]:
    """(gain, a1, a2) of one section; its zeros are both at 0 Hz, so b is gain * (1, -2, 1)."""
    w = 2.0 * math.pi * HUM_CUTOFF_HZ / SAMPLE_RATE
    alpha = math.sin(w) / (2.0 * q)
    a0 = 1.0 + alpha
    return (1.0 + math.cos(w)) / (2.0 * a0), -2.0 * math.cos(w) / a0, (1.0 - alpha) / a0


class HumFilter:
    """Runs after `DcBlocker`, so a new stream starts near zero and does not ring."""

    _SECTIONS = tuple(_high_pass(q) for q in _BUTTERWORTH_Q)

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._state = (0.0, 0.0, 0.0, 0.0)

    def process(self, pcm: bytes) -> bytes:
        samples = array("h")
        samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        if sys.byteorder == "big":
            samples.byteswap()
        (g1, a1, a2), (g2, c1, c2) = self._SECTIONS
        s1, s2, t1, t2 = self._state
        kept: list[float] = []
        keep = kept.append
        for x in samples:
            u = g1 * x
            y = u + s1
            s1 = s2 - 2.0 * u - a1 * y
            s2 = u - a2 * y
            u = g2 * y
            z = u + t1
            t1 = t2 - 2.0 * u - c1 * z
            t2 = u - c2 * z
            keep(z)
        self._state = (s1, s2, t1, t2)
        out = array("h", [max(-32768, min(32767, round(v))) for v in kept])
        if sys.byteorder == "big":
            out.byteswap()
        return out.tobytes()
