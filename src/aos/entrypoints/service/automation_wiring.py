"""Wiring for the owner's automations: the service over the team, its tool, its quiet notify,
and the facts the two built-in reports read at fire time."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.automation_repository import SqliteAutomationRepository
from aos.adapters.persistence.sqlite.trigger_repository import SqliteTriggerRepository
from aos.adapters.persistence.sqlite.usage_repository import SqliteUsageRepository
from aos.adapters.system.settings import Settings
from aos.app.review.weekly import WeeklyReview
from aos.app.scheduling.automation_notify import QuietAutomations
from aos.app.scheduling.automation_tool import CreateAutomation
from aos.app.scheduling.automations import AutomationService
from aos.app.scheduling.routine import DAILY_SUMMARY, WEEKLY_REPORT
from aos.app.team.team import Team
from aos.domain.scheduling.automation import Automation
from aos.domain.team.job import JobStatus
from aos.ports.execution import Tool

Automations = AutomationService
SHOWN = 8
"""The most jobs of one kind a daily summary lists by name."""
RECENT_JOBS = 500
"""How far back the daily summary looks for finished jobs; today's are always among them."""


def quiet(notify: Any, sessions: sessionmaker[Session], teams: list[Team]) -> QuietAutomations:
    """The team's notify with each automation's say on its results; the team is built later."""
    repo = SqliteAutomationRepository(sessions)

    def job(job_id: str) -> Any:
        return teams[0].job(job_id) if teams else None

    return QuietAutomations(notify, repo.get, job)


def automations_for(
    settings: Settings,
    sessions: sessionmaker[Session],
    team: Team,
    review: WeeklyReview,
    tools: dict[str, Tool],
) -> AutomationService:
    """The service, fired by the scheduler's tick; `automation.create` joins the shared tools."""
    wiring = team.wiring
    events = wiring.events

    def tell(text: str) -> None:
        wiring.notify("automation", text, ())

    service = AutomationService(
        repo=SqliteAutomationRepository(sessions),
        team=team,
        members=team.members,
        zone=settings.zone,
        now=wiring.now,
        workspaces=lambda: list(wiring.project_keys() if wiring.project_keys else ()),
        off=wiring.paused,
        emit=events.emit if events is not None else None,
        tell=tell,
        facts=_report_facts(settings, sessions, team, review),
    )
    tool = CreateAutomation(service)
    tools[tool.name] = tool
    return service


def _report_facts(
    settings: Settings, sessions: sessionmaker[Session], team: Team, review: WeeklyReview
) -> Callable[[Automation], str]:
    """Real numbers under the brief of the built-in reports; other automations get none."""
    zone = settings.zone
    usage = SqliteUsageRepository(sessions)
    triggers = SqliteTriggerRepository(sessions)

    def daily(now: datetime) -> str:
        local = now.astimezone(zone)
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        finished = [j for j in team.wiring.jobs.finished_since(start, RECENT_JOBS) if not j.parent]
        done = [j.title for j in finished if j.status is JobStatus.COMPLETED]
        failed = [j.title for j in finished if j.status is JobStatus.FAILED]
        waiting = len(team.wiring.executor.approvals.pending())
        spend = usage.totals(start)
        tomorrow = (local + timedelta(days=1)).date()
        routine = sorted(
            (t.next_due_at.astimezone(zone), t.title)
            for t in triggers.all()
            if t.enabled and t.next_due_at and t.next_due_at.astimezone(zone).date() == tomorrow
        )
        return "\n".join(
            [
                f"Facts for {local:%A %d %B}, gathered at {local:%H:%M}:",
                f"- Jobs done: {len(done)}{_names(done)}",
                f"- Jobs failed: {len(failed)}{_names(failed)}",
                f"- Approvals waiting on him: {waiting}",
                f"- Model spend today: ${spend.cost_usd:.2f} over {spend.calls} calls",
                "- Tomorrow's routine: "
                + (", ".join(f"{at:%H:%M} {title}" for at, title in routine) or "nothing set"),
            ]
        )

    def facts(automation: Automation) -> str:
        if automation.id == DAILY_SUMMARY:
            return daily(team.wiring.now())
        if automation.id == WEEKLY_REPORT:
            return "The weekly review:\n" + review.compose().render()
        return ""

    return facts


def _names(titles: list[str]) -> str:
    if not titles:
        return ""
    more = f" and {len(titles) - SHOWN} more" if len(titles) > SHOWN else ""
    return " (" + "; ".join(titles[:SHOWN]) + more + ")"
