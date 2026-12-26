"""Post numbers: the `social_insight` store, hung on the studio's post results.

Nothing here runs by itself. The daily marketing run measures what is due through
`Studio.what_works(refresh=True)`, and the dashboard reads what was stored.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.publication_repository import SqlitePublicationRepository
from aos.adapters.persistence.sqlite.social_insight_repository import (
    SqliteSocialInsightRepository,
)
from aos.adapters.system.settings import Settings
from aos.app.marketing.insights import SocialInsights
from aos.app.marketing.social_health import SocialHealth
from aos.app.marketing.studio import Studio
from aos.common.timeutil import utc_now
from aos.entrypoints.service.social_wiring import social_health

READ = "read_insights"


def lacking_from(health: SocialHealth) -> Callable[[str, str], str]:
    """(brand, platform) -> the insight scopes the last Meta health check found missing."""

    def lacking(brand: str, platform: str) -> str:
        found = next((h for h in health.last().values() if brand in h.brands), None)
        if found is None:
            return ""
        wanted = [s for s in found.missing_insights if platform == "instagram" or s == READ]
        return " and ".join(wanted)

    return lacking


def with_insights(studio: Studio, sessions: sessionmaker[Session], settings: Settings) -> Studio:
    """The studio, its post results now reading and fetching numbers through `social_insight`,
    so "what works", the daily run and the dashboard share one store.

    The reason a number is missing comes from the last Meta health check (its state file),
    so it can say which permission the token lacks.
    """

    def brand_of(asset_id: str) -> str:
        asset = studio.assets.get(asset_id)
        return asset.brand if asset is not None else ""

    insights = SocialInsights(
        store=SqliteSocialInsightRepository(sessions),
        publications=SqlitePublicationRepository(sessions),
        brand_of=brand_of,
        measure=studio.measure,
        now=utc_now,
        lacking=lacking_from(social_health(settings, lambda text: None)),
    )
    if studio.results is not None:
        studio.results = replace(studio.results, insights=insights)
    return studio
