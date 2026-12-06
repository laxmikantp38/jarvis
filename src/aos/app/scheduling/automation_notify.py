"""The team's messages, with each automation's own say on whether its result reaches the owner.

A job an automation made carries `automation:<id>` as its origin. Its final reply goes out per
that automation's `notify`: every result, failures only, or never. Approvals always go out,
whatever made the job: holding one back would leave the job waiting on nobody.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from aos.domain.scheduling.automation import Automation, Notify, automation_of
from aos.domain.team.job import Job, JobStatus


class QuietAutomations:
    """Wraps the team's notify; anything not made by an automation passes through untouched."""

    def __init__(
        self,
        inner: Any,
        automation: Callable[[str], Automation | None],
        job: Callable[[str], Job | None],
    ) -> None:
        self._inner = inner
        self._automation = automation
        self._job = job

    def __call__(self, origin: str, text: str, files: tuple[str, ...]) -> None:
        """A notice or a stopped job's report: it counts as not done."""
        if self._wanted(origin, ok=False):
            self._inner(origin, text, files)

    def approval(self, text: str, ids: tuple[str, ...], files: tuple[str, ...]) -> None:
        ask = getattr(self._inner, "approval", None)
        if ask is not None:
            ask(text, ids, files)
        else:
            self._inner("approval", text, files)

    def reply(self, origin: str, text: str, files: tuple[str, ...], job_id: str) -> None:
        found = self._job(job_id) if job_id else None
        ok = found is None or found.status is JobStatus.COMPLETED
        if not self._wanted(origin, ok=ok):
            return
        rated = getattr(self._inner, "reply", None)
        if rated is not None:
            rated(origin, text, files, job_id)
        else:
            self._inner(origin, text, files)

    def __getattr__(self, name: str) -> Any:
        """Anything else the team's notify offers, unchanged."""
        if name.startswith("_"):  # never for our own fields, so a half-built copy cannot recurse
            raise AttributeError(name)
        return getattr(self._inner, name)

    def _wanted(self, origin: str, *, ok: bool) -> bool:
        automation_id = automation_of(origin)
        if not automation_id:
            return True
        found = self._automation(automation_id)
        notify = found.notify if found is not None else Notify.FINISH
        return notify.wants(ok=ok)
