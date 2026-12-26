"""The enforced QA step for code work; a mixin of `Team`, split out to keep it short.

When the engineer's job changed code (a successful file write or repository write) and he
finishes, the job is not reported yet: it waits under review while QA checks it, read-only,
as a child job. A pass makes it verified; a fail sends the report as "QA failed: ..." and
marks it failed QA; anything else (QA switched off, her check failing, no clear verdict)
completes it unchecked, saying why. A QA job can never start another: it is read-only, and
only the engineer's work is sent.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import TYPE_CHECKING
from uuid import uuid4

from aos.app.events.qa import verdict_of
from aos.app.team.presence import Line, Presences
from aos.app.team.shared import Wiring
from aos.domain.team.job import Job, JobStatus, Verification
from aos.domain.team.members import ENGINEER, QA, Member
from aos.domain.team.workforce import CodeChange, code_change

if TYPE_CHECKING:
    from aos.app.agent.loop import Agent, Outcome

log = logging.getLogger(__name__)

SUMMARY = 300
BRIEF_PART = 1500
SAID_PART = 2000
QA_NOTE = "qa"
_LEAD = re.compile(r"^\W*(pass(?:ed)?|fail(?:ed)?)\b[\s:.,-]*", re.IGNORECASE)


def qa_brief(job: Job, said: str, change: CodeChange, engineer: str) -> str:
    return (
        f"{engineer} finished a code change and it needs your independent check before it "
        f"counts as done.\n\nThe task (job {job.id}): {job.title}\n{job.brief[:BRIEF_PART]}\n\n"
        f"What {engineer} reported:\n{said[:SAID_PART]}\n\n{change.describe()}\n\n"
        "Check it with your tools (repo.status, repo.diff, repo.read, repo.search, files.read, "
        "and repo.run to run the project's own checks and tests): does the change do what was "
        "asked, and is anything broken or missing? You never change code. Start your reply with "
        "PASS or FAIL, then the reasons and the commands you ran, in a few lines."
    )


def summary_of(result: str) -> str:
    text = " ".join(_LEAD.sub("", result.strip(), count=1).split())
    return text[:SUMMARY] or "no reasons given"


class CodeReview:
    wiring: Wiring
    presence: Presences
    _lock: threading.RLock

    if TYPE_CHECKING:

        def job(self, job_id: str) -> Job | None: ...

        def member(self, key: str) -> Member | None: ...

        def _member(self, key: str) -> Member: ...

        def _save(self, job: Job) -> None: ...

        def _enqueue(self, job: Job, agent: Agent | None = None) -> None: ...

        def _log(self, job: Job, kind: str, detail: str, *, keep: bool = False) -> None: ...

        def _remember_reply(self, job: Job, text: str) -> None: ...

        def _report_safely(self, job: Job) -> None: ...

        def enabled(self, key: str) -> bool: ...

    def _to_qa(self, job: Job, said: str, outcome: Outcome) -> bool:
        """Hold a finished code job for QA. True when it is held (or settled here unchecked)."""
        if not self.wiring.enforce_qa_for_code or job.member != ENGINEER:
            return False
        if job.qa_for or job.read_only:
            return False
        change = code_change(outcome.actions)
        if not change:
            return False
        engineer = self._member(job.member).name
        held = job.under_review(said)
        problem = self._qa_unavailable(job)
        if problem:
            self._settle_checked(held, Verification.UNCHECKED, f"not QA-checked: {problem}")
            return True
        check = Job(
            id=uuid4().hex[:8],
            member=QA,
            title=f"QA: {job.title}"[:120],
            brief=qa_brief(job, said, change, engineer),
            created_at=self.wiring.now(),
            parent=job.id,
            project=job.project,
            priority=job.priority,
            qa_for=job.id,  # her own tools never write code, so she may run the checks too
        )
        self._save(held)
        self._log(held, QA_NOTE, f"sent to QA as job {check.id}", keep=True)
        self._save(check)
        self._enqueue(check)
        return True

    def _qa_unavailable(self, job: Job) -> str:
        checker = self.member(QA)
        if checker is None:
            return "there is no QA on the team"
        if not self.enabled(QA):
            return f"{checker.name} is switched off"
        if not checker.may_work_in(job.project):
            return f"{checker.name} does not work on {job.project or 'work without a workspace'}"
        return ""

    def _qa_done(self, check: Job | None) -> None:
        """A QA check ended: settle the job it checked, unless that job moved on meanwhile."""
        if check is None or not check.qa_for or check.status.is_open:
            return
        parent = self.job(check.qa_for)
        if parent is None or parent.status is not JobStatus.UNDER_REVIEW:
            return
        name = self._member(check.member).name if self.member(check.member) else check.member
        if not check.status.succeeded:
            why = "was cancelled" if check.status is JobStatus.CANCELLED else "failed"
            note = f"not QA-checked: the check {why} ({summary_of(check.result)})"
            self._settle_checked(parent, Verification.UNCHECKED, note)
            return
        verdict = verdict_of(check)
        summary = summary_of(check.result)
        if verdict == "pass":
            self._settle_checked(parent, Verification.VERIFIED, f"QA passed ({name}): {summary}")
        elif verdict == "fail":
            self._settle_checked(parent, Verification.FAILED_QA, f"QA failed: {summary}")
        else:
            note = f"not QA-checked: {name} gave no clear pass or fail ({summary})"
            self._settle_checked(parent, Verification.UNCHECKED, note)

    def _settle_checked(self, held: Job, verdict: Verification, note: str) -> None:
        """The job's one ending and its one report, with what QA said."""
        with self._lock:
            current = self.job(held.id) or held
            if current.status.is_open and current.status is not JobStatus.UNDER_REVIEW:
                current = held  # settled straight from the run, before it was ever stored held
            said = current.result
            if verdict is Verification.FAILED_QA:
                result = f"{note}\n\n{said}"
            else:
                result = f"{said}\n\n{note if verdict is Verification.VERIFIED else f'({note})'}"
            done = current.checked(self.wiring.now(), result.strip(), verdict, note)
            self._save(done)
            self._log(done, QA_NOTE, note, keep=True)
            done = self.job(done.id) or done
        self.presence.say(Line(self.wiring.now(), done.member, done.member, done.result, done.id))
        self._remember_reply(done, done.result)
        self._report_safely(done)

    def _reviews_after_restart(self, before: list[Job]) -> None:
        """A job held for QA whose check did not survive a restart is completed unchecked.

        `before` is the board as the restart found it; with nothing held for QA there, the
        board is not read again.
        """
        if not any(j.status is JobStatus.UNDER_REVIEW for j in before):
            return
        open_jobs = self.wiring.jobs.open()
        checking = {j.qa_for for j in open_jobs if j.qa_for and j.status.is_open}
        for job in open_jobs:
            if job.status is JobStatus.UNDER_REVIEW and job.id not in checking:
                note = "not QA-checked: the check was cut short by a restart"
                self._settle_checked(job, Verification.UNCHECKED, note)
