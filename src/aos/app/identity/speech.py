"""Finding the speech in a recording and saying whether it is good enough to learn from.

Everything works on 16 kHz mono 16-bit audio in memory; nothing is written or logged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

RATE = 16_000
BYTES_PER_S = RATE * 2
FRAME = 480
"""30 ms."""
LEVEL_FLOOR = 120.0
"""Quieter than this (16-bit RMS) is never speech."""
CONTRAST = 2.0
"""Speech has loud and quiet moments; a hum or a fan does not."""
GAP_FRAMES = 10
"""A pause up to 300 ms stays inside the phrase."""
SHORTEST_FRAMES = 5
QUIET_LEVEL = 350.0
CLIPPED_AT = 32_700
CLIPPED_SHARE = 0.005

MIN_SPEECH_S = 2.0
"""Less speech than this says nothing about who it was."""


@dataclass(frozen=True, slots=True)
class Speech:
    segments: tuple[bytes, ...] = field(repr=False)
    seconds: float
    level: float
    clipped: float
    trailing_s: float
    """Silence since the last speech."""

    @property
    def pcm(self) -> bytes:
        return b"".join(self.segments)


def _runs(voiced: Any) -> list[tuple[int, int]]:
    """Stretches of speech in frames, short pauses filled and single clicks dropped."""
    runs: list[tuple[int, int]] = []
    for index in (int(i) for i in voiced.nonzero()[0]):
        if runs and index - runs[-1][1] <= GAP_FRAMES:
            runs[-1] = (runs[-1][0], index + 1)
        else:
            runs.append((index, index + 1))
    return [(start, end) for start, end in runs if end - start >= SHORTEST_FRAMES]


def find_speech(pcm: bytes) -> Speech:
    import numpy as np

    samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], np.int16)
    frames = samples[: len(samples) // FRAME * FRAME].reshape(-1, FRAME).astype(np.float32)
    if not len(frames):
        return Speech((), 0.0, 0.0, 0.0, 0.0)
    levels = np.sqrt((frames**2).mean(axis=1))
    low, high = (float(v) for v in np.percentile(levels, (10, 95)))
    if high < LEVEL_FLOOR or high < CONTRAST * low:
        return Speech((), 0.0, 0.0, 0.0, len(frames) * FRAME / RATE)
    runs = _runs(levels >= max(LEVEL_FLOOR, min(3 * low, high / 4)))
    if not runs:
        return Speech((), 0.0, 0.0, 0.0, len(frames) * FRAME / RATE)
    kept = [samples[start * FRAME : end * FRAME] for start, end in runs]
    joined = np.concatenate(kept)
    return Speech(
        segments=tuple(part.tobytes() for part in kept),
        seconds=len(joined) / RATE,
        level=float(np.sqrt((joined.astype(np.float32) ** 2).mean())),
        clipped=float((np.abs(joined.astype(np.int32)) >= CLIPPED_AT).mean()),
        trailing_s=(len(frames) - runs[-1][1]) * FRAME / RATE,
    )


def problem_with(speech: Speech) -> str:
    """Why this phrase cannot be used for enrolment, or ""."""
    if speech.seconds < MIN_SPEECH_S:
        return "Too little speech. Read the whole phrase aloud."
    if speech.level < QUIET_LEVEL:
        return "Too quiet. Move closer to the microphone and read it again."
    if speech.clipped > CLIPPED_SHARE:
        return "Too loud: the sound is distorted. Move back a little and read it again."
    return ""
