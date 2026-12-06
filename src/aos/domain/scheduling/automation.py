"""An automation: a job the owner set up to run on a schedule, for one employee in one workspace.

When it comes due it does nothing itself. It hands an ordinary team job to the employee, with
the instructions as the brief, so the usual permissions, approvals, routing and budgets apply.
Each fire leaves a run behind (when, which job, how it ended), and last and next run are read
from those runs and from `next_due_at`, which only the automation service writes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from aos.domain.scheduling.recurrence import Recurrence, following

SOURCE = "automation:"
"""The prefix of a job's origin when an automation made it: `automation:<id>`."""


class Notify(StrEnum):
    """When the owner hears about a run's result."""

    FINISH = "finish"
    """Every result, done or failed."""
    FAILURE = "failure"
    NEVER = "never"

    def wants(self, *, ok: bool) -> bool:
        return self is Notify.FINISH or (self is Notify.FAILURE and not ok)


class Outcome(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED_OFF = "skipped_off"
    """Due while everything was switched off; no job."""
    SKIPPED_RUNNING = "skipped_running"
    """Due while its previous job was still open; no second job."""
    SKIPPED_MISSED = "skipped_missed"
    """Due while this machine was not running, and it does not catch up."""
    ERROR = "error"
    """The job could not be created; the error says why."""

    @property
    def label(self) -> str:
        return _LABELS[self]

    @property
    def ok(self) -> bool:
        return self in {Outcome.RUNNING, Outcome.COMPLETED}


_LABELS = {
    Outcome.RUNNING: "running",
    Outcome.COMPLETED: "done",
    Outcome.FAILED: "failed",
    Outcome.CANCELLED: "cancelled",
    Outcome.SKIPPED_OFF: "skipped (off)",
    Outcome.SKIPPED_RUNNING: "skipped (still running)",
    Outcome.SKIPPED_MISSED: "skipped (machine was off)",
    Outcome.ERROR: "error",
}


class Fire(StrEnum):
    """What started a run."""

    SCHEDULE = "schedule"
    MANUAL = "manual"
    CATCH_UP = "catch_up"


@dataclass(frozen=True, slots=True)
class Automation:
    id: str
    name: str
    member: str
    """The employee's key; the job is theirs."""
    instructions: str
    """The job brief, word for word."""
    recurrence: Recurrence
    workspace: str = ""
    """The project key the job carries; empty for work with no workspace."""
    enabled: bool = True
    notify: Notify = Notify.FINISH
    catch_up: bool = False
    """Run once on coming back when a fire was skipped because everything was off."""
    catch_up_pending: bool = False
    """A fire was skipped while off and `catch_up` is set: it runs once on the next tick when on."""
    next_due_at: datetime | None = None
    created_at: datetime | None = None

    @property
    def source(self) -> str:
        return f"{SOURCE}{self.id}"

    def scheduled_from(self, now: datetime, zone: ZoneInfo) -> Automation:
        """Give an unscheduled automation its first due instant; one made at 14:00 skips 10:00."""
        if self.next_due_at is not None:
            return self
        return replace(self, next_due_at=following(now, self.recurrence, zone))

    def is_due(self, now: datetime) -> bool:
        return self.enabled and self.next_due_at is not None and self.next_due_at <= now

    def advanced(self, now: datetime, zone: ZoneInfo) -> Automation:
        """Past this instant, so one occurrence never fires twice; a spent once-only gets None."""
        return replace(self, next_due_at=following(now, self.recurrence, zone))


@dataclass(frozen=True, slots=True)
class Run:
    automation_id: str
    fired_at: datetime
    outcome: Outcome
    trigger: Fire = Fire.SCHEDULE
    due_at: datetime | None = None
    """The scheduled instant it stood for; None for a run started by hand."""
    job_id: str = ""
    error: str = ""
    finished_at: datetime | None = None
    id: int = 0

    def ended(self, outcome: Outcome, at: datetime, error: str = "") -> Run:
        return replace(self, outcome=outcome, finished_at=at, error=error or self.error)


def automation_of(origin: str) -> str:
    """The automation id in a job's origin, or empty when no automation made the job."""
    return origin[len(SOURCE) :] if origin.startswith(SOURCE) else ""
