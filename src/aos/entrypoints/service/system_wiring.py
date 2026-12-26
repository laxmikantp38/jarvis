"""Wiring for the always-on parts: the health page and the watchdog's way to the owner."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from importlib import metadata

import psutil  # type: ignore[import-untyped,unused-ignore]
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.persistence.sqlite.trigger_repository import SqliteTriggerRepository
from aos.adapters.persistence.sqlite.usage_repository import SqliteUsageRepository
from aos.adapters.system.alarm import SilentAlarm, SystemAlarm
from aos.adapters.system.file_heartbeat import FileHeartbeat
from aos.adapters.system.settings import Settings
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageService
from aos.app.events.bus import EventBus, announcer
from aos.app.notification.escalator import Escalator
from aos.app.notification.important_tool import IMPORTANT
from aos.app.scheduling.scheduler import Scheduler
from aos.app.scheduling.waking import Waking
from aos.app.system.actions import SystemActions
from aos.app.system.health import HealthService
from aos.app.system.lifecycle import Lifecycle, RunMarker
from aos.app.system.loop import TickLoop
from aos.app.system.role import RoleKeeper
from aos.app.system.state import SystemState
from aos.app.system.watchdog import Watchdog
from aos.app.team.team import Team
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.scheduling.trigger import Kind, NotificationClass, Trigger
from aos.entrypoints.service.escalation_wiring import build_escalator, important_tool
from aos.platforms import part
from aos.ports.channel import Channel
from aos.ports.execution import Tool
from aos.ports.notification import NotificationRequest
from aos.ports.persistence.work import EventStore

TICK_SECONDS = 20.0


def _health(  # noqa: PLR0913, PLR0917 - the things the health page looks at
    settings: Settings,
    sessions: sessionmaker[Session],
    loop: TickLoop,
    team: Team,
    usage_repo: SqliteUsageRepository,
    ai: AiRegistry,
    channels: list[Channel],
    pause: SystemState,
    role: RoleKeeper | None = None,
) -> HealthService:
    def probe_db() -> None:
        with sessions() as session:
            session.execute(text("select 1"))

    def telegram() -> tuple[bool, bool, str]:
        """(expected here, configured, why it is missing)."""
        if not settings.is_live:
            return False, False, ""
        cfg = settings.telegram
        if not cfg.enabled:
            return True, False, "Telegram is switched off"
        if not cfg.chat_id:
            return True, True, "no chat id is set"
        return True, True, "no bot token is stored"

    return HealthService(
        now=utc_now,
        started_at=utc_now(),
        version=app_version(),
        probe_db=probe_db,
        loop=loop,
        team=team,
        usage=UsageService(usage_repo, ai, settings.zone, utc_now),
        channels=channels,
        telegram=telegram,
        state=pause,
        disk_path=paths.data_dir(settings.environment),
        extra=lambda: _this_computer(role),
    )


@cache
def _capabilities() -> dict[str, bool]:
    """Looked once a run: some checks ask the system, which takes a second."""
    found: dict[str, bool] = part("capabilities").capabilities()
    return found


def _this_computer(role: RoleKeeper | None) -> dict[str, object]:
    return {
        "role": role.as_json() if role is not None else None,
        "capabilities": _capabilities(),
    }


def _boot_time() -> datetime | None:
    try:
        return datetime.fromtimestamp(psutil.boot_time(), UTC)
    except Exception:
        return None


def app_version() -> str:
    try:
        return metadata.version("aos")
    except metadata.PackageNotFoundError:
        return "unknown"


def _alert(notifier: ChannelNotifier, bus: EventBus) -> Callable[[str, str, str], None]:
    """A watchdog finding: to the owner's phone through the notifier, and into the app feed."""

    def alert(key: str, title: str, body: str) -> None:
        now = utc_now()
        notifier.submit(
            NotificationRequest(
                dedupe_key=f"watchdog:{key}:{now.isoformat()}",
                title=title,
                body=body,
                notification_class=NotificationClass.IMPORTANT,
                due_at=now,
            )
        )
        bus.emit("system.health_changed", data={"issue": key, "title": title, "message": body})

    return alert


