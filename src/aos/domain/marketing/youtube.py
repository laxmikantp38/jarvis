"""What a YouTube upload says about itself, checked against YouTube's own limits.

One upload path for a Short and a regular video: a vertical video of three minutes or less is
a Short, and its title carries "#Shorts" (a hint YouTube still honours). Everything else is
the same: title (100 characters), description (5,000), tags (500 characters in all), a
category (26 "Howto & Style" by default, 22 "People & Blogs" is fine too), privacy, an
optional scheduled time (private only, as YouTube requires), never "made for kids", and the
synthetic-media label when the footage is AI-made.

The per-post choices live on the asset as `youtube` (a small text mapping), so they are part
of the content version an approval is bound to.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime

TITLE_LIMIT = 100
DESCRIPTION_LIMIT = 5000
TAGS_LIMIT = 500
HOWTO_AND_STYLE = "26"
PEOPLE_AND_BLOGS = "22"
CATEGORY_NAMES = {HOWTO_AND_STYLE: "Howto & Style", PEOPLE_AND_BLOGS: "People & Blogs"}
PRIVATE, UNLISTED, PUBLIC = "private", "unlisted", "public"
PRIVACY = (PRIVATE, UNLISTED, PUBLIC)
DEFAULT_PRIVACY = PUBLIC
SHORTS_TAG = "#Shorts"
SHORTS_MAX_SECONDS = 180.0
FIELDS = ("title", "privacy", "category", "tags", "publish_at", "thumbnail", "synthetic")
"""The keys of an asset's `youtube` mapping."""
_YES = {"yes", "true", "1", "on"}
_NO = {"no", "false", "0", "off"}
_CATEGORY = re.compile(r"\d{1,3}")


@dataclass(frozen=True, slots=True)
class YouTubeDetails:
    title: str
    description: str
    tags: tuple[str, ...] = ()
    category: str = HOWTO_AND_STYLE
    privacy: str = DEFAULT_PRIVACY
    publish_at: str = ""
    """ISO time, UTC, when a private upload goes public by itself; empty: no schedule."""
    synthetic: bool = False
    """The footage is AI-made: the upload is labelled as altered or synthetic media."""
    thumbnail: str = ""
    """A still to set as the thumbnail after the upload (needs a verified channel)."""

    def as_short(self) -> YouTubeDetails:
        return replace(self, title=shorts_title(self.title))

    def body(self) -> dict[str, object]:
        """The `videos.insert` metadata."""
        status: dict[str, object] = {
            "privacyStatus": self.privacy,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": self.synthetic,
        }
        if self.publish_at:
            status["publishAt"] = self.publish_at
        snippet: dict[str, object] = {
            "title": self.title,
            "description": self.description,
            "categoryId": self.category,
        }
        if self.tags:
            snippet["tags"] = list(self.tags)
        return {"snippet": snippet, "status": status}

    def options(self) -> tuple[tuple[str, str], ...]:
        """As text pairs, to travel on a `Post`."""
        return (
            ("title", self.title),
            ("description", self.description),
            ("tags", ",".join(self.tags)),
            ("category", self.category),
            ("privacy", self.privacy),
            ("publish_at", self.publish_at),
            ("synthetic", "yes" if self.synthetic else "no"),
            ("thumbnail", self.thumbnail),
        )

    @classmethod
    def from_options(cls, pairs: tuple[tuple[str, str], ...]) -> YouTubeDetails:
        found = dict(pairs)
        return cls(
            title=found.get("title", ""),
            description=found.get("description", ""),
            tags=tuple(t for t in found.get("tags", "").split(",") if t),
            category=found.get("category", HOWTO_AND_STYLE) or HOWTO_AND_STYLE,
            privacy=found.get("privacy", DEFAULT_PRIVACY) or DEFAULT_PRIVACY,
            publish_at=found.get("publish_at", ""),
            synthetic=found.get("synthetic", "") in _YES,
            thumbnail=found.get("thumbnail", ""),
        )

    def describe(self) -> str:
        category = CATEGORY_NAMES.get(self.category, "category")
        when = f", goes public {self.publish_at}" if self.publish_at else ""
        return f"{self.privacy}{when} · {category} ({self.category})"


