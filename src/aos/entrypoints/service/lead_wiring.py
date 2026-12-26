"""Composition for the lead's day: the catch-up check and the Growth page's "today's reels" line.

Nothing here runs on its own: the host's existing tick calls `catchup.run_if_due`, and the API calls
`status`. See `aos.app.marketing.daily_run`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from aos.adapters.system.settings import Settings
from aos.app.execution.executor import Executor
from aos.app.growth import plan as plans
from aos.app.marketing.autopilot import Autopilot
from aos.app.marketing.daily_run import CatchUp, is_lead_job, lead_brief, reels_today
from aos.app.marketing.studio import Studio
from aos.app.team.team import Team
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.entrypoints.service.growth_wiring import message_owner
from aos.ports.notification import Notifier

LOOK_BACK = 300


@dataclass(frozen=True)
class LeadRun:
    catchup: CatchUp
    status: Callable[[], dict[str, Any]]


def attach_lead(  # noqa: PLR0913 - the composition root's collaborators
    settings: Settings,
    team: Team,
    studio: Studio,
    executor: Executor,
    autopilot: Autopilot,
    workspace: Callable[[], str],
    paused: Callable[[], bool],
    notifier: Notifier | None,
) -> LeadRun:
    marketing = settings.marketing
    zone = settings.zone
    lead = autopilot.lead_member
    target = marketing.reels_per_day

    def count(day: date) -> Any:
        return reels_today(
            studio.assets.recent(LOOK_BACK),
            executor.approvals.recent(LOOK_BACK),
            day,
            zone,
            target,
        )

    def plan(day: date, now: datetime) -> plans.PlanState:
        return plans.plan_state(
            executor.approvals.recent(LOOK_BACK),
            day,
            zone,
            now,
            required=autopilot.plan_required and lead == "growth",
        )

    def busy() -> bool:
        return any(is_lead_job(j.title, j.member, lead) for j in team.wiring.jobs.open())

    accepts = getattr(notifier, "accepts_normal_now", None)
    reminder = message_owner(settings, notifier) if notifier is not None else None

    def status() -> dict[str, Any]:
        now = utc_now()
        day = now.astimezone(zone).date()
        found = count(day)
        state = plan(day, now)
        return {
            "lead": lead,
            "target": found.target,
            "made": found.made,
            "sent": found.sent,
            "published": found.published,
            "plan": state.state,
        }

    return LeadRun(
        CatchUp(
            assign=lambda member, brief, title, space: team.assign(
                member, brief, title=title, origin="telegram", project=space
            ),
            lead=lead,
            workspace=workspace,
            zone=zone,
            marker=paths.state_dir(settings.environment) / "marketing-catchup.json",
            target=target,
            posts=marketing.posts_per_day,
            start=marketing.autopilot_time,
            end=marketing.catchup_end,
            remind_at=marketing.plan_remind_time,
            count=count,
            plan=plan,
            lead_busy=busy,
            morning_started=autopilot.started,
            brief=lambda day, now, previous: _brief(autopilot, day, now, previous),
            plan_max=marketing.plan_max_per_day,
            plan_gap=timedelta(minutes=marketing.plan_gap_minutes),
            paused=paused,
            may_notify=accepts if callable(accepts) else (lambda: True),
            remind=(lambda text: reminder(text, False)) if reminder else (lambda _text: None),
            enabled=lead == "growth" and marketing.autopilot and marketing.catchup_max > 0,
            every=timedelta(minutes=marketing.catchup_every_minutes),
            max_per_day=marketing.catchup_max,
        ),
        status,
    )


def _brief(autopilot: Autopilot, day: date, now: datetime, previous: tuple[str, ...]) -> str:
    brand = autopilot.brands[0] if autopilot.brands else "ghumr"
    return lead_brief(
        day,
        brand,
        autopilot.zone,
        reels=autopilot.reels_per_day,
        posts=autopilot.posts_per_day,
        plan_required=autopilot.plan_required,
        now=now,
        ideas_per_day=autopilot.ideas_per_day,
        previous=previous,
        plan_max=autopilot.plan_max,
        plan_gap=autopilot.plan_gap,
    )
