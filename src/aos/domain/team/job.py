"""A piece of work on the board, and the trail it leaves.

A job is the unit he can see: who has it, what state it is in, what it is
doing this second, and what came of it. The steps are kept short and few
because the board is read at a glance, not audited - the action log is the
audit.

The job is also the durable task: priority, deadline, dependencies and the
attempt number are stored with it, so the queue survives a restart.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

MAX_STEPS_KEPT = 200

_LEGACY = {
    "queued": "assigned",
    "working": "in_progress",
    "waiting": "waiting_approval",
    "done": "completed",
}
"""Values stored before the durable engine; read as their new names, never rewritten."""


class JobStatus(StrEnum):
    CREATED = "created"
    ASSIGNED = "assigned"
    """Waiting its turn at its owner's desk."""
    PLANNING = "planning"
    IN_PROGRESS = "in_progress"
    WAITING_INPUT = "waiting_input"
    WAITING_APPROVAL = "waiting_approval"
    """Parked on his approval."""
    UNDER_REVIEW = "under_review"
    """Finished by its employee, waiting for the QA check before it is reported."""
    AWAITING_SERVICE = "awaiting_service"
    """Running, but waiting on a provider retry or a cooling model."""
    COMPLETED = "completed"
    VERIFIED = "verified"
    """Completed, and passed an independent QA check."""
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"

    @classmethod
    def _missing_(cls, value: object) -> JobStatus | None:
        renamed = _LEGACY.get(str(value))
        return cls(renamed) if renamed else None

    @property
    def is_open(self) -> bool:
        return self not in {
            JobStatus.COMPLETED,
            JobStatus.VERIFIED,
            JobStatus.FAILED,
            JobStatus.CANCELLED,
        }

    @property
    def succeeded(self) -> bool:
        """Done as asked: completed, or completed and verified."""
        return self in {JobStatus.COMPLETED, JobStatus.VERIFIED}

    @property
    def is_in_flight(self) -> bool:
        """Queued or being worked: not finished, parked on someone, or held."""
        return self in {
            JobStatus.CREATED,
            JobStatus.ASSIGNED,
            JobStatus.PLANNING,
            JobStatus.IN_PROGRESS,
            JobStatus.AWAITING_SERVICE,
            JobStatus.UNDER_REVIEW,
        }

    @property
    def stored_names(self) -> tuple[str, ...]:
        """Every spelling this status may carry in the database."""
        return (self.value, *(old for old, new in _LEGACY.items() if new == self.value))


class Verification(StrEnum):
    """What an independent check said about a finished job; empty when none ran."""

    NONE = ""
    VERIFIED = "verified"
    FAILED_QA = "failed_qa"
    UNCHECKED = "unchecked"
    """QA was due but could not give a verdict (switched off, failed, or unclear)."""


class Priority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"

    @property
    def rank(self) -> int:
        return list(Priority).index(self)


@dataclass(frozen=True, slots=True)
class Step:
    at: datetime
    kind: str
    detail: str


@dataclass(frozen=True, slots=True)
class Job:
    id: str
    member: str
    title: str
    brief: str
    created_at: datetime
    status: JobStatus = JobStatus.CREATED
    parent: str = ""
    origin: str = ""
    """Channel to report back on when it finishes; empty for internal work."""
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result: str = ""
    approvals: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    steps: tuple[Step, ...] = ()
    tokens: int = 0
    project: str = ""
    """`ghumr`, `bazaar` or empty."""
    priority: Priority = Priority.NORMAL
    deadline: datetime | None = None
    depends_on: tuple[str, ...] = ()
    expected_output: str = ""
    attempt: int = 1
    retry_of: str = ""
    read_only: bool = False
    """Only observing tools: an "overall" request across every workspace changes nothing."""
    overdue_noted_at: datetime | None = None
    """Set once the overdue line is written, so a long step log cannot lose it."""
    qa_for: str = ""
    """For a QA check the team started itself: the id of the job it checks."""
    verification: Verification = Verification.NONE
    verification_note: str = ""

    @property
    def doing(self) -> str:
        return self.steps[-1].detail if self.steps else self.status.value

    def is_overdue(self, now: datetime) -> bool:
        return self.status.is_open and self.deadline is not None and now > self.deadline

    def overdue_noted(self) -> bool:
        return self.overdue_noted_at is not None

    def flagged_overdue(self, step: Step) -> Job:
        return replace(self.noted(step), overdue_noted_at=step.at)

    def noted(self, step: Step) -> Job:
        return replace(self, steps=(*self.steps, step)[-MAX_STEPS_KEPT:])

    def queued(self) -> Job:
        return replace(self, status=JobStatus.ASSIGNED)

    def started(self, now: datetime) -> Job:
        return replace(self, status=JobStatus.IN_PROGRESS, started_at=self.started_at or now)

    def parked(self, approvals: tuple[str, ...], said: str) -> Job:
        return replace(self, status=JobStatus.WAITING_APPROVAL, approvals=approvals, result=said)

    def paused(self) -> Job:
        return replace(self, status=JobStatus.PAUSED, approvals=())

    def cancelled(self, now: datetime, why: str = "Cancelled.") -> Job:
        return replace(self, status=JobStatus.CANCELLED, finished_at=now, result=why, approvals=())

    def finished(self, now: datetime, result: str, *, ok: bool) -> Job:
        return replace(
            self,
            status=JobStatus.COMPLETED if ok else JobStatus.FAILED,
            finished_at=now,
            result=result,
            approvals=(),
        )

    def under_review(self, said: str) -> Job:
        """Its employee is done; the result waits for QA before anyone is told."""
        return replace(self, status=JobStatus.UNDER_REVIEW, result=said, approvals=())

    def checked(self, now: datetime, result: str, verdict: Verification, note: str) -> Job:
        """The end of a job that went to QA: verified, failed QA, or completed unchecked."""
        status = {
            Verification.VERIFIED: JobStatus.VERIFIED,
            Verification.FAILED_QA: JobStatus.FAILED,
        }.get(verdict, JobStatus.COMPLETED)
        return replace(
            self,
            status=status,
            finished_at=now,
            result=result,
            approvals=(),
            verification=verdict,
            verification_note=note[:500],
        )

    def retried(
        self, new_id: str, now: datetime, *, keep_place: bool = False, member: str = ""
    ) -> Job:
        """A fresh attempt at the same work; this job stays as it was.

        `keep_place` leaves the new job where the old one stood in the queue; `member` hands
        the new attempt to someone else.
        """
        return Job(
            id=new_id,
            member=member or self.member,
            title=self.title,
            brief=self.brief,
            created_at=self.created_at if keep_place else now,
            parent=self.parent,
            origin=self.origin,
            project=self.project,
            priority=self.priority,
            deadline=self.deadline,
            depends_on=self.depends_on,
            expected_output=self.expected_output,
            read_only=self.read_only,
            attempt=self.attempt + 1,
            retry_of=self.id,
            qa_for=self.qa_for,
        )

    def with_usage(self, tokens: int, files: tuple[str, ...]) -> Job:
        return replace(
            self,
            tokens=self.tokens + tokens,
            files=tuple(dict.fromkeys((*self.files, *files))),
        )


@dataclass(frozen=True, slots=True)
class Board:
    """The jobs worth showing: everything open, and the recent finished ones."""

    jobs: tuple[Job, ...] = field(default_factory=tuple)

    def open(self) -> tuple[Job, ...]:
        return tuple(j for j in self.jobs if j.status.is_open)

    def for_member(self, key: str) -> tuple[Job, ...]:
        return tuple(j for j in self.jobs if j.member == key)
