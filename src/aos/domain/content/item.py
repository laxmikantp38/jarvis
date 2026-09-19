"""One thing to publish, from the idea to what it taught.

An item exists the moment there is an idea and nothing else. That matters: the
ideas arrive on the drive and die if capturing one requires filling in a title,
a hook and three sets of tags. Everything after `idea` is optional until the
stage that needs it.

Copy is per platform, never one text reused across three. A caption that works
on Instagram reads as filler on YouTube, and posting the same words everywhere
is how a channel stays small.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import StrEnum


class Stage(StrEnum):
    IDEA = "idea"
    CONCEPT = "concept"
    ASSETS = "assets"
    DRAFTED = "drafted"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    MEASURED = "measured"

    @property
    def is_ready_to_ship(self) -> bool:
        """Drafted or better counts as pipeline. An idea does not."""
        return _ORDER[self] >= _ORDER[Stage.DRAFTED]

    @property
    def needs_footage_in_hand(self) -> bool:
        """Only while it is still ahead of him.

        Once something is published, whether it had footage is history rather
        than a precondition. Refusing to record what actually went out is the
        invariant arguing with reality, and reality wins.
        """
        return self.is_ready_to_ship and not self.is_out

    @property
    def is_out(self) -> bool:
        return self in {Stage.PUBLISHED, Stage.MEASURED}

    def can_advance_to(self, later: Stage) -> bool:
        return _ORDER[later] > _ORDER[self]


_ORDER = {stage: n for n, stage in enumerate(Stage)}


class Platform(StrEnum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"


class Format(StrEnum):
    TRAVEL = "travel"
    """Needs real footage. Three days a week of it exist."""

    OFFICE = "office"
    TALKING_HEAD = "talking head"
    """Footage-light: shootable in ten minutes at a desk (FR-54)."""

    SCREEN = "screen"
    """Footage-free entirely."""

    @property
    def needs_footage(self) -> bool:
        return self is Format.TRAVEL

    @property
    def is_footage_light(self) -> bool:
        return self in {Format.TALKING_HEAD, Format.SCREEN}


@dataclass(frozen=True, slots=True)
class Copy:
    """What actually gets pasted, per platform."""

    platform: Platform
    title: str = ""
    hook: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    caption: str = ""

    @property
    def is_complete(self) -> bool:
        return bool(self.title and self.hook)

    def bundle(self) -> str:
        lines = [f"--- {self.platform.value} ---"]
        if self.title:
            lines.append(f"Title: {self.title}")
        if self.hook:
            lines.append(f"Hook: {self.hook}")
        if self.description:
            lines.append(f"Description: {self.description}")
        if self.caption:
            lines.append(f"Caption: {self.caption}")
        if self.tags:
            lines.append("Tags: " + " ".join(f"#{t.lstrip('#')}" for t in self.tags))
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class ContentItem:
    id: str
    idea: str
    created_at: datetime
    stage: Stage = Stage.IDEA
    content_format: Format = Format.TALKING_HEAD
    concept: str = ""
    footage_ref: str = ""
    thumbnail_idea: str = ""
    publish_on: date | None = None
    platforms: tuple[Platform, ...] = ()
    copy: tuple[Copy, ...] = ()
    learnings: str = ""

    def __post_init__(self) -> None:
        if not self.idea.strip():
            msg = "an item with no idea is an empty row"
            raise ValueError(msg)
        if self.stage is Stage.SCHEDULED and self.publish_on is None:
            msg = "scheduled for when?"
            raise ValueError(msg)
        if (
            self.content_format.needs_footage
            and self.stage.needs_footage_in_hand
            and not self.footage_ref
        ):
            msg = f"{self.id}: a travel piece cannot be drafted without footage"
            raise ValueError(msg)

    @property
    def is_ready(self) -> bool:
        return self.stage.is_ready_to_ship

    def copy_for(self, platform: Platform) -> Copy | None:
        return next((c for c in self.copy if c.platform is platform), None)

    @property
    def missing_copy(self) -> tuple[Platform, ...]:
        """Platforms targeted but not written for. Never silently reused."""
        return tuple(
            platform
            for platform in self.platforms
            if (existing := self.copy_for(platform)) is None or not existing.is_complete
        )

    def advanced_to(self, stage: Stage) -> ContentItem:
        if not self.stage.can_advance_to(stage):
            msg = f"{self.id} is already {self.stage.value}"
            raise ValueError(msg)
        return replace(self, stage=stage)

    def with_copy(self, written: Copy) -> ContentItem:
        others = tuple(c for c in self.copy if c.platform is not written.platform)
        return replace(self, copy=(*others, written))

    def scheduled_for(self, day: date) -> ContentItem:
        return replace(self, publish_on=day, stage=Stage.SCHEDULED)

    def describe(self) -> str:
        when = f" -> {self.publish_on:%a %d %b}" if self.publish_on else ""
        return f"[{self.stage.value}] {self.idea} ({self.content_format.value}){when}"

    def publication_bundle(self) -> str:
        """Everything needed to publish, in one approval (FR-55)."""
        header = [self.idea]
        if self.thumbnail_idea:
            header.append(f"Thumbnail: {self.thumbnail_idea}")
        if self.publish_on:
            header.append(f"Publish: {self.publish_on:%a %d %b}")
        missing = self.missing_copy
        if missing:
            header.append("NOT READY - no copy written for: " + ", ".join(p.value for p in missing))
        return "\n".join([*header, "", *(c.bundle() for c in self.copy)])


@dataclass(frozen=True, slots=True)
class Performance:
    """Entered by hand at MVP. Nothing here is inferred."""

    item_id: str
    platform: Platform
    measured_on: date
    views: int = 0
    watch_seconds: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    saves: int = 0
    followers_gained: int = 0
    revenue_paise: int = 0
    extra: dict[str, int] = field(default_factory=dict)

    @property
    def followers_per_thousand_views(self) -> float | None:
        """None rather than zero when there is nothing to divide by."""
        if self.views == 0:
            return None
        return self.followers_gained / (self.views / 1000)
