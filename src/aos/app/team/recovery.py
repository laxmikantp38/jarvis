"""Start-up recovery: what happens to the queue when the service starts again.

Split from `QueueControls` to keep each module readable; it only adds the restart steps.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

from aos.app.team.queue import QueueControls
from aos.domain.team.job import Job, JobStatus

log = logging.getLogger(__name__)

PARKED = {JobStatus.WAITING_APPROVAL, JobStatus.WAITING_INPUT}
KEPT = {JobStatus.ASSIGNED, JobStatus.PAUSED, JobStatus.CREATED, JobStatus.UNDER_REVIEW}
"""Not cut short by a restart: waiting in the queue, held, or held for a QA check."""


class Recovery(QueueControls):
    if TYPE_CHECKING:

        def _reviews_after_restart(self, before: list[Job]) -> None: ...

    def _recover(self) -> None:
        """Queued work goes back in the queue; work that was running is failed, then retried.

        A cut-short attempt is never run again as itself: a retry is a new job
        linked by `retry_of`, so the duplicate guard in the executor still holds.
        A lead and the jobs it delegated are all cut short together; only the
        lead is retried, because its new attempt delegates the work again.
        """
        try:
            open_jobs = self.wiring.jobs.open()
        except Exception:  # the table may not exist before the first migration
            log.warning("could not read the job board at startup", exc_info=True)
            return
        open_jobs = self._drop_out_of_scope(open_jobs)
        cut = {j.id for j in open_jobs if j.status not in KEPT and j.status not in PARKED}
        resumed = 0
        self.closed_waiting = self.closed_stale = 0
        for job in open_jobs:
            if job.status in PARKED:
                self._close_parked(job)
            elif job.status is JobStatus.CREATED:
                self._save(job.queued())
                resumed += 1
            elif job.id in cut:
                retried = self._interrupted(job, retry=not job.parent or job.parent not in cut)
                resumed += int(retried)
            elif job.status is JobStatus.ASSIGNED:
                resumed += 1
        self.recovered = resumed
        try:
            self._reviews_after_restart(open_jobs)
        except Exception:
            log.warning("could not settle jobs held for QA at startup", exc_info=True)
        if open_jobs:
            try:
                self._dispatch()
            except Exception:
                log.warning("could not start queued jobs at startup", exc_info=True)

    def _reassigned(self, job: Job) -> str:
        return (
            f"reassigned: roles changed, {self._member(job.member).name} no longer works "
            f"on {job.project or 'work without a workspace'}"
        )

    def _drop_out_of_scope(self, open_jobs: list[Job]) -> list[Job]:
        """Fail cleanly any stored open job its member may no longer take; return the rest."""
        keep: list[Job] = []
        for job in open_jobs:
            who = self.member(job.member)
            if who is None or who.may_work_in(job.project):
                keep.append(job)
                continue
            self._withdraw(job.approvals)
            self._report_safely(self._fail_quietly(job, self._reassigned(job)))
        return keep

    def _close_parked(self, job: Job) -> None:
        """A job waiting on the owner is closed, not re-run: a re-run would ask him again."""
        reason = "closed by a restart while waiting for you"
        self._withdraw(job.approvals)
        self._log(job, "failed", reason, keep=True)
        self._save((self.job(job.id) or job).finished(self.wiring.now(), reason, ok=False))
        self.closed_waiting += 1

    def _too_old(self, job: Job) -> bool:
        age = self.wiring.now() - job.created_at
        return age >= timedelta(hours=self.wiring.retry_within_hours)

    def _interrupted(self, job: Job, *, retry: bool) -> bool:
        """Fail a cut-short job; True when it went back in the queue as a new attempt."""
        reason = "interrupted by a restart"
        if retry and self._too_old(job):
            self._withdraw(job.approvals)
            self._log(job, "failed", reason, keep=True)
            self._save((self.job(job.id) or job).finished(self.wiring.now(), reason, ok=False))
            self.closed_stale += 1
            return False
        self._withdraw(job.approvals)
        self._log(job, "failed", reason, keep=True)
        failed = (self.job(job.id) or job).finished(self.wiring.now(), reason, ok=False)
        self._save(failed)
        if retry and job.attempt <= self.wiring.auto_retry_attempts:
            again = job.retried(uuid4().hex[:8], self.wiring.now(), keep_place=True).queued()
            self._save(again)
            self._log(again, "retried", f"attempt {again.attempt} after a restart", keep=True)
            self._tell(again, f"\"{job.title}\" was cut short by a restart. I am trying it again.")
            return True
        self._report_safely(failed)
        return False
