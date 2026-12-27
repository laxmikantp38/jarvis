"""Finding files inside the allowed folders: by name, size, sameness and folder size.

Read only; nothing here deletes, moves or renames. Every walk is bounded in time and count and
says when it stopped early. Links and junctions are not followed, so a walk cannot leave the
folders it was confined to.
"""

from __future__ import annotations

import hashlib
import heapq
import os
import re
import shutil
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from aos.adapters.execution.filesystem import Confined
from aos.ports.execution import Tool, ToolResult

SECONDS = 20.0
MAX_SEEN = 200_000
LISTED = 30
MB = 1024 * 1024
SKIPPED = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", "$recycle.bin"})
TYPES = {
    "image": "jpg jpeg png gif bmp webp heic svg tif tiff",
    "video": "mp4 mkv mov avi wmv webm m4v",
    "audio": "mp3 wav m4a flac aac ogg opus wma",
    "document": "pdf doc docx txt md odt rtf xls xlsx csv ppt pptx",
    "archive": "zip rar 7z tar gz bz2 xz iso",
    "code": "py js ts tsx jsx java c cpp cs go rs php rb sh ps1 sql html css json toml yml yaml",
}
_SINCE = re.compile(r"^(\d+)\s*(h|d|w)$")


@dataclass
class Walk:
    """One bounded look through folders."""

    clock: Callable[[], float] = time.monotonic
    seconds: float = SECONDS
    limit: int = MAX_SEEN
    seen: int = 0
    stopped: str = ""
    deadline: float = field(init=False)

    def __post_init__(self) -> None:
        self.deadline = self.clock() + self.seconds

    def spent(self) -> bool:
        if not self.stopped:
            if self.seen >= self.limit:
                self.stopped = f"stopped early after {self.limit} files"
            elif self.clock() >= self.deadline:
                self.stopped = f"stopped early after {self.seconds:.0f} seconds"
        return bool(self.stopped)

    def files(self, folder: Path) -> Iterator[tuple[Path, os.stat_result]]:
        waiting = [folder]
        while waiting and not self.spent():
            try:
                with os.scandir(waiting.pop()) as entries:
                    for entry in entries:
                        if self.spent():
                            return
                        try:
                            if entry.is_symlink() or entry.is_junction():
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                if entry.name.lower() not in SKIPPED:
                                    waiting.append(Path(entry.path))
                                continue
                            self.seen += 1
                            yield Path(entry.path), entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
            except OSError:  # a folder that will not open is left out
                continue


def size_text(size: int) -> str:
    amount = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if amount < 1024:  # noqa: PLR2004 - the next unit up
            return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024
    return f"{amount:.1f} TB"


def _row(path: Path, stat: os.stat_result) -> str:
    when = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
    return f"{path} ({size_text(stat.st_size)}, {when})"


def since_time(text: str, now: datetime) -> float:
    found = _SINCE.match(text)
    if found:
        number, unit = int(found.group(1)), found.group(2)
        hours = number * {"h": 1, "d": 24, "w": 168}[unit]
        return (now - timedelta(hours=hours)).timestamp()
    return datetime.fromisoformat(text).timestamp()  # raises ValueError when unreadable


@dataclass(frozen=True)
class _Finder:
    roots: tuple[Path, ...]
    clock: Callable[[], float] = time.monotonic
    seconds: float = SECONDS
    limit: int = MAX_SEEN

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            raw = inputs.get("folder", "").strip()
            folders = (Confined(self.roots).resolve(raw),) if raw else self.roots
        except PermissionError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="confinement")
        if raw and not folders[0].is_dir():
            return ToolResult(ok=False, error=f"{folders[0]} is not a folder", stage="open")
        # A folder inside another listed one is walked once.
        outer = tuple(f for f in folders if not any(o in f.parents for o in folders))
        walk = Walk(self.clock, self.seconds, self.limit)
        try:
            found = self.look(outer, walk, inputs)
        except ValueError as bad:
            return ToolResult(ok=False, error=str(bad), stage="inputs")
        if walk.stopped:
            found["note"] = f"{walk.stopped}; the answer is from what was seen by then"
        found["looked_at"] = f"{walk.seen} files"
        return ToolResult(ok=True, outputs=found)

    def look(
        self, folders: tuple[Path, ...], walk: Walk, inputs: Mapping[str, str]
    ) -> dict[str, str]:
        raise NotImplementedError


def _min_bytes(inputs: Mapping[str, str], default: int) -> int:
    text = inputs.get("min_mb", "").strip()
    try:
        return int(float(text) * MB) if text else default * MB
    except (ValueError, OverflowError):
        msg = "min_mb is a number of megabytes"
        raise ValueError(msg) from None


