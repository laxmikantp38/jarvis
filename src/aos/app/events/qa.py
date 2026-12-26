"""`qa.result`: the QA member's verdict on a job handed to her, for the activity log.

Read from how her job ended and the words of her report. A failed job is a fail; a finished
one is whatever her report says first, pass or fail; a report that says neither is `unclear`,
never a pass it did not claim.
"""

from __future__ import annotations

import re

from aos.common.logging_setup import redact
from aos.domain.team.job import Job, JobStatus

QA_MEMBER = "qa"
SUMMARY_LIMIT = 240
_VERDICT = re.compile(r"\b(pass(?:ed|es)?|fail(?:ed|s|ing|ure)?)\b", re.IGNORECASE)


def verdict_of(job: Job) -> str:
    if job.status is JobStatus.FAILED:
        return "fail"
    found = _VERDICT.search(job.result)
    if found is None:
        return "unclear"
    return "pass" if found.group(1).lower().startswith("pass") else "fail"


def qa_result(job: Job) -> dict[str, object] | None:
    """The event's data when `job` is a QA job that has just completed or failed, else None."""
    if job.member != QA_MEMBER or not (job.status.succeeded or job.status is JobStatus.FAILED):
        return None
    summary = " ".join(redact(job.result).split())[:SUMMARY_LIMIT]
    data: dict[str, object] = {
        "verdict": verdict_of(job),
        "title": job.title,
        "summary": summary,
    }
    if job.parent:
        data["parent"] = job.parent
    return data
