"""The independent answer check on a finished job; a mixin of `Team`, split out to keep it short."""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from aos.app.agent.loop import Agent, Outcome, Stopped
from aos.app.review.answer_check import briefing_of, check, revision_prompt, substantial
from aos.app.team.shared import Wiring
from aos.domain.team.job import Job

log = logging.getLogger(__name__)


class Vets:
    wiring: Wiring

    if TYPE_CHECKING:
        _lock: threading.RLock

        def job(self, job_id: str) -> Job | None: ...

        def _note(self, job: Job, kind: str, detail: str) -> None: ...

    def _vet(self, job: Job, agent: Agent, outcome: Outcome) -> Outcome:
        """The outcome the owner gets: the same one, or its one revision after a failed check.

        Only a top-level job with a finished, substantial answer is checked, once. The check
        never blocks the reply: any trouble leaves the outcome as it was.
        """
        verifier = self.wiring.verifier
        if verifier is None or job.parent or outcome.needs_you:
            return outcome
        seen: set[str] = self.__dict__.setdefault("_vetted", set())
        if job.id in seen or not substantial(outcome, verifier.rules):
            return outcome
        seen.add(job.id)
        verdict = check(
            job.brief,
            outcome.reply,
            outcome.actions,
            outcome.answered_by,
            verifier.talk,
            briefing=briefing_of(agent),
        )
        if not verdict.revise:
            self._noted(job, verdict.history())
            return outcome
        try:
            revised = agent.revise(revision_prompt(verdict))
        except Stopped:
            raise
        except Exception:  # a failed revision leaves the first reply standing
            log.warning("revision of job %s failed", job.id, exc_info=True)
            revised = None
        if revised is None:
            self._noted(job, "checked: skipped (could not revise)")
            return outcome
        self._noted(job, verdict.history())
        return revised

    def _noted(self, job: Job, detail: str) -> None:
        with self._lock:  # read and write together, so no other change is lost
            current = self.job(job.id) or job
            self._note(current, "checked", detail)
