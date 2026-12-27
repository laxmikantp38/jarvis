"""Wiring for "one main computer": the keeper, what it gates, and applying a change of role."""

from __future__ import annotations

import logging
import socket
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from aos.adapters.channel.standby_gate import StandbyGate
from aos.adapters.channel.telegram_probe import TelegramProbe
from aos.adapters.social import transport
from aos.adapters.system.settings import Settings
from aos.app.events.bus import EventBus
from aos.app.execution.executor import Executor
from aos.app.marketing.post_snapshot import TOOL as PUBLISH
from aos.app.marketing.studio import Studio
from aos.app.system.role import Role, RoleKeeper, RoleStore
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.scheduling.trigger import NotificationClass
from aos.entrypoints.service.keychain import secret
from aos.ports.channel import ACCOUNT_CHANNEL, Channel
from aos.ports.notification import NotificationRequest

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

TOKEN = "telegram_token"  # noqa: S105 - the lookup name, not a secret
ROLE_FILE = "role.json"
GATED = frozenset({"telegram", ACCOUNT_CHANNEL})


def build_role(settings: Settings, bus: EventBus, *, service: bool) -> RoleKeeper:
    """Without Telegram (dev, or not set up) there is nothing to share: the role just stands.
    `service`: this is the service starting, so the role is unknown until the probe answers."""
    token = ""
    if settings.is_live and settings.telegram.usable:
        token = secret(TOKEN) or ""

    def announce(data: dict[str, object]) -> None:
        bus.emit("system.role_changed", data=data)

    keeper = RoleKeeper(
        setting=settings.system.role,
        probe=TelegramProbe(token) if token else None,
        store=RoleStore(paths.state_dir(settings.environment) / ROLE_FILE),
        now=utc_now,
        computer=socket.gethostname() or "this computer",
        announce=announce,
    )
    if service:
        keeper.begin()
    return keeper


def gated(channels: list[Channel], role: RoleKeeper) -> list[Channel]:
    return [
        StandbyGate(c, lambda: role.active) if c.name in GATED else c
        for c in channels
    ]


def hold_publishing(role: RoleKeeper, executor: Executor, studio: Studio) -> None:
    """Refused where it happens, not only by not ticking: the publish tool, the publishing
    service, and every public write at the HTTP call."""
    executor.holds[PUBLISH] = role.refusal
    studio.hold = role.refusal
    transport.hold_public_writes(role.refusal)


class RoleFollower:
    """Applies the role to the running service, on the service's own thread."""

    def __init__(
        self, runtime: Runtime, report_missed: Callable[[Any], None] = lambda _missed: None
    ) -> None:
        self._runtime = runtime
        self._role: RoleKeeper = runtime.role
        self._report_missed = report_missed
        self.active = False
        """True once promotion has been carried out: only then does the tick do the work."""
        self._greeted = False

    def follow(self) -> None:
        active = self._role.active
        if not active:
            self.active = False
        for channel in self._runtime.channels:
            sync = getattr(channel, "sync", None)
            if sync is not None:
                try:
                    sync()
                except Exception:
                    log.warning("could not switch %s", channel.name, exc_info=True)
        if not self._greeted and self._role.role is not Role.CHECKING:
            self._greeted = True
            said = self._runtime.lifecycle.on_start(send=active)
            if said:
                print(f"  {said}" + chr(10), flush=True)
        if active and not self.active:
            self._promote()
            self.active = True
        if self.active and self._role.took_over():
            self._tell_takeover()
        devices = getattr(self._runtime, "devices", None)
        if devices is not None:  # the main computer listens for the others, a standby one connects
            try:
                devices.center.follow()
            except Exception:
                log.warning("could not follow the role for the other computers", exc_info=True)

    def _promote(self) -> None:
        """What a start does for the main computer: the existing catch-up rules, no flood."""
        runtime = self._runtime
        steps: list[tuple[str, Callable[[], object]]] = [
            ("catching up", self._catch_up),
            ("starting the queue", runtime.team.kick),
        ]
        social = getattr(runtime, "social_health", None)
        if social is not None:  # a read-only Meta check, off this thread
            steps.append(("checking the accounts", social.check_in_background))
        for what, step in steps:
            try:
                step()
            except Exception:
                log.warning("%s failed", what, exc_info=True)

    def _catch_up(self) -> None:
        self._report_missed(self._runtime.scheduler.catch_up(utc_now()))

    def _tell_takeover(self) -> None:
        now = utc_now()
        try:
            self._runtime.notifier.send_now(
                NotificationRequest(
                    dedupe_key=f"role:takeover:{now.isoformat()}",
                    title="",
                    body=f"{self._role.computer} is now the main computer.",
                    notification_class=NotificationClass.IMPORTANT,
                    due_at=now,
                )
            )
        except Exception:
            log.warning("could not send the takeover message", exc_info=True)
