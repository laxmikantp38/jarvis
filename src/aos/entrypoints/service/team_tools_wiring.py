"""The tools members use on each other, on the project memory and on his routine."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from aos.app.events.bus import EventBus, announcer
from aos.app.execution.executor import Executor
from aos.app.notification.call_owner_tool import CallOwner, Ring, status_line
from aos.app.scheduling.alarms import AlarmService
from aos.app.scheduling.routine_tools import Day, RoutineAdd, routine_tools
from aos.app.scheduling.scheduler import Scheduler
from aos.app.scheduling.waking import Waking
from aos.app.team import memory_tools
from aos.app.team import tools as team_tools
from aos.app.team.team import Team, current_job
from aos.app.work.project_memory import ProjectMemory
from aos.ports.execution import Tool
from aos.ports.persistence.triggers import TriggerRepository


def team_and_memory_tools(team: Team, memory: ProjectMemory) -> list[Tool]:
    def scope() -> tuple[str, str]:
        job = team.job(current_job()) if current_job() else None
        return (job.project, job.member) if job else ("", "")

    def may_work(member: str, project: str) -> bool:
        who = team.member(member)
        return who is None or who.may_work_in(project)

    return [
        team_tools.Delegate(team),
        team_tools.Wait(team),
        team_tools.Status(team),
        memory_tools.Remember(memory, scope, may_work),
        memory_tools.Recall(memory, scope, may_work),
    ]


def routine_tools_for(  # noqa: PLR0913 - the pieces the alarm service needs, keywords only
    *,
    triggers: TriggerRepository,
    zone: ZoneInfo,
    now: Callable[[], datetime],
    waking: Waking,
    scheduler: Scheduler,
    bus: EventBus,
    executor: Executor,
    ring: Ring | None = None,
    speaker: Callable[[], str] = lambda: "",
    names: Callable[[str], str] = lambda key: key,
) -> dict[str, Tool]:
    """The routine tools over the same alarm service, lock and announcements as the Alarms page.

    With `ring`, also `telegram.call_owner`: a call now, or later as a one-off routine item.
    """
    alarms = AlarmService(
        triggers, zone, now, waking=waking, announce=announcer(bus), lock=scheduler.lock
    )
    day = Day(alarms, zone, now, waiting=lambda: len(executor.approvals.pending()))
    tools: list[Tool] = routine_tools(day)
    if ring is not None:

        def status() -> str:
            return status_line(speaker(), day.waiting() if day.waiting else None)

        tools.append(CallOwner(ring, RoutineAdd(day).invoke, status, speaker, now, zone, names))
    return {tool.name: tool for tool in tools}
