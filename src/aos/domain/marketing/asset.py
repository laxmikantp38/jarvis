"""A piece of creative, from draft to live, and the plan it belongs to.

The status only moves forward, and "published" is per platform: a post that
went out on Instagram but failed on Facebook is not a success with a footnote,
it is two different facts, and both are kept.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, fields, replace
from datetime import date, datetime
from enum import StrEnum

TEMPLATE = "template"
"""A video edited from stills with a template: real footage of the product, not AI."""
AI_FOOTAGE = "nvidia-cosmos"
MOTION_EDIT = "motion-edit"
"""A video edited from the product's own photos with moving crops and cuts: not AI footage."""
HIGGSFIELD = "higgsfield-seedance"
"""AI footage from Higgsfield Seedance, made only after he approved its cost."""
MUSE = "muse"
"""A reel the owner made with Muse (AI video), muted, to which the assistant added music."""
CHIKU_AI = "chiku-ai"
"""A reel Chiku made and sent through the bridge: AI footage, muted when it arrives."""
AI_MADE = (AI_FOOTAGE, MUSE, CHIKU_AI)
"""Generators whose videos are synthetic: the YouTube altered-content label is on for them."""

INSTAGRAM = "instagram"
FACEBOOK = "facebook"
FORMATS = ("image", "carousel", "reel", "video", "text", "story")
PACKAGE = (
    "campaign",
    "ig_caption",
    "fb_caption",
    "hashtags",
    "cta",
    "link",
    "platforms",
    "proposed_time",
    "format",
)
"""The content package: what the manager writes around the creative, beside caption and title."""


class AssetKind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"


