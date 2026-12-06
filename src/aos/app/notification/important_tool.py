"""`team.important`: an employee marks the job's result important, so the owner is chased for it.

The flag goes on the top-level job (the one he asked for), and it escalates once that job has
finished and its report has gone: reminders, then calls, until he replies or answers. Only the
owner can mark something critical (rings in quiet hours); an employee cannot.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from aos.app.notification.escalation import JOB, Escalation
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.domain.team.job import Job
from aos.ports.execution import ToolResult

IMPORTANT = "team.important"
MAX_DEPTH = 20

SPECS = (
    ToolSpec(
        IMPORTANT,
        "mark this job's result important: the owner is reminded, then called, until he sees it",
        "the owner gets reminders and up to three calls once the job is done",
        Level.SAFE,
        optional=("job_id",),
        reads_untrusted_content=False,
        guidance=(
            "Only for a result he must see soon (a failure that blocks him, a deadline, money). "
            "job_id defaults to your current job; the flag goes on the job he asked for."
        ),
    ),
)


class Jobs(Protocol):
    def job(self, job_id: str) -> Job | None: ...


def top_level(find: Callable[[str], Job | None], job_id: str) -> Job | None:
    """The job he asked for, at the top of the chain `job_id` belongs to."""
    job = find(job_id) if job_id else None
    for _ in range(MAX_DEPTH):
        parent = find(job.parent) if job is not None and job.parent else None
        if parent is None:
            return job
        job = parent
    return job


@dataclass(frozen=True)
class MarkImportant:
    team: Jobs
    flag: Callable[[str, str], Escalation]
    current: Callable[[], str]

    @property
    def name(self) -> str:
        return IMPORTANT

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        wanted = inputs.get("job_id", "").strip() or self.current()
        root = top_level(self.team.job, wanted)
        if root is None:
            return ToolResult(ok=False, error="no job to mark: give a job_id", stage="inputs")
        self.flag(JOB, root.id)
        return ToolResult(
            ok=True,
            outputs={"job_id": root.id, "said": "He is reminded, then called, once it is done."},
            landed=(f"job {root.id} marked important",),
        )
