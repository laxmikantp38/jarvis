"""YouTube's search results, read from the page's own data without opening a browser."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import httpx

from aos.app.execution.media_pick import Result, results_from

ADDRESS = "https://www.youtube.com/results"
VIDEOS, PLAYLISTS = "EgIQAQ==", "EgIQAw=="
TIMEOUT_S = 15.0
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0 Safari/537.36",
    "Accept-Language": "en-IN,en;q=0.9",
}
_DATA = re.compile(r"ytInitialData\s*=\s*(\{.*?\});</script>", re.DOTALL)


def search(query: str, kind: str) -> list[Result]:
    """Raises httpx.HTTPError when YouTube cannot be reached; empty when nothing was found."""
    wanted = {"search_query": query, "sp": PLAYLISTS if kind == "playlist" else VIDEOS}
    page = httpx.get(
        ADDRESS, params=wanted, headers=HEADERS, timeout=TIMEOUT_S, follow_redirects=True
    )
    page.raise_for_status()
    return read(page.text, kind)


def read(html: str, kind: str) -> list[Result]:
    data = _DATA.search(html)
    if data is None:
        return []
    try:
        found = json.loads(data.group(1))
    except ValueError:
        return []
    rows = _playlists(found) if kind == "playlist" else _videos(found)
    return results_from(rows)


def _named(tree: Any, name: str) -> Iterator[dict[str, Any]]:
    """Every object called `name`, in the page's order; adverts are left out."""
    if isinstance(tree, dict):
        for key, value in tree.items():
            if key == name and isinstance(value, dict):
                yield value
            elif key != "adSlotRenderer":
                yield from _named(value, name)
    elif isinstance(tree, list):
        for value in tree:
            yield from _named(value, name)


def _text(field: Any) -> str:
    if not isinstance(field, dict):
        return ""
    return str(field.get("simpleText") or "".join(r.get("text", "") for r in field.get("runs", [])))


def _videos(tree: Any) -> Iterator[dict[str, str]]:
    for item in _named(tree, "videoRenderer"):
        yield {
            "video": str(item.get("videoId", "")),
            "title": _text(item.get("title")),
            "channel": _text(item.get("ownerText")),
        }


def _playlists(tree: Any) -> Iterator[dict[str, str]]:
    for item in _named(tree, "lockupViewModel"):
        first = next((w for w in _named(item, "watchEndpoint") if w.get("playlistId")), None)
        heading = next(_named(item, "title"), {})
        if first is not None:
            yield {
                "video": str(first.get("videoId", "")),
                "playlist": str(first["playlistId"]),
                "title": str(heading.get("content", "")),
            }
