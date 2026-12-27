"""Which search result to play. Pure, so it is tested without a browser."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

KINDS = ("song", "playlist", "video")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")
_LANGUAGES = (
    "hindi", "english", "punjabi", "tamil", "telugu", "marathi", "bengali", "gujarati",
    "kannada", "malayalam", "urdu", "bhojpuri", "odia", "spanish", "korean",
    "bollywood", "hollywood",
)  # fmt: skip
_FILLER = frozenset({"play", "some", "a", "an", "the", "music", "song", "songs", "from", "of"})
_ID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


@dataclass(frozen=True, slots=True)
class Result:
    video: str
    title: str
    channel: str = ""
    playlist: str = ""
    ad: bool = False

    @property
    def usable(self) -> bool:
        listed_ok = not self.playlist or bool(_ID.match(self.playlist))
        ids_ok = bool(_ID.match(self.video)) and listed_ok
        return ids_ok and not self.ad and bool(self.title.strip())


def results_from(rows: Iterable[object]) -> list[Result]:
    """The page script's rows, kept only when they are a real, playable, non-advert result."""
    found: dict[str, Result] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        result = Result(
            str(row.get("video", "")),
            " ".join(str(row.get("title", "")).split())[:200],
            " ".join(str(row.get("channel", "")).split())[:100],
            str(row.get("playlist", "")),
            bool(row.get("ad")),
        )
        if result.usable:
            found.setdefault(result.video, result)
    return list(found.values())


def ranked(results: list[Result], query: str) -> list[Result]:
    """The site's own order, with results naming his year and language words put first."""
    words = re.findall(r"\w+", query.lower())
    year = _YEAR.search(query)
    languages = [w for w in words if w in _LANGUAGES]
    others = [w for w in words if w not in _FILLER and w not in languages and not _YEAR.match(w)]

    def score(item: tuple[int, Result]) -> tuple[int, int, int, int]:
        position, result = item
        text = f"{result.title} {result.channel}".lower()
        dated = int(bool(year) and year.group(0) in text)  # type: ignore[union-attr]
        spoken = sum(w in text for w in languages)
        return (-dated, -spoken, -min(sum(w in text for w in others), 1), position)

    return [result for _, result in sorted(enumerate(results), key=score)]


def unmet(result: Result, query: str) -> str:
    """What he asked for that the chosen title does not show, to be said out loud."""
    year = _YEAR.search(query)
    if year and year.group(0) not in result.title:
        return f"the title does not mention {year.group(0)}"
    return ""