class FindFiles(_Finder):
    name = "files.find"

    def look(
        self, folders: tuple[Path, ...], walk: Walk, inputs: Mapping[str, str]
    ) -> dict[str, str]:
        words = inputs.get("query", "").lower().split()
        kind = inputs.get("type", "").strip().lower().lstrip(".")
        since = inputs.get("since", "").strip().lower()
        if not (words or kind or since):
            msg = "give name words, a type or since"
            raise ValueError(msg)
        endings = {f".{e}" for e in TYPES.get(kind, kind).split()}
        after = since_time(since, datetime.now()) if since else 0.0
        hits: list[tuple[float, str]] = []
        total = 0
        for folder in folders:
            for path, stat in walk.files(folder):
                name = path.name.lower()
                if (kind and path.suffix.lower() not in endings) or stat.st_mtime < after:
                    continue
                if all(word in name for word in words):
                    total += 1
                    heapq.heappush(hits, (stat.st_mtime, _row(path, stat)))
                    if len(hits) > LISTED:
                        heapq.heappop(hits)
        rows = [row for _, row in sorted(hits, reverse=True)]
        return {"files": "\n".join(rows) or "(none)", "matches": str(total)}


class LargeFiles(_Finder):
    name = "files.large"

    def look(
        self, folders: tuple[Path, ...], walk: Walk, inputs: Mapping[str, str]
    ) -> dict[str, str]:
        floor = _min_bytes(inputs, 100)
        top: list[tuple[int, str]] = []
        for folder in folders:
            for path, stat in walk.files(folder):
                if stat.st_size >= floor:
                    heapq.heappush(top, (stat.st_size, _row(path, stat)))
                    if len(top) > LISTED:
                        heapq.heappop(top)
        return {"files": "\n".join(row for _, row in sorted(top, reverse=True)) or "(none)"}


class Duplicates(_Finder):
    name = "files.duplicates"

    def look(
        self, folders: tuple[Path, ...], walk: Walk, inputs: Mapping[str, str]
    ) -> dict[str, str]:
        floor = max(1, _min_bytes(inputs, 1))
        sizes: dict[int, list[Path]] = {}
        # Listing may take half the time, so hashing always gets its share.
        full, walk.deadline = walk.deadline, walk.deadline - walk.seconds / 2
        for folder in folders:
            for path, stat in walk.files(folder):
                if stat.st_size >= floor:
                    sizes.setdefault(stat.st_size, []).append(path)
        listing, walk.stopped, walk.deadline = walk.stopped, "", full
        walk.limit = walk.seen + 1
        groups: list[tuple[int, list[Path]]] = []
        for size, paths in sorted(sizes.items(), reverse=True):
            if len(paths) < 2 or len(groups) >= LISTED:  # noqa: PLR2004 - a pair at least
                continue
            same: dict[str, list[Path]] = {}
            for path in paths:
                digest = self._hash(path, walk)
                if digest:
                    same.setdefault(digest, []).append(path)
            groups += [(size, found) for found in same.values() if len(found) > 1]
        walk.stopped = walk.stopped or listing
        rows = [
            f"{len(found)} x {size_text(size)}:\n" + "\n".join(f"  {p}" for p in found[:10])
            for size, found in groups[:LISTED]
        ]
        spare = sum(size * (len(found) - 1) for size, found in groups)
        return {"duplicates": "\n".join(rows) or "(none)", "extra_space": size_text(spare)}

    def _hash(self, path: Path, walk: Walk) -> str:
        digest = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                while block := handle.read(MB):
                    if walk.spent():
                        return ""  # a half-read file proves nothing
                    digest.update(block)
        except OSError:
            return ""
        return digest.hexdigest()


class Usage(_Finder):
    name = "files.usage"

    def look(
        self, folders: tuple[Path, ...], walk: Walk, inputs: Mapping[str, str]
    ) -> dict[str, str]:
        drives = dict.fromkeys(f.anchor for f in folders)
        disks = []
        for drive in drives:
            used = shutil.disk_usage(drive)
            disks.append(f"{drive} {size_text(used.free)} free of {size_text(used.total)}")
        if inputs.get("folder", "").strip():  # what is directly inside that folder
            parts = sorted(p for p in folders[0].iterdir() if not p.is_symlink())
        else:
            parts = list(folders)
        sizes: list[tuple[int, str]] = []
        for part in parts:
            if walk.spent():
                break
            if part.is_junction():
                continue
            if part.is_dir():
                total = sum(stat.st_size for _, stat in walk.files(part))
                mark = " (partly counted)" if walk.stopped else ""
                sizes.append((total, f"{part}: {size_text(total)}{mark}"))
            elif part.is_file():
                size = part.stat().st_size
                sizes.append((size, f"{part}: {size_text(size)}"))
        rows = [row for _, row in sorted(sizes, reverse=True)[:LISTED]]
        return {
            "disks": "; ".join(disks),
            "sizes": "\n".join(rows) or "(nothing)",
            "left_out": "links and " + ", ".join(sorted(SKIPPED)),
        }


def finder_tools(roots: tuple[Path, ...]) -> list[Tool]:
    return [kind(roots) for kind in (FindFiles, LargeFiles, Duplicates, Usage)]
