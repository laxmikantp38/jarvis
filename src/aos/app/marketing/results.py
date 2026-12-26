"""What each published image post looked like, and how it did.

The studio notes the look of every image it makes (style, tone, layout, the
headline and its pattern, the product and its category) and, when the post
goes out, where and when. The numbers are not kept here: they live in the
`social_insight` table, filled by the daily marketing run (see
`aos.app.marketing.insights`), and `records` reads them from there, so "what
works" and the dashboard see the same figures. Numbers stored in this file by
an earlier version are still read for posts the table has none for.

Kept in a small JSON file in the state folder: a few hundred rows a year, read
whole and written whole.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import datetime
from pathlib import Path

from aos.app.marketing.insights import SocialInsights
from aos.ports.media import PostDesign, Product

log = logging.getLogger(__name__)

ENGAGEMENT = ("likes", "comments", "shares", "saved", "reactions")
"""What counts as engagement: Instagram's own names, plus Facebook's reactions."""
GARMENT_WORDS = (
    "anarkali anarkalis saree sarees lehenga lehengas kurta kurtas kurti kurtis suit suits "
    "gown gowns dupatta dupattas co-ord co-ords set sets salwar sharara gharara ethnic wear "
    "tee tees hoodie hoodies"
)
GARMENTS = frozenset(GARMENT_WORDS.split())
SHORT = 3


@dataclass(frozen=True, slots=True)
class PostRecord:
    asset_id: str
    brand: str
    product_url: str
    product_title: str
    category: str
    style: str
    tone: str
    layout: str
    headline: str
    made_at: str
    published_at: str = ""
    platform: str = ""
    post_id: str = ""
    first: dict[str, int] = field(default_factory=dict)
    """Numbers at about 48 hours."""
    week: dict[str, int] = field(default_factory=dict)
    """Numbers at about seven days."""

    @property
    def pattern(self) -> str:
        return headline_pattern(self.headline)

    @property
    def metrics(self) -> dict[str, int]:
        """The latest numbers there are; empty until the post has been measured."""
        return self.week or self.first

    @property
    def measured(self) -> bool:
        return bool(self.metrics)

    @property
    def engagement(self) -> int:
        return sum(self.metrics.get(name, 0) for name in ENGAGEMENT)

    @property
    def reach(self) -> int:
        return self.metrics.get("reach", 0)

    @property
    def look(self) -> str:
        tone = f" {self.tone}" if self.tone else ""
        return f"{self.style}{tone} {self.layout}"


def headline_pattern(headline: str) -> str:
    """A coarse family for a headline, so 'what works' can compare like with like."""
    text = headline.replace("/", " ").strip()
    words = [word.strip(".,!:;'\"").lower() for word in text.split()]
    if text.endswith("?"):
        return "question"
    names_garment = any(word in GARMENTS for word in words)
    if len(words) <= SHORT:
        return "adjective + garment" if names_garment else "short mood line"
    return "line naming the garment" if names_garment else "longer mood line"


@dataclass(frozen=True)
class PostResults:
    path: Path
    insights: SocialInsights | None = None
    """Where the numbers are fetched to and read from; None reads only this file."""

    def records(self, brand: str = "") -> list[PostRecord]:
        mine = [r for r in self._stored() if not brand or r.brand == brand]
        measured = self._numbers() if mine else {}
        return [_with(r, measured.get(r.asset_id)) for r in mine]

    def refresh(self, brand: str) -> int:
        """Fetch the numbers that are due for the brand; 0 when nothing can measure."""
        return self.insights.refresh(brand) if self.insights is not None else 0

    def _numbers(self) -> dict[str, tuple[dict[str, int], dict[str, int]]]:
        if self.insights is None:
            return {}
        try:
            return self.insights.numbers()
        except Exception:  # unreadable numbers leave the records as they were, never invented
            log.exception("post numbers could not be read")
            return {}

    def _stored(self) -> list[PostRecord]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            log.warning("post results at %s are unreadable; starting afresh", self.path)
            return []
        known = {f.name for f in fields(PostRecord)}
        return [
            PostRecord(**{k: v for k, v in row.items() if k in known})
            for row in raw.get("posts", [])
            if isinstance(row, dict)
        ]

    def designed(
        self, asset_id: str, brand: str, made: tuple[Product, PostDesign], when: datetime
    ) -> None:
        product, design = made
        record = PostRecord(
            asset_id=asset_id,
            brand=brand,
            product_url=product.url,
            product_title=product.title,
            category=product.category,
            style=design.style,
            tone=design.tone if design.style == "poster" else "",
            layout=design.layout,
            headline=design.headline,
            made_at=when.isoformat(),
        )
        rows = [r for r in self._stored() if r.asset_id != asset_id]
        self._save([*rows, record])

    def published(self, asset_id: str, links: dict[str, str], when: datetime) -> None:
        """Note where a made post went live; Instagram is measured when it is one of them."""
        if not links:
            return
        platform = "instagram" if "instagram" in links else sorted(links)[0]
        post_id = links[platform].rsplit("|", 1)[-1]
        rows = self._stored()
        changed = [
            replace(
                r,
                published_at=r.published_at or when.isoformat(),
                platform=platform,
                post_id=post_id,
            )
            if r.asset_id == asset_id
            else r
            for r in rows
        ]
        if changed != rows:
            self._save(changed)

    def forget(self, asset_id: str) -> None:
        """Drop a deleted post, so it no longer counts towards what works."""
        rows = self._stored()
        kept = [r for r in rows if r.asset_id != asset_id]
        if len(kept) != len(rows):
            self._save(kept)

    def _save(self, rows: list[PostRecord]) -> None:
        """Never raises: a full disk must not turn a post that went live into an error."""
        partial = self.path.with_suffix(".part")
        document = {"posts": [asdict(r) for r in rows]}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            partial.write_text(json.dumps(document, indent=1), encoding="utf-8")
            os.replace(partial, self.path)
        except OSError:
            log.exception("could not save post results to %s", self.path)


def _with(record: PostRecord, numbers: tuple[dict[str, int], dict[str, int]] | None) -> PostRecord:
    """The record with its numbers from the table; as stored when the table has none."""
    if not numbers or not (numbers[0] or numbers[1]):
        return record
    first, week = numbers
    return replace(record, first=first, week=week)
