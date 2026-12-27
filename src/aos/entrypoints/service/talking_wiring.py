"""Talking mode's connections: who starts it, whom it holds, and how the owner hears about it."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from aos.adapters.system.settings import Settings
from aos.app.system.loop import TickLoop
from aos.app.system.talking import Talking
from aos.common.timeutil import utc_now
from aos.domain.scheduling.trigger import NotificationClass
from aos.entrypoints.service.system_wiring import TICK_SECONDS
from aos.entrypoints.service.team_round import team_round
from aos.entrypoints.service.voice_process import VoiceProcess
from aos.entrypoints.service.voice_wiring import VoiceLive
from aos.ports.notification import NotificationRequest

if TYPE_CHECKING:
    from collections.abc import Callable

    from aos.entrypoints.service.wiring import Runtime

EVENT = "talking.state"


def talking_of(settings: Settings) -> Talking:
    asked = settings.talking
    return Talking(
        resume_after_s=asked.resume_after_s,
        report_after_s=asked.report_after_s,
        auto=asked.pause_team,
    )


def voice_of(settings: Settings, talking: Talking) -> VoiceLive:
    """In its own process, unless `[talking] own_process` is off."""
    if not settings.talking.own_process:
        return VoiceLive()
    return VoiceProcess(talking)  # type: ignore[return-value]  # offers the same calls


def bind(runtime: Runtime) -> None:
    """Once everything exists: the team to start again, the app and the phone to tell."""
    talking = runtime.talking

    def tell(title: str, body: str) -> None:
        now = utc_now()
        request = NotificationRequest(
            dedupe_key=f"talking:{now.isoformat()}",
            title=title,
            body=body,
            notification_class=NotificationClass.IMPORTANT,
            due_at=now,
        )
        # Never on the thread that keeps the time: Telegram can be slow to answer.
        threading.Thread(
            target=runtime.notifier.send_now, args=(request,), name="talking-tell", daemon=True
        ).start()

    def announce(state: dict[str, Any]) -> None:
        runtime.bus.broadcast(EVENT, state)

    talking.kick, talking.waiting = runtime.team.kick, runtime.team.waiting_for_talk
    talking.tell, talking.announce = tell, announce


def team_loop(runtime: Runtime, active: Callable[[], bool]) -> TickLoop:
    """The team's scheduled work, on a thread apart from alarms, reminders and the heartbeat."""
    loop = TickLoop(TICK_SECONDS, utc_now)
    loop.start(lambda: team_round(runtime, utc_now(), active=active()))
    return loop
