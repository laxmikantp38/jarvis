"""Who spoke when, in a recording already in memory: embed short windows, group the alike."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from aos.app.identity.speech import BYTES_PER_S, find_speech
from aos.domain.identity.decision import cosine

WINDOW_S = 1.8
SHORTEST_S = 0.9
SAME_VOICE = 0.50
"""Windows are short, so this is below the threshold for naming someone."""

Vector = tuple[float, ...]


@dataclass(frozen=True, slots=True)
class Turn:
    speaker: int
    """1, 2, ... in the order they were first heard. Not a name."""
    seconds: float
    pcm: bytes


def windows_of(pcm: bytes) -> list[bytes]:
    """The speech cut into windows, never across a pause between two stretches of speech."""
    size = int(WINDOW_S * BYTES_PER_S) // 2 * 2
    least = int(SHORTEST_S * BYTES_PER_S)
    found: list[bytes] = []
    for segment in find_speech(pcm).segments:
        pieces = [segment[i : i + size] for i in range(0, len(segment), size)]
        if len(pieces) > 1 and len(pieces[-1]) < least:
            last = pieces.pop()
            pieces[-1] += last
        found.extend(p for p in pieces if len(p) >= least)
    return found


def _closeness(one: list[int], two: list[int], scores: list[list[float]]) -> float:
    return sum(scores[a][b] for a in one for b in two) / (len(one) * len(two))


def group(vectors: list[Vector], same: float = SAME_VOICE) -> list[int]:
    """A group number per vector: the two closest groups join while they sound alike."""
    scores = [[cosine(a, b) for b in vectors] for a in vectors]
    groups = [[i] for i in range(len(vectors))]
    while len(groups) > 1:
        best, one, two = max(
            (_closeness(groups[a], groups[b], scores), a, b)
            for a in range(len(groups))
            for b in range(a + 1, len(groups))
        )
        if best < same:
            break
        groups[one] += groups.pop(two)
    number = {i: n for n, members in enumerate(sorted(groups, key=min), 1) for i in members}
    return [number[i] for i in range(len(vectors))]


def turns_in(pcm: bytes, embed: Callable[[bytes], Vector]) -> list[Turn]:
    pieces = windows_of(pcm)
    turns: list[Turn] = []
    for piece, speaker in zip(pieces, group([embed(p) for p in pieces]), strict=True):
        same = turns and turns[-1].speaker == speaker
        pcm_so_far = turns.pop().pcm + piece if same else piece
        turns.append(Turn(speaker, round(len(pcm_so_far) / BYTES_PER_S, 2), pcm_so_far))
    return turns
