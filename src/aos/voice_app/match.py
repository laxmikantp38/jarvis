"""Hears a wake word by comparing it with recordings of the owner saying it.

The spotter model expects one accent. This asks another question: does the last second sound
like his own samples? Each is turned into its spectral shape and lined up with the sound by
dynamic time warping, so speed does not matter. It works beside the spotter, and only while
something is being said; numpy loads only when there are samples.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

from aos.voice_app.detector import Detector
from aos.voice_app.wake import SAMPLE_RATE, rms, seconds_of

WINDOW_S = 1.6
"""How much of the latest sound is compared: a slow word and a little before it."""
EVERY_S = 0.2
"""How often, while somebody speaks."""
AFTER_S = 0.4
"""Compared until this long after the last sound, so the word's end is included."""
MIN_LEVEL = 350.0
"""Softer than this is not compared at all."""
CLOSEST = 3
"""The distance is the mean over this many nearest samples: one odd sample decides nothing."""
GAP = 8
"""A quiet moment inside the word lasts at most this many 20 ms steps."""
MID_SENTENCE = 0.05
"""How much closer it must be when he was already talking ("close more" is not the name)."""
QUIET_BEFORE_S = 0.2
QUIET_SHARE = 0.2
"""Quiet: under this share of the word's own loudness."""
LEAST_SAMPLES = 5
STEP, FRAME, SPECTRUM, BANDS, SHAPES = 160, 400, 512, 26, 13


def limit_of(sensitivity: float) -> float:
    """The largest distance that counts as the word: 0 strict to 1 eager."""
    return 0.33 + 0.11 * sensitivity


@dataclass(frozen=True, slots=True)
class Match:
    distance: float
    """0 is identical."""
    after_quiet: bool = False
    """Nothing was said just before it: a name being called, not part of a sentence."""


NOTHING = Match(9.0)


