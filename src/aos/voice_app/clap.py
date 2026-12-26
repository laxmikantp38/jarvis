"""A double clap as a second way to call the assistant: pure local maths on the mic chunks.

No model and no cloud call. A clap is a sharp transient: a chunk whose peak jumps above both
`threshold` and about four times the running noise floor, out of a quieter chunk, with a high
peak-to-RMS ratio (a clap's energy sits in a few milliseconds; a voiced syllable spreads it),
and that falls back under half that level within about 150 ms. Two claps 0.2 to 0.8 s apart
(onset to onset) are a wake. Time is counted in audio seconds, so it is the same in a test.
"""

from __future__ import annotations

import array
import math
import sys
from dataclasses import dataclass

SAMPLE_RATE = 16_000
FLOOR_RATIO = 4.0
"""How far above the running noise floor a clap must jump."""
FLOOR_FOLLOW = 0.05
CREST_MIN = 4.0
"""Peak over RMS of the onset chunk: a clap is spiky; speech and steady noise are not."""
FALL_S = 0.15
"""A clap must have died down this long after its onset."""


def _samples(chunk: bytes) -> array.array[int]:
    samples = array.array("h")
    samples.frombytes(chunk[: len(chunk) - len(chunk) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def levels(chunk: bytes) -> tuple[float, float]:
    """(peak, RMS) of a 16-bit little-endian mono chunk."""
    samples = _samples(chunk)
    if not samples:
        return 0.0, 0.0
    peak = float(max(abs(s) for s in samples))
    return peak, math.sqrt(sum(s * s for s in samples) / len(samples))


@dataclass
class ClapDetector:
    """Feed every mic chunk; `feed` is True on the chunk that completes a double clap."""

    threshold: float = 6000.0
    window: tuple[float, float] = (0.2, 0.8)
    floor: float = 200.0
    _clock: float = 0.0
    _last_peak: float = 0.0
    _onset: float | None = None
    """Audio time of a transient still waiting to fall back."""
    _trigger: float = 0.0
    _first: float | None = None
    """Audio time of the first clap of a possible pair."""

    def reset(self) -> None:
        """Forget any clap in progress (muted, or the voice was playing)."""
        self._onset = self._first = None
        self._last_peak = 0.0

    def feed(self, chunk: bytes) -> bool:
        start = self._clock
        self._clock += len(chunk) / 2 / SAMPLE_RATE
        peak, rms = levels(chunk)
        clap_at = self._settle(start, peak)
        if self._onset is None and clap_at is None:
            self._maybe_onset(start, peak, rms)
        self._last_peak = peak
        if self._first is not None and start - self._first > self.window[1]:
            self._first = None  # a single clap: nothing happens
        if clap_at is None:
            return False
        return self._pair(clap_at)

    def _settle(self, start: float, peak: float) -> float | None:
        """The onset time when a pending transient has just fallen back; None otherwise."""
        if self._onset is None:
            return None
        if peak < self._trigger / 2:
            onset, self._onset = self._onset, None
            return onset
        if start - self._onset > FALL_S:
            self._onset = None  # it stayed loud: speech, music or noise, not a clap
        return None

    def _maybe_onset(self, start: float, peak: float, rms: float) -> None:
        trigger = max(self.threshold, self.floor * FLOOR_RATIO)
        sharp = peak >= trigger and self._last_peak < trigger / 2
        if sharp and rms > 0 and peak / rms >= CREST_MIN:
            self._onset, self._trigger = start, trigger
        elif peak < trigger / 2:
            self.floor += (peak - self.floor) * FLOOR_FOLLOW

    def _pair(self, clap_at: float) -> bool:
        if self._first is not None:
            gap = clap_at - self._first
            if self.window[0] <= gap <= self.window[1]:
                self._first = None
                return True
        self._first = clap_at  # too soon or too late: this clap may start a new pair
        return False
