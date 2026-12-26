"""Composition for social publishing: the publication table and the Meta health watch.

Brands that share one Meta account (GHUMR and GHUMR Bazaar post to the same Page) are
grouped, so the account is checked once and alerted on once, for both.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.publication_repository import SqlitePublicationRepository
from aos.adapters.social.meta_graph import MetaGraph
from aos.adapters.social.meta_health import check_account
from aos.adapters.system.settings import BrandSettings, Settings
from aos.app.marketing.social_health import Account, SocialHealth
from aos.app.marketing.studio import Studio
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.marketing.account_health import AccountHealth
from aos.entrypoints.service.keychain import secret
from aos.entrypoints.service.notify_wiring import TeamNotify
from aos.entrypoints.service.team_wiring import TOKEN_ALARMS, YOUTUBE_ALARMS
from aos.entrypoints.service.youtube_wiring import youtube_health
from aos.ports.channel import Channel

HEALTH_FILE = "meta-health.json"


def attach_social(
    settings: Settings,
    studio: Studio,
    sessions: sessionmaker[Session],
    notify: Callable[[str], None],
) -> SocialHealth:
    """Keep publications in SQLite and return the health watch, wired to the 190 alarm."""
    studio.publications = SqlitePublicationRepository(sessions)
    watch = social_health(settings, notify)
    TOKEN_ALARMS.clear()
    TOKEN_ALARMS.append(watch.token_rejected)
    watch.youtube = youtube_health(settings, notify)
    YOUTUBE_ALARMS.clear()
    YOUTUBE_ALARMS.append(watch.youtube.revoked)
    return watch


def social_health(settings: Settings, notify: Callable[[str], None]) -> SocialHealth:
    return SocialHealth(
        accounts=lambda: meta_accounts(settings.marketing.brands),
        state_file=paths.state_dir(settings.environment) / HEALTH_FILE,
        notify=notify,
        now=utc_now,
    )


def meta_accounts(brands: list[BrandSettings]) -> list[Account]:
    """One entry per distinct (Page, Instagram) pair, naming every brand that posts there."""
    groups: dict[tuple[str, str], list[BrandSettings]] = {}
    for brand in brands:
        if brand.facebook_page_id:
            pair = (brand.facebook_page_id, brand.instagram_user_id)
            groups.setdefault(pair, []).append(brand)
    found: list[Account] = []
    for (page, ig), members in groups.items():
        names = tuple(b.key for b in members)
        key = f"{page}/{ig or '-'}"
        found.append(Account(key, names, _checker(key, (page, ig), members, names)))
    return found


def _checker(
    key: str, ids: tuple[str, str], members: list[BrandSettings], names: tuple[str, ...]
) -> Callable[[datetime], AccountHealth]:
    def check(now: datetime) -> AccountHealth:
        token = next((t for b in members if (t := secret(f"meta_token_{b.key}"))), "")
        if not token:
            missing = ", ".join(f"meta_token_{b}" for b in names)
            return AccountHealth(key, names, now, errors=(f"no token is stored ({missing})",))
        page, ig = ids
        return check_account(MetaGraph(page, token, ig), names, now)

    return check


def health_alert(channels: list[Channel]) -> Callable[[str], None]:
    """A health alert, sent the way a team message goes: to his phone first."""
    notify = TeamNotify(channels)
    return lambda text: notify("meta-health", text, ())


def daily_social_checks(studio: Studio, social: SocialHealth | None) -> None:
    """The daily run's share: settle stale in-flight posts, then check every Meta account."""
    studio.publishing.reconcile()
    if social is not None:
        social.run()