@cache
def _tables() -> tuple[Any, Any, Any]:
    """(window, mel filters, cosine transform)"""
    import numpy as np

    def mel(hz: Any) -> Any:
        return 2595 * np.log10(1 + np.asarray(hz) / 700)

    edges = 700 * (10 ** (np.linspace(mel(120), mel(6500), BANDS + 2) / 2595) - 1)
    at = edges / SAMPLE_RATE * SPECTRUM
    bins = np.arange(SPECTRUM // 2 + 1)
    up = (bins - at[:-2, None]) / (at[1:-1] - at[:-2])[:, None]
    down = (at[2:, None] - bins) / (at[2:] - at[1:-1])[:, None]
    waves = np.cos(np.pi / BANDS * (np.arange(BANDS) + 0.5) * np.arange(1, SHAPES + 1)[:, None])
    return np.hamming(FRAME), np.maximum(0, np.minimum(up, down)).T, waves.T / BANDS


def _shape(pcm: bytes) -> tuple[Any, Any]:
    """Per 10 ms: the spectrum's shape, and how it is changing."""
    import numpy as np

    window, filters, waves = _tables()
    sound = np.frombuffer(pcm[: len(pcm) - len(pcm) % 2], "<i2").astype(float)
    sound = np.append(sound[0], sound[1:] - 0.97 * sound[:-1])
    starts = np.arange(0, len(sound) - FRAME, STEP)[:, None]
    power = np.abs(np.fft.rfft(sound[starts + np.arange(FRAME)] * window, SPECTRUM)) ** 2
    shape = np.log(power @ filters + 1e3) @ waves
    return shape, np.gradient(shape, axis=0) * 2


def word_in(pcm: bytes) -> bytes:
    """The spoken part of a recording: outwards from its loudest moment, over short gaps."""
    size = SAMPLE_RATE // 50 * 2
    levels = [rms(pcm[i : i + size]) for i in range(0, len(pcm) - size + 1, size)]
    if not levels:
        return b""
    quiet = sorted(levels)[len(levels) // 6]
    bar = max(3 * quiet, 0.08 * max(levels))
    first = last = levels.index(max(levels))
    for i in range(first, -1, -1):
        if levels[i] > bar and first - i <= GAP:
            first = i
    for i in range(last, len(levels)):
        if levels[i] > bar and i - last <= GAP:
            last = i
    return pcm[max(0, first - 2) * size : (last + 3) * size]


class Matcher:
    """His samples of one word, ready to compare."""

    def __init__(self, samples: Sequence[bytes]) -> None:
        import numpy as np

        shapes = [_shape(word_in(s)) for s in samples]
        self._centre = np.concatenate([shape for shape, _ in shapes]).mean(axis=0)
        self._samples = [self._unit(*s) for s in shapes]

    def _unit(self, shape: Any, change: Any) -> Any:
        import numpy as np

        both = np.concatenate([shape - self._centre, change], axis=1)
        return both / np.maximum(np.linalg.norm(both, axis=1, keepdims=True), 1e-9)

    def find(self, pcm: bytes) -> Match:
        """The closest place in the sound."""
        if len(pcm) < SAMPLE_RATE // 5 * 2:
            return NOTHING
        heard = self._unit(*_shape(pcm))
        nearest = sorted(_warped(sample, heard) for sample in self._samples)[:CLOSEST]
        distance = sum(d for d, _, _ in nearest) / len(nearest)
        _, first, last = nearest[0]
        start, end = first * STEP * 2, last * STEP * 2
        lead = int(QUIET_BEFORE_S * SAMPLE_RATE) * 2
        before = pcm[max(0, start - lead) : start]
        # cut off by a full window's edge, what came before is unknown: not taken for quiet
        known = len(before) == lead or len(pcm) < int(WINDOW_S * SAMPLE_RATE) * 2
        bar = max(MIN_LEVEL, QUIET_SHARE * rms(pcm[start : end + STEP * 2]))
        return Match(distance, known and (not before or rms(before) < bar))


def _warped(sample: Any, heard: Any) -> tuple[float, int, int]:
    """(mean difference, first frame, last frame) along the best way through; it may skip a
    frame or stay on one."""
    import numpy as np

    cost = 1 - sample @ heard.T
    count = cost.shape[1]
    row, began = cost[0], np.arange(count)
    for line in cost[1:]:
        ways = np.full((3, count), np.inf)
        ways[0], ways[1, 1:], ways[2, 2:] = row, row[:-1], row[:-2]
        best = ways.argmin(axis=0)
        at = np.arange(count)
        row, began = ways[best, at] + line, began[at - best]
    last = int(row.argmin())
    return float(row[last] / len(cost)), int(began[last]), last


class SampleDetector:
    """A `Detector` that hears one more way: the spotter's names, or his samples of `name`."""

    def __init__(self, spotter: Detector, matcher: Matcher, name: str, limit: float) -> None:
        self._spotter = spotter
        self._matcher = matcher
        self._name = name
        self._limit = limit
        self._clear()

    def _clear(self) -> None:
        self._recent = bytearray()
        self._since_sound = AFTER_S
        self._due = 0.0
        self._armed = True

    def feed(self, chunk: bytes) -> str | None:
        heard = self._spotter.feed(chunk)
        length = seconds_of(chunk)
        self._recent.extend(chunk)
        del self._recent[: -int(WINDOW_S * SAMPLE_RATE) * 2]
        self._since_sound = 0.0 if rms(chunk) >= MIN_LEVEL else self._since_sound + length
        self._due += length
        if heard or self._since_sound >= AFTER_S or self._due < EVERY_S:
            return heard
        self._due = 0.0
        match = self._matcher.find(bytes(self._recent))
        near = match.distance <= self._limit - (0.0 if match.after_quiet else MID_SENTENCE)
        fire, self._armed = near and self._armed, not near  # once per word, not per look
        return self._name if fire else None

    def reset(self) -> None:
        self._spotter.reset()
        self._clear()
