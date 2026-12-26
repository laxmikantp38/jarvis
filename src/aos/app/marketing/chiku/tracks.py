"""The music library: scan it, and pick a track for a job.

Chiku suggests a type/mood/keywords; the pick prefers a track whose subfolder name matches, then
one whose file name carries a keyword, else any track at all. The pick is random among the
best-matching tracks but seeded by the job id (and the reel's version), so a restart repeats it
and a reshuffle, which excludes earlier picks, moves on.
"""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass
from pathlib import Path

from aos.app.marketing.chiku.jobspec import BlockedError, Music

AUDIO_SUFFIXES = {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".mp4"}
"""An .mp4 counts: Sound Collection downloads are MP4 files holding only audio."""
SUBFOLDER_POINTS = 4
SHORTEST_TERM = 3


@dataclass(frozen=True)
class Pick:
    track: Path
    relative: str
    reason: str
    candidates: int
    matched: int


def music_root(folder: Path | None) -> Path:
    if folder is None or not folder.is_dir():
        raise BlockedError("local music requested but [studio] music_folder is not set or "
                           "does not exist; nothing was imported or published")
    return folder.resolve()


def scan(folder: Path | None) -> list[Path]:
    """Every audio file under the music folder, recursively; nothing outside it."""
    root = music_root(folder)
    found: list[Path] = []
    for path in root.rglob("*"):
        if path.suffix.lower() not in AUDIO_SUFFIXES:
            continue
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved.is_file() and resolved.is_relative_to(root):
            found.append(path)
    return sorted(found, key=lambda p: p.relative_to(root).as_posix().lower())


def relative_of(folder: Path | None, track: Path) -> str:
    return track.resolve().relative_to(music_root(folder)).as_posix()


def inside(folder: Path | None, relative: str) -> Path | None:
    """A recorded track path, only if it still lives inside the music folder."""
    if folder is None or not folder.is_dir() or not relative:
        return None
    root = folder.resolve()
    candidate = (root / relative).resolve()
    if candidate.is_file() and candidate.is_relative_to(root):
        return candidate
    return None


def groups(folder: Path | None) -> list[tuple[str, list[str]]]:
    """(subfolder name or "(top level)", track names) for the Music section."""
    root = music_root(folder)
    found: dict[str, list[str]] = {}
    for track in scan(folder):
        parts = track.relative_to(root).parts
        found.setdefault(parts[0] if len(parts) > 1 else "(top level)", []).append(
            track.relative_to(root).as_posix())
    return sorted(found.items(), key=lambda item: item[0].lower())


def resolve_exact(folder: Path | None, wanted: str) -> Path:
    """Exact filename or stem; no random fallback, and an ambiguous name blocks."""
    tracks = scan(folder)
    exact = [p for p in tracks if wanted in {p.name, p.stem}]
    matches = exact or [p for p in tracks
                        if p.name.lower() == wanted.lower() or p.stem.lower() == wanted.lower()]
    if not matches:
        raise BlockedError(f"music track {wanted!r} is not in [studio] music_folder; "
                           "no substitute track was used and nothing was published")
    if len(matches) > 1:
        names = ", ".join(sorted(p.name for p in matches))
        raise BlockedError(f"music track {wanted!r} is ambiguous in [studio] music_folder "
                           f"({names}); name the exact filename")
    return matches[0]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_\-.]+", " ", text.lower())).strip()


def _terms(music: Music) -> list[str]:
    """The phrases and words Chiku suggested (type, mood, category, keywords)."""
    phrases = [_norm(x) for x in (music.type, music.mood, music.category, *music.keywords)]
    words = [w for phrase in phrases for w in phrase.split() if len(w) >= SHORTEST_TERM]
    return list(dict.fromkeys([*(p for p in phrases if p), *words]))


def pick_random(
    folder: Path | None, job_id: str, music: Music,
    exclude: frozenset[str] = frozenset(), salt: str = "",
) -> Pick:
    """A track for this job. `exclude` holds relative paths already picked (reshuffle)."""
    root = music_root(folder)
    tracks = scan(folder)
    if not tracks:
        raise BlockedError(
            "music.mode=local_mp3_random but [studio] music_folder has no audio files "
            "(mp3/m4a/wav/aac/ogg/mp4); add tracks and send a new job id. "
            "Nothing was imported or published")
    fresh = [t for t in tracks if relative_of(folder, t) not in exclude]
    if not fresh:
        raise BlockedError("every track in [studio] music_folder was already picked for this "
                           "job; there is no other one to shuffle to")
    terms = _terms(music)  # a mood of "romantic Bollywood" also matches a romantic/ folder

    def score(track: Path) -> tuple[int, str]:
        parents = [_norm(part) for part in track.resolve().relative_to(root).parts[:-1]]
        stem = _norm(track.stem)
        in_folder = next((t for t in terms
                          if any(t == p or (len(t) >= SHORTEST_TERM and t in p) for p in parents)),
                         "")
        in_name = [t for t in terms if t in stem]
        points = (SUBFOLDER_POINTS if in_folder else 0) + len(in_name)
        reasons = []
        if in_folder:
            reasons.append(f"matched subfolder {in_folder!r}")
        if in_name:
            reasons.append(f"keyword {in_name[0]!r} in filename")
        return points, "; ".join(reasons)

    scored = [(score(t), t) for t in fresh]
    best = max(points for (points, _), _ in scored)
    pool = [(why, t) for (points, why), t in scored if points == best]
    seed = int.from_bytes(hashlib.sha256(f"{job_id}{salt}".encode()).digest()[:8], "big")
    why, chosen = random.Random(seed).choice(pool)  # noqa: S311 - a song pick, not a secret
    return Pick(chosen, relative_of(folder, chosen), why if best else "random",
                len(tracks), len(pool) if best else 0)
