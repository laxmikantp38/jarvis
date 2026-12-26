"""Which track from the music folder suits a product reel: a fixed score, not a dice roll.

The same folder, reel and recent history always give the same answer. In order of weight: a track
not used on one of the last few reels; a clean instrumental (no voice to fight the product); a
track at least as long as the reel (so it does not loop); upbeat names over calm or dark ones for
festive ethnic wear. A few points of per-reel variety break ties between equal tracks.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from pathlib import Path

from aos.adapters.media.ffmpeg_tools import duration
from aos.adapters.media.ffmpeg_video import music_tracks
from aos.ports.media import MediaError

INSTRUMENTAL = ("instrumental",)
UPBEAT = ("upbeat", "happy", "party", "celebrat", "festive", "spring", "holi", "firework")
MISMATCH = ("meditation", "drone", "pendulum pressure", "phonk", "sleep", "funeral", "horror")
RECENT_PENALTY = 1000.0
"""Larger than any other score: a recently used track is chosen only when nothing else is left."""
SHORTLIST = 12
"""Tracks measured with ffmpeg; the rest are judged by name alone, so a pick stays quick."""


def name_score(track: Path) -> float:
    name = track.stem.lower()
    score = 0.0
    if any(word in name for word in INSTRUMENTAL):
        score += 30
    score += min(16, 8 * sum(1 for word in UPBEAT if word in name))
    if any(word in name for word in MISMATCH):
        score -= 40
    return score


def length_score(track_seconds: float | None, reel_seconds: float) -> float:
    if track_seconds is None:
        return 0.0
    if track_seconds >= reel_seconds:
        return 20.0
    return -30.0 * (1 - track_seconds / reel_seconds)


def jitter(track: Path, reel_name: str) -> float:
    """0 to 1: the same for the same track and reel, so equal tracks do not always tie the same way."""
    digest = hashlib.sha1(f"{track.name}|{reel_name}".encode(), usedforsecurity=False).digest()
    return digest[0] / 255


def best_track(  # noqa: PLR0913 - a track search and its few facts
    folder: Path | None,
    reel_seconds: float,
    reel_name: str,
    recent: Sequence[str],
    lengths: Callable[[Path], float | None] = lambda track: _length(track),
) -> tuple[Path, str]:
    """The track to use and a few words on why; MediaError when the folder has none."""
    tracks = music_tracks(folder)
    if not tracks:
        msg = "there are no tracks in the music folder"
        raise MediaError(msg)
    used = {name: place for place, name in enumerate(recent)}
    base = {t: name_score(t) + jitter(t, reel_name) for t in tracks}
    for track in tracks:
        if track.name in used:  # the older the use, the less it is held against the track
            base[track] -= RECENT_PENALTY - used[track.name]
    shortlist = sorted(tracks, key=lambda t: (-base[t], t.name))[:SHORTLIST]
    total = {t: base[t] + length_score(lengths(t), reel_seconds) for t in shortlist}
    chosen = sorted(shortlist, key=lambda t: (-total[t], t.name))[0]
    why = ["instrumental" if "instrumental" in chosen.stem.lower() else "clean pick"]
    if chosen.name in used:
        why.append("every track was used lately")
    return chosen, ", ".join(why)


def _length(track: Path) -> float | None:
    try:
        return duration(track)
    except MediaError:
        return None


class RecentTracks:
    """The tracks used on the last reels, in a small file under the state folder."""

    KEEP = 60

    def __init__(self, path: Path, remember: int) -> None:
        self._path = path
        self._remember = remember

    def recent(self) -> list[str]:
        """Newest first, at most `remember` of them."""
        return list(reversed(self._names()))[: self._remember]

    def add(self, name: str) -> None:
        kept = [*self._names(), name][-self.KEEP :]
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(kept), encoding="utf-8")

    def _names(self) -> list[str]:
        try:
            names = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []
