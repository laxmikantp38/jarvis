"""Small pieces both Meta publishers share: the attempt wrapper, ids, times and matching."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from aos.adapters.social.meta_graph import NOT_FOUND, PERMISSION_CODES, MetaGraph, uncertain
from aos.adapters.social.transport import GraphError
from aos.ports.comment import Commented
from aos.ports.media import MediaError, Post, Published

log = logging.getLogger(__name__)

CLOCK_SLACK = timedelta(minutes=5)
"""A found post may be timestamped a little before the row that sent it."""


def attempt(platform: str, action: Callable[[], Published]) -> Published:
    """Run one publish; a failure comes back as a `Published`, never as an exception."""
    try:
        return action()
    except GraphError as failure:
        log.warning("%s publish failed: %s", platform, failure)
        return Published(False, platform, error=str(failure), uncertain=uncertain(failure))
    except MediaError as failure:
        log.warning("%s publish failed: %s", platform, failure)
        return Published(False, platform, error=str(failure))
    except OSError as failure:
        return Published(False, platform, error=f"could not read the file: {failure}")


def checked_back(platform: str, post_id: str, fetch: Callable[[], dict[str, object]]) -> Published:
    """A post read back from the platform. Not found is a plain failure; unreadable is uncertain."""
    try:
        data = fetch()
    except GraphError as failure:
        gone = failure.code == NOT_FOUND or failure.status == 404  # noqa: PLR2004 - HTTP
        return Published(False, platform, post_id, error=str(failure), uncertain=not gone)
    except MediaError as failure:
        return Published(False, platform, post_id, error=str(failure), uncertain=True)
    found = str(data.get("id") or "")
    if not found:
        return Published(False, platform, post_id, error="the platform returned no post")
    url = str(data.get("permalink") or data.get("permalink_url") or "")
    if url.startswith("/"):  # Facebook gives reels a path, not a full link
        url = f"https://www.facebook.com{url}"
    return Published(True, platform, post_id, url)


def unsupported(platform: str, post: Post) -> Published:
    return Published(False, platform, error=f"{platform} cannot post the {post.format} format")


def one_file(post: Post) -> Post:
    if not post.files:
        raise MediaError(f"a {post.format} post needs a media file")
    return post


def node_id(data: dict[str, object]) -> str:
    value = data.get("id")
    if not value:
        raise MediaError(f"Graph reply had no id: {data}")
    return str(value)


def is_video(post: Post) -> bool:
    return bool(post.files) and post.files[0].suffix.lower() in {".mp4", ".mov", ".m4v"}


def same_caption(left: str, right: str) -> bool:
    return " ".join(left.split()) == " ".join(right.split())


def graph_time(text: str) -> datetime | None:
    """Graph's '2026-12-09T10:00:00+0000' as an aware datetime."""
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None


def match(
    platform: str, rows: object, caption: str, since: datetime, text_field: str
) -> Published | None:
    """The first listed post with this caption, made since `since`."""
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        made = graph_time(str(row.get("timestamp") or row.get("created_time") or ""))
        if made is None or made < since - CLOCK_SLACK:
            continue
        if same_caption(str(row.get(text_field) or ""), caption):
            url = str(row.get("permalink") or row.get("permalink_url") or "")
            return Published(True, platform, str(row.get("id", "")), url)
    return None


def largest_source(images: object) -> str:
    best, best_area = "", -1
    for image in images if isinstance(images, list) else []:
        if not isinstance(image, dict):
            continue
        area = int(image.get("width", 0)) * int(image.get("height", 0))
        source = str(image.get("source", ""))
        if source.startswith("https://") and area > best_area:
            best, best_area = source, area
    return best


def as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return int(value)
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def first_line(text: str, limit: int = 100) -> str:
    return (text.strip().splitlines() or [""])[0][:limit]


def comment_on(graph: MetaGraph, node: str, text: str) -> Commented:
    """A comment on a media or post id. Sent once: the call is final, so a lost answer is
    reported as uncertain and never repeated. A permission refusal means he does it by hand."""
    try:
        data = graph.post(f"{node}/comments", {"message": text}, final=True)
    except GraphError as failure:
        asked_by_hand = failure.code in PERMISSION_CODES or failure.status in {401, 403}
        return Commented(False, error=str(failure), manual=asked_by_hand,
                         uncertain=uncertain(failure))
    except MediaError as failure:
        return Commented(False, error=str(failure))
    found = str(data.get("id") or "")
    if not found:
        return Commented(False, error="the platform gave no comment id", uncertain=True)
    return Commented(True, found)
