"""Takes a microphone's constant offset out, before anything measures a level.

Some USB mics add a steady value to every sample, so silence reads as loud as quiet speech.
A one-pole high-pass at about 30 Hz removes it. Plain Python (no numpy on the idle path),
with the state carried from chunk to chunk.
"""

from __future__ import annotations

import math
import sys
from array import array
from itertools import accumulate, pairwise

from aos.voice_app.wake import SAMPLE_RATE

CUTOFF_HZ = 30.0
POLE = 1.0 - 2.0 * math.pi * CUTOFF_HZ / SAMPLE_RATE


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
