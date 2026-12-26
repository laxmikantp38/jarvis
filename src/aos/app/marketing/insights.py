"""The numbers of published posts: fetched by the daily run, kept in `social_insight`.

This is the one place post numbers come from. The daily marketing run calls `refresh`
for each brand; it asks the platform for every live post that is due (about 48 hours
old, then a week) and stores what came back. A metric the platform would not give is
stored as None with the reason, never as 0, and is asked again on a later day, at most
`MAX_TRIES` times per stage. Test posts were never sent anywhere and are never measured.

"What works" reads its numbers from here (see `PostResults`), so the brief, the
dashboard and the tools all see the same figures.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from aos.domain.marketing.insight import FIRST, MANUAL, WEEK, SocialInsight, shaped
from aos.domain.marketing.publication import LIVE, Publication, PublicationStatus
from aos.ports.media import MediaError
from aos.ports.persistence.publication import PublicationRepository
from aos.ports.persistence.social_insight import SocialInsightRepository

log = logging.getLogger(__name__)

FIRST_LOOK = timedelta(hours=48)
WEEK_LOOK = timedelta(days=7)
GIVE_UP = timedelta(days=30)
"""After this a post that never gave numbers is left alone."""
MAX_TRIES = 3
SCAN = 500
NO_NUMBERS = "{platform} gave no numbers for this post"
SCOPE_HINT = {
    "instagram": "; the token may lack instagram_manage_insights and read_insights",
    "facebook": "; the token may lack read_insights",
}
TEST_REASON = "test post: nothing was published, so there are no numbers"

Measure = Callable[[str, str, str], dict[str, int] | None]
"""(brand, platform, post id) -> the post's numbers, or None when no account is connected."""


@dataclass(frozen=True)
class SocialInsights:
    store: SocialInsightRepository
    publications: PublicationRepository
    brand_of: Callable[[str], str]
    """An asset id -> its brand, empty when the asset is unknown."""
    measure: Measure
    now: Callable[[], datetime]
    lacking: Callable[[str, str], str] = lambda brand, platform: ""
    """(brand, platform) -> the insight scopes the token lacks, from the health check; empty
    when none are known to be missing."""

    def refresh(self, brand: str) -> int:
        """Measure every live post of the brand that is due; returns how many were asked."""
        now = self.now()
        live = [p for p in self.published() if not p.is_test and self.brand_of(p.asset_id) == brand]
        readings = self.readings([p.id for p in live])
        asked = 0
        for publication in live:
            stage = due(publication, readings.get(publication.id, []), now)
            if stage and self._read(brand, publication, stage, now):
                asked += 1
        return asked

    def measure_now(self, publication: Publication) -> SocialInsight | None:
        """A reading asked for by hand; None for a test post or one not live."""
        if publication.is_test or publication.status is not PublicationStatus.PUBLISHED:
            return None
        brand = self.brand_of(publication.asset_id)
        if not self._read(brand, publication, MANUAL, self.now()):
            return None
        found = self.readings([publication.id]).get(publication.id, [])
        return found[-1] if found else None

    def published(self) -> list[Publication]:
        """Every post that went out (test or live), newest first."""
        return [
            p
            for p in self.publications.recent(SCAN)
            if p.status is PublicationStatus.PUBLISHED and p.platform_post_id
        ]

    def readings(self, ids: list[str]) -> dict[str, list[SocialInsight]]:
        """Each publication's readings, oldest first."""
        found: dict[str, list[SocialInsight]] = {}
        for reading in self.store.for_publications(ids):
            found.setdefault(reading.publication_id, []).append(reading)
        return found

    def numbers(self) -> dict[str, tuple[dict[str, int], dict[str, int]]]:
        """{asset id: (numbers at 48 hours, numbers at a week)} of every live post, from its
        Instagram post when it went there, else its first platform. Assets with no numbers
        yet are left out."""
        chosen: dict[str, Publication] = {}
        for publication in sorted(self.published(), key=_preference):
            if publication.mode == LIVE:
                chosen.setdefault(publication.asset_id, publication)
        readings = self.readings([p.id for p in chosen.values()])
        found: dict[str, tuple[dict[str, int], dict[str, int]]] = {}
        for asset_id, publication in chosen.items():
            mine = readings.get(publication.id, [])
            first, week = _latest(mine, FIRST), _latest(mine, WEEK)
            if first or week:
                found[asset_id] = (first, week)
        return found

    def _read(self, brand: str, publication: Publication, stage: str, now: datetime) -> bool:
        """Ask once and store the answer; False when no account is connected (nothing asked)."""
        platform = publication.platform
        try:
            numbers = self.measure(brand, platform, publication.platform_post_id)
        except (MediaError, OSError, ValueError) as failure:
            log.debug("numbers for %s not read: %s", publication.id, failure)
            numbers = {}
        if numbers is None:
            return False
        metrics = shaped(platform, numbers)
        missing = [name for name, value in metrics.items() if value is None]
        reason = self._reason(brand, platform, bool(numbers)) if missing else ""
        self.store.add(SocialInsight(publication.id, stage, now, metrics, reason))
        return True

    def _reason(self, brand: str, platform: str, some: bool) -> str:
        lacking = self.lacking(brand, platform).strip()
        if lacking:
            return f"token lacks {lacking}"
        if some:
            return f"{platform} did not give these for this post"
        return NO_NUMBERS.format(platform=platform) + SCOPE_HINT.get(platform, "")


def due(publication: Publication, readings: list[SocialInsight], now: datetime) -> str:
    """'48h' or '7d' when that reading is owed, else empty."""
    if publication.published_at is None:
        return ""
    age = now - publication.published_at
    if age > GIVE_UP and not any(r.measured for r in readings):
        return ""
    if age >= WEEK_LOOK and _open(readings, WEEK):
        return WEEK
    if age >= FIRST_LOOK and _open(readings, FIRST) and not _has(readings, WEEK):
        return FIRST
    return ""


def _has(readings: list[SocialInsight], stage: str) -> bool:
    return any(r.stage == stage for r in readings)


def _open(readings: list[SocialInsight], stage: str) -> bool:
    """Not yet measured at this stage, and not given up on."""
    mine = [r for r in readings if r.stage == stage]
    return not any(r.measured for r in mine) and len(mine) < MAX_TRIES


def _latest(readings: list[SocialInsight], stage: str) -> dict[str, int]:
    measured = [r for r in readings if r.stage == stage and r.measured]
    return measured[-1].available if measured else {}


def _preference(publication: Publication) -> tuple[bool, str]:
    """Instagram first, then the others by name."""
    return publication.platform != "instagram", publication.platform