def _may_fire(state: SystemState) -> Callable[[Trigger], bool]:
    """The switch's say on a firing; one it holds back is noted for the report on turning on."""

    def may_fire(trigger: Trigger) -> bool:
        allowed = state.may_fire(alarm=trigger.kind is Kind.ALARM)
        if not allowed:
            state.note_skipped(trigger.key, trigger.title or trigger.key)
        return allowed

    return may_fire


def _tell_owner(notifier: ChannelNotifier) -> Callable[[str, str], None]:
    """The report on turning on, once: the dedupe key is the moment the switch went off."""

    def tell(key: str, text: str) -> None:
        notifier.submit(
            NotificationRequest(
                dedupe_key=key,
                title="Back on",
                body=text,
                notification_class=NotificationClass.IMPORTANT,
                due_at=utc_now(),
            )
        )

    return tell


def switched_off(state: SystemState) -> Callable[[NotificationRequest], bool]:
    """What the notifier holds: everything while the switch is off or on its way off, except
    an alarm in a pause that lets alarms ring. Replies to the owner never pass the notifier."""

    def held(request: NotificationRequest) -> bool:
        current = state.state
        if not current.paused:
            return False
        return not (request.alarm and not current.pause_alarms)

    return held


@dataclass(frozen=True)
class AlwaysOn:
    """The parts that keep the service up and under the owner's hand."""

    actions: SystemActions
    waking: Waking
    scheduler: Scheduler
    health: HealthService
    watchdog: Watchdog
    lifecycle: Lifecycle
    loop: TickLoop
    heartbeat: FileHeartbeat
    escalation: Escalator
    tools: dict[str, Tool]
    """The tools these parts offer the team (`team.important`)."""


def build_always_on(  # noqa: PLR0913 - the composition root's one assembly, keywords only
    *,
    settings: Settings,
    state: SystemState,
    team: Team,
    triggers: SqliteTriggerRepository,
    notifier: ChannelNotifier,
    bus: EventBus,
    events: EventStore,
    sessions: sessionmaker[Session],
    usage_repo: SqliteUsageRepository,
    ai: AiRegistry,
    channels: list[Channel],
    role: RoleKeeper | None = None,
) -> AlwaysOn:
    environment = settings.environment
    # Only a live run is allowed to make the machine shriek; dev never builds the noisy one.
    alarm = SystemAlarm() if settings.is_live else SilentAlarm()
    waking = Waking(notifier=notifier, alarm=alarm, now=utc_now)
    scheduler = Scheduler(
        triggers,
        notifier,
        settings.zone,
        waking,
        announce=announcer(bus),
        may_fire=_may_fire(state),
    )
    loop = TickLoop(TICK_SECONDS, utc_now)
    heartbeat = FileHeartbeat(paths.state_dir(environment) / "heartbeat")
    health = _health(settings, sessions, loop, team, usage_repo, ai, channels, state, role)

    def active() -> bool:
        return role is None or role.active

    escalation = build_escalator(settings.escalation, sessions, team, notifier, bus)

    def announce(kind: str, data: dict[str, object]) -> None:
        bus.emit(kind, data=data)

    return AlwaysOn(
        actions=SystemActions(
            state=state,
            team=team,
            waking=waking,
            events=events,
            announce=announce,
            now=utc_now,
            on_resume=lambda: scheduler.tick(utc_now()) if active() else None,
            release_held=lambda: notifier.release_switched_off() if active() else None,
            tell_owner=_tell_owner(notifier),
            zone=settings.zone,
        ),
        waking=waking,
        scheduler=scheduler,
        health=health,
        watchdog=Watchdog(
            now=utc_now,
            loop=loop,
            team=team,
            disk_free=health.disk_free,
            alert=_alert(notifier, bus),
        ),
        lifecycle=Lifecycle(
            marker=RunMarker(paths.state_dir(environment) / "running", utc_now),
            notifier=notifier,
            announce=announce,
            name=settings.agent_name,
            version=health.version,
            zone=settings.zone,
            now=utc_now,
            last_beat=heartbeat.last_beat,
            resumed=lambda: team.recovered,
            closed=lambda: (team.closed_waiting, team.closed_stale),
            started_data={"environment": environment, "live": settings.is_live},
            boot_time=_boot_time,
        ),
        loop=loop,
        heartbeat=heartbeat,
        escalation=escalation,
        tools={IMPORTANT: important_tool(team, escalation)},
    )