def details_of(
    title: str,
    description: str,
    hashtags: tuple[str, ...],
    chosen: dict[str, str],
    *,
    ai_made: bool = False,
) -> YouTubeDetails:
    """An asset's upload details: its own YouTube choices over its shared title and caption."""
    named = chosen.get("title", "").strip() or title.strip() or first_line(description)
    tags_text = chosen.get("tags", "")
    tags = tags_in(tags_text) if tags_text.strip() else tags_in(" ".join(hashtags))
    synthetic = chosen.get("synthetic", "").strip().lower()
    return YouTubeDetails(
        title=clean(named)[:TITLE_LIMIT].strip() or "New from the shop",
        description=clean(description)[:DESCRIPTION_LIMIT],
        tags=fit_tags(tags),
        category=chosen.get("category", "").strip() or HOWTO_AND_STYLE,
        privacy=chosen.get("privacy", "").strip().lower() or DEFAULT_PRIVACY,
        publish_at=chosen.get("publish_at", "").strip(),
        synthetic=synthetic in _YES if synthetic else ai_made,
        thumbnail=chosen.get("thumbnail", "").strip(),
    )


def changes_of(inputs: dict[str, str], held: dict[str, str], now: datetime) -> dict[str, str]:
    """The asset's YouTube choices after a tool call: each checked, an empty value clears it."""
    found = dict(held)
    for name in FIELDS:
        if name in inputs:
            value = inputs[name].strip()
            if value:
                found[name] = _checked(name, value, now)
            else:
                found.pop(name, None)
    if found.get("publish_at") and found.get("privacy", DEFAULT_PRIVACY) != PRIVATE:
        msg = "publish_at needs privacy private: YouTube makes it public at that time"
        raise ValueError(msg)
    return found


def _checked(name: str, value: str, now: datetime) -> str:
    if name == "publish_at":
        return scheduled(value, now)
    check = _CHECKS.get(name)
    return check(value) if check else value  # thumbnail: a path, checked when it is used


def _title(value: str) -> str:
    if len(clean(value)) > TITLE_LIMIT:
        msg = f"the YouTube title is {len(value)} characters; the limit is {TITLE_LIMIT}"
        raise ValueError(msg)
    return clean(value)


def _privacy(value: str) -> str:
    if value.lower() not in PRIVACY:
        msg = f"privacy must be one of {', '.join(PRIVACY)}"
        raise ValueError(msg)
    return value.lower()


def _category(value: str) -> str:
    if not _CATEGORY.fullmatch(value):
        msg = "category is a YouTube category number: 26 Howto & Style, 22 People & Blogs"
        raise ValueError(msg)
    return value


def _tags(value: str) -> str:
    tags = tags_in(value)
    if tags_length(tags) > TAGS_LIMIT:
        msg = f"the tags come to {tags_length(tags)} characters; the limit is {TAGS_LIMIT}"
        raise ValueError(msg)
    return ",".join(tags)


def _synthetic(value: str) -> str:
    if value.lower() not in _YES | _NO:
        msg = "synthetic is yes or no"
        raise ValueError(msg)
    return "yes" if value.lower() in _YES else "no"


_CHECKS = {
    "title": _title,
    "privacy": _privacy,
    "category": _category,
    "tags": _tags,
    "synthetic": _synthetic,
}


def scheduled(text: str, now: datetime) -> str:
    """An ISO time in the future, as UTC with a Z, the form YouTube takes."""
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as bad:
        msg = f"publish_at must be an ISO date and time, not {text!r}"
        raise ValueError(msg) from bad
    if moment.tzinfo is None:
        moment = moment.astimezone()
    if moment <= now:
        msg = "publish_at must be in the future"
        raise ValueError(msg)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_short(width: int, height: int, seconds: float) -> bool:
    return height > width > 0 and 0 < seconds <= SHORTS_MAX_SECONDS


def shorts_title(text: str) -> str:
    """A title within YouTube's 100 characters that carries #Shorts."""
    line = first_line(text) or "New from the shop"
    if SHORTS_TAG.lower() in line.lower():
        return line[:TITLE_LIMIT]
    room = TITLE_LIMIT - len(SHORTS_TAG) - 1
    return f"{line[:room].rstrip()} {SHORTS_TAG}"


def first_line(text: str) -> str:
    return clean((text.strip().splitlines() or [""])[0]).strip()


def tags_in(text: str) -> tuple[str, ...]:
    """Tags from commas or spaces; a leading # is dropped, each kept once."""
    parts = text.split(",") if "," in text else text.split()
    tags = (clean(p).strip().lstrip("#").strip() for p in parts)
    return tuple(dict.fromkeys(t for t in tags if t))


def tags_length(tags: tuple[str, ...]) -> int:
    """How YouTube counts: each tag, quotes around one with a space, a comma between."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)


def fit_tags(tags: tuple[str, ...]) -> tuple[str, ...]:
    kept: list[str] = []
    for tag in tags:
        if tags_length((*kept, tag)) > TAGS_LIMIT:
            break
        kept.append(tag)
    return tuple(kept)


def clean(text: str) -> str:
    """YouTube rejects angle brackets in titles and descriptions outright."""
    return text.replace("<", "").replace(">", "")
