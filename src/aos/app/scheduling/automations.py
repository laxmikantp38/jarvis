"""The owner's automations: make, edit, pause, delete, run now, and fire them when due.

A fire never acts itself. It hands an ordinary team job to the chosen employee in the chosen
workspace, with the instructions as the brief and `automation:<id>` as its origin, so the
usual permissions, approvals, routing, budgets and logging apply. The scheduler's tick calls
`tick`; there is no thread of its own.

At most one job per automation is open at a time: a fire while the last one is still open is
recorded as skipped. While everything is switched off nothing fires; the miss is recorded and,
when the automation asks for it, runs once on coming back. An occurrence missed because this
machine was not running is treated the same way once it is more than `GRACE` late.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from aos.app.scheduling.alarms import AlarmError, _recurrence_of, flag
from aos.app.scheduling.routine import DAILY_SUMMARY, WEEKLY_REPORT
from aos.app.team.shared import home_project
from aos.domain.scheduling.automation import Automation, Fire, Notify, Outcome, Run
from aos.domain.scheduling.recurrence import following
from aos.domain.team.job import Job, JobStatus
from aos.domain.team.members import Member, find
from aos.domain.work.project import resolve_key
from aos.ports.persistence.automations import AutomationRepository

log = logging.getLogger(__name__)

GRACE = timedelta(hours=1)
"""How late a due fire may still run; later than this it was missed while the machine was off."""
MAX_NAME = 120
MAX_INSTRUCTIONS = 4000
SEEDED = frozenset({DAILY_SUMMARY, WEEKLY_REPORT})

_ENDED = {
    JobStatus.COMPLETED: Outcome.COMPLETED,
    JobStatus.VERIFIED: Outcome.COMPLETED,
    JobStatus.FAILED: Outcome.FAILED,
    JobStatus.CANCELLED: Outcome.CANCELLED,
}


class AutomationError(ValueError):
    """A sentence the owner can act on."""


class Jobs(Protocol):
    """The part of the team an automation uses: hand out a job, and read one back."""

    def assign(
        self,
        member: str,
        brief: str,
        *,
        title: str = "",
        origin: str = "",
        project: str = "",
    ) -> Job: ...

    def job(self, job_id: str) -> Job | None: ...


Emit = Callable[..., object]
"""`EventBus.emit`: (type, *, member, job_id, project, data)."""


@dataclass
class AutomationService:
    repo: AutomationRepository
    team: Jobs
    members: tuple[Member, ...]
    zone: ZoneInfo
    now: Callable[[], datetime]
    workspaces: Callable[[], Iterable[str]] = lambda: ()
    """The project keys a job may carry."""
    off: Callable[[], bool] = lambda: False
    """True while everything is switched off."""
    emit: Emit | None = None
    tell: Callable[[str], None] | None = None
    """A short notice to the owner, for a fire that could not even create its job."""
    facts: Callable[[Automation], str] | None = None
    """Data added under the brief at fire time (the built-in reports read real numbers)."""
    lock: threading.RLock = field(default_factory=threading.RLock)

    # --- reading -----------------------------------------------------------

    def all(self) -> list[Automation]:
        return self.repo.all()

    def get(self, automation_id: str) -> Automation:
        found = self.repo.get(automation_id)
        if found is None:
            msg = "There is no such automation."
            raise LookupError(msg)
        return found

    def history(self, automation_id: str, limit: int = 50) -> list[Run]:
        self.get(automation_id)
        with self.lock:
            self._reconcile(self.now())
        return self.repo.runs(automation_id, limit)

    def latest(self) -> dict[str, Run]:
        with self.lock:
            self._reconcile(self.now())
        return self.repo.latest_runs()

    # --- changing ----------------------------------------------------------

    def create(self, body: Mapping[str, Any]) -> Automation:
        with self.lock:
            automation = self._parsed(f"auto-{uuid.uuid4().hex[:8]}", body, None)
            automation = self._scheduled(automation, strict=True)
            self.repo.save(automation)
            return automation

    def update(self, automation_id: str, body: Mapping[str, Any]) -> Automation:
        """Edit; the schedule is recomputed only when it changed or it was switched back on."""
        with self.lock:
            current = self.get(automation_id)
            edited = self._parsed(current.id, body, current)
            changed = edited.recurrence != current.recurrence
            if changed or (edited.enabled and not current.enabled):
                edited = self._scheduled(replace(edited, next_due_at=None), strict=changed)
            self.repo.save(edited)
            return edited

    def set_enabled(self, automation_id: str, enabled: bool) -> Automation:
        with self.lock:
            current = self.get(automation_id)
            if current.enabled == enabled:
                return current
            changed = replace(current, enabled=enabled, catch_up_pending=False)
            if enabled:
                changed = self._scheduled(replace(changed, next_due_at=None), strict=False)
            self.repo.save(changed)
            return changed

    def delete(self, automation_id: str) -> None:
        if automation_id in SEEDED:
            msg = "This is a built-in report; it would come back on restart. Pause it instead."
            raise AutomationError(msg)
        with self.lock:
            self.get(automation_id)
            self.repo.delete(automation_id)

    def run_now(self, automation_id: str) -> Run:
        """Fire at once, whatever the schedule says; the schedule itself is untouched."""
        with self.lock:
            automation = self.get(automation_id)
            if self.off():
                msg = "Everything is switched off. Turn it on to run this."
                raise AutomationError(msg)
            self._reconcile(self.now())
            return self._fire(automation, Fire.MANUAL, None)

    def seed(self, automations: list[Automation]) -> list[str]:
        """Add the built-in ones that are missing; one the owner changed is never overwritten."""
        with self.lock:
            now = self.now()
            return self.repo.add_missing([a.scheduled_from(now, self.zone) for a in automations])

    # --- the tick ----------------------------------------------------------

    def tick(self, now: datetime) -> int:
        """Settle finished runs, then fire whatever is due. Returns how many jobs were made."""
        with self.lock:
            self._reconcile(now)
            fired = 0
            for automation in self.repo.all():
                if automation.enabled and self._tick_one(automation, now):
                    fired += 1
            return fired

    def _tick_one(self, automation: Automation, now: datetime) -> bool:
        if automation.next_due_at is None:  # never scheduled, or a spent once-only
            scheduled = automation.scheduled_from(now, self.zone)
            if scheduled.next_due_at is not None:
                self.repo.save(scheduled)
                automation = scheduled
        due = automation.is_due(now)
        if self.off():
            if due:
                self._skipped_off(automation, now)
            return False
        if not due:
            if not automation.catch_up_pending:
                return False
            self.repo.save(replace(automation, catch_up_pending=False))
            return self._fire(automation, Fire.CATCH_UP, None).outcome is Outcome.RUNNING
        due_at = automation.next_due_at
        assert due_at is not None  # noqa: S101 - guarded by is_due
        self.repo.save(replace(automation.advanced(now, self.zone), catch_up_pending=False))
        late = now - due_at > GRACE
        if late and not automation.catch_up:
            self._record(automation, Outcome.SKIPPED_MISSED, due_at)
            return False
        trigger = Fire.CATCH_UP if late else Fire.SCHEDULE
        return self._fire(automation, trigger, due_at).outcome is Outcome.RUNNING

    def _skipped_off(self, automation: Automation, now: datetime) -> None:
        due_at = automation.next_due_at
        pending = automation.catch_up or automation.catch_up_pending
        self.repo.save(replace(automation.advanced(now, self.zone), catch_up_pending=pending))
        self._record(automation, Outcome.SKIPPED_OFF, due_at)

    def _fire(self, automation: Automation, trigger: Fire, due_at: datetime | None) -> Run:
        open_job = self._open_job(automation.id)
        if open_job:
            return self._record(
                automation, Outcome.SKIPPED_RUNNING, due_at, trigger, f"job {open_job} is open"
            )
        try:
            job = self.team.assign(
                automation.member,
                self._brief(automation),
                title=automation.name,
                origin=automation.source,
                project=automation.workspace,
            )
        except Exception as refused:  # the team refuses with a sentence; anything else is logged
            log.warning("automation %s could not start its job", automation.id, exc_info=True)
            run = self._record(automation, Outcome.ERROR, due_at, trigger, str(refused))
            if self.tell is not None and automation.notify is not Notify.NEVER:
                self.tell(f"Automation '{automation.name}' could not start: {refused}")
            return run
        run = self.repo.add_run(
            Run(
                automation_id=automation.id,
                fired_at=self.now(),
                outcome=Outcome.RUNNING,
                trigger=trigger,
                due_at=due_at,
                job_id=job.id,
            )
        )
        self._announce(automation, run)
        return run

    def _record(
        self,
        automation: Automation,
        outcome: Outcome,
        due_at: datetime | None,
        trigger: Fire = Fire.SCHEDULE,
        error: str = "",
    ) -> Run:
        now = self.now()
        return self.repo.add_run(
            Run(
                automation_id=automation.id,
                fired_at=now,
                outcome=outcome,
                trigger=trigger,
                due_at=due_at,
                error=error,
                finished_at=now,
            )
        )

    def _open_job(self, automation_id: str) -> str:
        for run in self.repo.open_runs():
            if run.automation_id != automation_id:
                continue
            job = self.team.job(run.job_id) if run.job_id else None
            if job is not None and job.status.is_open:
                return job.id
        return ""

    def _reconcile(self, now: datetime) -> None:
        """Give every run whose job has ended the job's outcome."""
        for run in self.repo.open_runs():
            job = self.team.job(run.job_id) if run.job_id else None
            if job is None:
                self.repo.save_run(run.ended(Outcome.ERROR, now, "the job is gone"))
            elif not job.status.is_open:
                ended = _ENDED.get(job.status, Outcome.FAILED)
                error = job.result[:300] if ended is not Outcome.COMPLETED else ""
                self.repo.save_run(run.ended(ended, job.finished_at or now, error))

    def _brief(self, automation: Automation) -> str:
        extra = ""
        if self.facts is not None:
            try:
                extra = self.facts(automation)
            except Exception:  # the job still runs on the instructions alone
                log.warning("could not gather facts for %s", automation.id, exc_info=True)
        return automation.instructions + (f"\n\n{extra}" if extra else "")

    def _announce(self, automation: Automation, run: Run) -> None:
        if self.emit is None:
            return
        try:
            self.emit(
                "automation.fired",
                member=automation.member,
                job_id=run.job_id,
                project=automation.workspace,
                data={
                    "automation": automation.id,
                    "title": automation.name,
                    "trigger": run.trigger.value,
                    "due_at": run.due_at.isoformat() if run.due_at else "",
                },
            )
        except Exception:  # an event is a courtesy; the job is already made
            log.warning("could not announce automation %s", automation.id, exc_info=True)

    # --- the form ------------------------------------------------------------

    def _parsed(
        self, automation_id: str, body: Mapping[str, Any], current: Automation | None
    ) -> Automation:
        name = str(body.get("name") or "").strip()
        instructions = str(body.get("instructions") or "").strip()
        if not name or len(name) > MAX_NAME:
            msg = f"Give the automation a name, under {MAX_NAME} characters."
            raise AutomationError(msg)
        if not instructions or len(instructions) > MAX_INSTRUCTIONS:
            msg = f"Write the instructions, under {MAX_INSTRUCTIONS} characters."
            raise AutomationError(msg)
        who = self._member(str(body.get("member") or ""))
        try:
            recurrence = _recurrence_of(body)
            enabled = flag(body.get("enabled"), "enabled", default=True)
            catch_up = flag(body.get("catch_up"), "catch_up", default=False)
        except AlarmError as wrong:
            raise AutomationError(str(wrong)) from wrong
        made = Automation(
            id=automation_id,
            name=name,
            member=who.key,
            workspace=self._workspace(who, str(body.get("workspace") or "")),
            instructions=instructions,
            recurrence=recurrence,
            enabled=enabled,
            notify=_notify_of(body.get("notify")),
            catch_up=catch_up,
            created_at=current.created_at if current else self.now(),
        )
        if current is None:
            return made
        pending = current.catch_up_pending and made.catch_up and made.enabled
        return replace(made, next_due_at=current.next_due_at, catch_up_pending=pending)

    def _member(self, wanted: str) -> Member:
        text = wanted.strip().lower()
        found = find(self.members, text) or next(
            (m for m in self.members if text and text in m.name.lower()), None
        )
        if found is None:
            names = ", ".join(f"{m.name} ({m.key})" for m in self.members)
            msg = f"Choose who does it: {names}."
            raise AutomationError(msg)
        return found

    def _workspace(self, who: Member, wanted: str) -> str:
        """The workspace as asked, checked: it exists, and this employee may work in it."""
        key = home_project(who, resolve_key(wanted.strip()))
        known = list(self.workspaces())
        if key and known and key not in known:
            msg = f"There is no workspace '{wanted}'. The workspaces are: {', '.join(known)}."
            raise AutomationError(msg)
        if not who.may_work_in(key):
            where = key or "work with no workspace"
            msg = (
                f"{who.name} ({who.title}) does not work on {where}; "
                f"their workspaces are {', '.join(who.workspaces)}."
            )
            raise AutomationError(msg)
        return key

    def _scheduled(self, automation: Automation, *, strict: bool) -> Automation:
        """Its next due instant; `strict` refuses a once-only whose moment has passed."""
        upcoming = following(self.now(), automation.recurrence, self.zone)
        if upcoming is None and strict and automation.enabled:
            msg = "That time has already passed. Choose a time ahead of now."
            raise AutomationError(msg)
        return replace(automation, next_due_at=upcoming)


def _notify_of(value: object) -> Notify:
    text = str(value or Notify.FINISH.value).strip().lower()
    try:
        return Notify(text)
    except ValueError as bad:
        msg = "Choose when you hear about it: finish, failure or never."
        raise AutomationError(msg) from bad
