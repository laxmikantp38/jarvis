"""A piece of creative, from draft to live, and the plan it belongs to.

The status only moves forward, and "published" is per platform: a post that
went out on Instagram but failed on Facebook is not a success with a footnote,
it is two different facts, and both are kept.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import StrEnum

TEMPLATE = "template"
"""A video edited from stills with a template: real footage of the product, not AI."""
AI_FOOTAGE = "nvidia-cosmos"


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

    def with_copy(self, caption: str, title: str = "") -> Asset:
        return replace(self, caption=caption or self.caption, title=title or self.title)

    def queued(self) -> Asset:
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