class AssetStatus(StrEnum):
    DRAFT = "draft"
    QUEUED = "queued"
    """Waiting on his approval to go public."""
    PUBLISHED = "published"
    PARTIAL = "partial"
    FAILED = "failed"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class Asset:
    id: str
    brand: str
    kind: AssetKind
    path: str
    """Relative to the marketing media root, so the store can move."""
    created_at: datetime
    product_url: str = ""
    product_title: str = ""
    caption: str = ""
    title: str = ""
    made_by: str = ""
    provider: str = ""
    generator: str = ""
    """How a video was made: TEMPLATE, AI_FOOTAGE, or empty for images and older assets."""
    status: AssetStatus = AssetStatus.DRAFT
    published: dict[str, str] = field(default_factory=dict)
    """platform -> live URL."""
    errors: dict[str, str] = field(default_factory=dict)
    plan_id: str = ""
    notes: tuple[str, ...] = ()
    campaign: str = ""
    ig_caption: str = ""
    fb_caption: str = ""
    hashtags: tuple[str, ...] = ()
    cta: str = ""
    link: str = ""
    """A page on the brand's own site: the product, or the category holding several."""
    platforms: tuple[str, ...] = ()
    proposed_time: str = ""
    """When the manager suggests it goes out, ISO local time; empty means as soon as approved."""
    format: str = ""
    """image | carousel | reel | video | text | story; empty reads as the kind."""
    slides: tuple[str, ...] = ()
    """A carousel's further images, relative to the media root like `path`."""
    youtube: dict[str, str] = field(default_factory=dict)
    """The YouTube choices (title, privacy, category, tags, publish_at, thumbnail, synthetic);
    see domain.marketing.youtube. Empty: the shared title and caption, public, Howto & Style."""
    followups: dict[str, str] = field(default_factory=dict)
    """Words that go public right after the post, approved with it: the first comment per
    platform, and a story's `story_name`, `story_price` and `story_sizes`. Empty: none."""

    def with_copy(self, caption: str, title: str = "") -> Asset:
        return replace(self, caption=caption or self.caption, title=title or self.title)

    def with_package(self, **changes: object) -> Asset:
        """Some package fields changed; an unknown name is a mistake, never silently dropped."""
        known = {f.name for f in fields(self)}
        unknown = sorted(set(changes) - known)
        if unknown:
            msg = f"not a package field: {', '.join(unknown)}"
            raise ValueError(msg)
        return replace(self, **changes)  # type: ignore[arg-type]

    @property
    def post_format(self) -> str:
        if self.format:
            return self.format
        return "reel" if self.kind is AssetKind.VIDEO else "image"

    @property
    def is_story(self) -> bool:
        return self.post_format == "story"

    def caption_for(self, platform: str) -> str:
        """The words for one platform: its own caption, else the shared one, else the other
        platform's own (a package with only an Instagram caption still posts on Facebook)."""
        own = {INSTAGRAM: self.ig_caption, FACEBOOK: self.fb_caption}.get(platform, "")
        for words in (own, self.caption, self.ig_caption, self.fb_caption):
            if words.strip():
                return words.strip()
        return ""

    def text_for(self, platform: str) -> str:
        """What is posted: the caption plus any package hashtag it does not already carry."""
        words = self.caption_for(platform)
        missing = [tag for tag in self.hashtags if tag.lower() not in words.lower()]
        if platform == FACEBOOK and self.link and self.link not in words:
            words = f"{words}\n\n{self.link}".strip()
        return f"{words}\n\n{' '.join(missing)}".strip() if missing else words

    def version(self, media_sha: str) -> str:
        """The content version: every word of the package plus the media, as one short digest.

        Any change to any of them is a new version, so an approval given for the old one no
        longer matches.
        """
        parts = [
            f"caption={self.caption}",
            f"title={self.title}",
            *(f"{name}={_flat(getattr(self, name))}" for name in PACKAGE),
            f"media={media_sha}",
        ]
        if self.youtube:  # only when set, so older assets keep the version they were approved at
            parts.append("youtube=" + ",".join(f"{k}:{v}" for k, v in sorted(self.youtube.items())))
        if self.followups:  # only when set, for the same reason
            parts.append("followups=" + json.dumps(self.followups, sort_keys=True))
        return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:16]

    def queued(self) -> Asset:
        if self.status is not AssetStatus.DRAFT:
            return self
        return replace(self, status=AssetStatus.QUEUED)

    def outcome(self, platform: str, url: str, error: str) -> Asset:
        live = {**self.published, platform: url} if url else self.published
        failed = {**self.errors, platform: error} if error else self.errors
        if live and failed:
            status = AssetStatus.PARTIAL
        elif live:
            status = AssetStatus.PUBLISHED
        else:
            status = AssetStatus.FAILED
        return replace(self, published=live, errors=failed, status=status)

    def rejected(self) -> Asset:
        return replace(self, status=AssetStatus.REJECTED)

    def describe(self) -> str:
        where = ", ".join(f"{p}: {u}" for p, u in self.published.items())
        return (
            f"{self.id} [{self.brand} {self.kind.value}] {self.status.value} - "
            f"{self.product_title or self.title or 'untitled'}" + (f" ({where})" if where else "")
        )


@dataclass(frozen=True, slots=True)
class PlanItem:
    day: date
    format: str
    """image | video | carousel | story."""
    platforms: tuple[str, ...]
    product_url: str = ""
    angle: str = ""
    """The idea in a line: why this product, why now, what feeling."""
    owner: str = ""
    asset_id: str = ""
    status: str = "planned"


@dataclass(frozen=True, slots=True)
class Plan:
    id: str
    brand: str
    title: str
    created_at: datetime
    strategy: str
    items: tuple[PlanItem, ...] = ()

    def due_on(self, day: date) -> tuple[PlanItem, ...]:
        return tuple(item for item in self.items if item.day == day)

    def describe(self) -> str:
        lines = [f"{self.title} ({self.brand}) - {len(self.items)} posts", self.strategy]
        lines.extend(
            f"  {i.day:%a %d %b}  {i.format:<8} {'/'.join(i.platforms):<28} {i.angle}"
            for i in self.items
        )
        return "\n".join(lines)


def _flat(value: object) -> str:
    if isinstance(value, tuple | list):
        return ",".join(str(v) for v in value)
    return str(value)
