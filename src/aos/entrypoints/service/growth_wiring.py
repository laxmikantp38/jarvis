"""Composition for the Chief Growth Officer: the Business API client, the store, the service, the tools.

Reads the Business API key from the keychain at call time (service aos). Registers `growth.spend`'s
gate on the executor so a refused spend (paid advertising, over the ceiling) never reaches him as
an approval card.
"""

from __future__ import annotations

import urllib.parse
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from aos.adapters.persistence.growth_store import FileGrowthStore
from aos.adapters.system.settings import Settings
from aos.adapters.web.business_api import FixtureBusinessApi, HttpBusinessApi
from aos.adapters.web.google_reporting import FixtureGoogleReporting, HttpGoogleReporting
from aos.adapters.web.shop_look import look
from aos.app.execution.executor import Executor
from aos.app.growth.brevity import compact
from aos.app.growth.chiku_tools import chiku_brief_tools
from aos.app.growth.ideas import IdeaSnapshots, idea_gate, ideas_text
from aos.app.growth.plan import PlanSnapshots, plan_gate
from aos.app.growth.service import WORKSPACE, GrowthService
from aos.app.growth.shop_watch import ShopWatch
from aos.app.growth.tools import SPEND, growth_tools
from aos.app.marketing.chiku.briefs import BriefDesk
from aos.app.system.state import SystemState
from aos.app.team.team import Team
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.execution.permission import IDEA_TOOL, PLAN_TOOL
from aos.domain.notification.plain_words import tidy
from aos.domain.scheduling.trigger import NotificationClass
from aos.domain.team.members import GROWTH
from aos.entrypoints.service.keychain import secret
from aos.entrypoints.service.learning_wiring import attach_learning
from aos.ports.business import BusinessApi
from aos.ports.execution import Tool
from aos.ports.notification import NotificationRequest, Notifier
from aos.ports.reporting import GoogleReporting

PLAN_LOOK_BACK = 100
IDEA_LOOK_BACK = 1000


def business_api(settings: Settings) -> BusinessApi:
    g = settings.growth
    if g.source == "fixtures":
        return FixtureBusinessApi(Path(g.fixtures_dir))
    return HttpBusinessApi(g.api_base_url, lambda: secret(g.key_name))


def google_reporting(settings: Settings) -> GoogleReporting:
    """GA4, Search Console and Merchant Center, read-only; with no key or no property it answers 'not connected'."""
    g = settings.growth
    if g.source == "fixtures":
        return FixtureGoogleReporting(Path(g.fixtures_dir))
    return HttpGoogleReporting(
        lambda: secret(g.google_key_name),
        g.ga4_property_id,
        g.search_console_site,
        merchant_account=g.merchant_account_id,
    )


def shop_host(settings: Settings) -> str:
    """The shop's own address (from the Business API url), to tell its products from another site's."""
    return urllib.parse.urlsplit(settings.growth.api_base_url).hostname or ""


def says_as_kabir(settings: Settings, text: str) -> str:
    """His own name in front, so the owner knows who is speaking and can answer him."""
    name = settings.growth.name
    return text if text.startswith(f"{name}:") else f"{name}: {text}"


def message_owner(settings: Settings, notifier: Notifier) -> Callable[[str, bool], None]:
    """Zara starting a message: through the notifier, so quiet hours, modes and the daily
    budget apply. Important only changes its class; the reminders and calls come from
    `team.important` on his job, as for every member."""

    def send(text: str, important: bool) -> None:
        short = compact(tidy(text), settings.growth.message_max_chars)
        notifier.submit(
            NotificationRequest(
                dedupe_key=f"growth-message:{uuid4().hex}",
                title="",
                body=says_as_kabir(settings, short),
                notification_class=(
                    NotificationClass.IMPORTANT if important else NotificationClass.NORMAL
                ),
                due_at=utc_now(),
                project_key=WORKSPACE,
                speaker=GROWTH,
            )
        )

    return send


def growth_service(
    settings: Settings,
    team: Team,
    paused: SystemState,
    api: BusinessApi | None = None,
    notifier: Notifier | None = None,
) -> GrowthService:
    g = settings.growth
    wiring = team.wiring
    return GrowthService(
        api=api or business_api(settings),
        store=FileGrowthStore(paths.data_dir(settings.environment) / "growth" / WORKSPACE),
        now=utc_now,
        zone=settings.zone,
        tell=lambda text: wiring.notify("growth", says_as_kabir(settings, text), ()),
        message=message_owner(settings, notifier) if notifier is not None else None,
        paused=lambda: paused.paused,
        enabled=g.enabled,
        daily_at=g.daily_time,
        weekly_day=g.weekly_day,
        ceiling=Decimal(str(g.monthly_ceiling)),
        assign=team.assign,
        reporting=google_reporting(settings),
        shop_host=shop_host(settings),
        max_messages_per_day=g.max_messages_per_day,
        message_max=g.message_max_chars,
    )


def shop_watches(settings: Settings, tell: Callable[[str], None]) -> list[ShopWatch]:
    """One watch for the shop and one for each other site named in `watch_also`."""
    g = settings.growth
    if not g.watch_shop or g.source == "fixtures":
        return []
    hosts = [shop_host(settings), *(h.strip().lower() for h in g.watch_also)]
    return [ShopWatch(h, look, tell, settings.zone) for h in dict.fromkeys(hosts) if h]


def shop_news(notifier: Notifier) -> Callable[[str], None]:
    """The shop is down or back: always sent, whatever else went out today."""

    def send(text: str) -> None:
        notifier.submit(
            NotificationRequest(
                dedupe_key=f"shop:{uuid4().hex}",
                title="",
                body=text,
                notification_class=NotificationClass.NORMAL,
                due_at=utc_now(),
                project_key=WORKSPACE,
            )
        )

    return send


def attach_growth(
    settings: Settings,
    team: Team,
    executor: Executor,
    tools: dict[str, Tool],
    paused: SystemState,
    notifier: Notifier | None = None,
    briefs: BriefDesk | None = None,
) -> GrowthService:
    service = growth_service(settings, team, paused, notifier=notifier)
    tools.update(
        growth_tools(
            service,
            lambda: ideas_text(
                executor.approvals.recent(IDEA_LOOK_BACK),
                utc_now(),
                settings.growth.idea_memory_days,
            ),
        )
    )
    if notifier is not None:
        service.shops = shop_watches(settings, shop_news(notifier))
    service.learning = attach_learning(settings, team, tools, lambda: paused.paused, notifier)
    if briefs is not None:
        tools.update(chiku_brief_tools(briefs))
    executor.gates[SPEND] = service.spend_gate
    limit = settings.growth.message_max_chars
    executor.snapshots[PLAN_TOOL] = PlanSnapshots(limit)
    today = lambda: (utc_now().astimezone(settings.zone).date(), settings.zone, utc_now())  # noqa: E731
    executor.gates[PLAN_TOOL] = plan_gate(
        lambda: executor.approvals.recent(PLAN_LOOK_BACK),
        today,
        settings.marketing.plan_max_per_day,
        timedelta(minutes=settings.marketing.plan_gap_minutes),
        limit,
    )
    executor.snapshots[IDEA_TOOL] = IdeaSnapshots(limit)
    executor.gates[IDEA_TOOL] = idea_gate(
        lambda: executor.approvals.recent(IDEA_LOOK_BACK),
        today,
        settings.growth.ideas_per_day,
        settings.growth.idea_memory_days,
    )
    return service
