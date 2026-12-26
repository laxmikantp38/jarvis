"""Wiring for the escalation of important items: what counts, how each item reads, where it goes.

Important: every approval at L2 or higher (noticed on the tick, so every way one is asked is
covered), and any job flagged important by the owner or an employee once it has finished.
Messages, voice notes and calls go through the notifier, so its switch, quiet hours, modes
and call limits apply.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.persistence.sqlite.escalation_repository import SqliteEscalationRepository
from aos.adapters.system.settings import EscalationSettings
from aos.app.events.bus import EventBus, announcer
from aos.app.notification.escalation import APPROVAL, JOB, Item, Rules
from aos.app.notification.escalator import Escalator
from aos.app.notification.important_tool import MarkImportant
from aos.app.team.team import Team, current_job
from aos.common.timeutil import utc_now
from aos.domain.execution.approval import Outcome, Request
from aos.domain.execution.brief import brief_of
from aos.domain.execution.permission import IDEA_TOOL, PLAN_TOOL, Level
from aos.domain.team.members import GROWTH
from aos.domain.team.job import JobStatus

DISCUSSED = frozenset({PLAN_TOOL, IDEA_TOOL})
"""Approvals Kabir discusses with the owner on a call, as himself."""
_CLOSED = {
    Outcome.GRANTED: "approved",
    Outcome.USED: "approved",
    Outcome.REFUSED: "declined",
    Outcome.EXPIRED: "expired",
}


def rules_of(cfg: EscalationSettings) -> Rules:
    return Rules(
        enabled=cfg.enabled,
        reminders=cfg.reminders,
        calls=cfg.calls,
        reminder_gap=timedelta(minutes=cfg.reminder_gap_min),
        call_gap=timedelta(minutes=cfg.call_gap_min),
    )


def important(request: Request) -> bool:
    return request.level >= Level.APPROVAL


class ItemLookup:
    """How each item reads now, in the words a reminder and a call use."""

    def __init__(self, team: Team) -> None:
        self._team = team

    def __call__(self, kind: str, item_id: str) -> Item:
        if kind == APPROVAL:
            return self._approval(item_id)
        if kind == JOB:
            return self._job(item_id)
        return Item(closed="unknown")

    def waiting(self) -> Sequence[tuple[str, str, datetime]]:
        now = utc_now()
        return [
            (APPROVAL, r.id, r.requested_at)
            for r in self._team.wiring.executor.approvals.pending()
            if important(r) and r.status(now) is Outcome.PENDING
        ]

    def _who(self, member: str) -> str:
        found = self._team.member(member) if member else None
        return found.name.split()[0] if found is not None and found.name else ""

    def _approval(self, item_id: str) -> Item:
        request = self._team.wiring.executor.approvals.get(item_id)
        if request is None:
            return Item(closed="gone")
        job = self._team.job_waiting_on(item_id)
        who = (self._who(job.member) if job is not None else "") or "Your team"
        summary = brief_of(request).summary.split("\n")[0].rstrip("?").strip()
        return Item(
            title=f"{who} needs your approval: {summary}",
            closed=_CLOSED.get(request.status(utc_now()), ""),
            ready_at=request.requested_at,
            member=GROWTH if request.tool in DISCUSSED else "",
        )

    def _job(self, item_id: str) -> Item:
        job = self._team.job(item_id)
        if job is None:
            return Item(closed="gone")
        if job.status is JobStatus.CANCELLED:
            return Item(closed="cancelled")
        who = self._who(job.member) or "The team"
        if job.status is JobStatus.COMPLETED:
            title = f"{who} finished: {job.title}"
        elif job.status is JobStatus.FAILED:
            title = f"{who} could not finish: {job.title}"
        else:
            return Item(title=f"{who} is working on: {job.title}")  # not waiting on him yet
        return Item(title=title, ready_at=job.finished_at or job.created_at)


def build_escalator(
    cfg: EscalationSettings,
    sessions: sessionmaker[Session],
    team: Team,
    notifier: ChannelNotifier,
    bus: EventBus,
) -> Escalator:
    look = ItemLookup(team)
    return Escalator(
        SqliteEscalationRepository(sessions),
        look,
        notifier,
        utc_now,
        rules_of(cfg),
        waiting=look.waiting,
        announce=announcer(bus),
    )


def important_tool(team: Team, escalator: Escalator) -> MarkImportant:
    return MarkImportant(team, escalator.flag, current_job)
