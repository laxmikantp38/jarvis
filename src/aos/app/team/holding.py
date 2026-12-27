"""How a job gives way to the owner's discussion (`workhold`): a mixin of `Team`.

A queued job waits in the queue; a running one waits between two steps and goes on in place. A
job he asked for in this very discussion is part of it, and so is whatever it hands out.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import TYPE_CHECKING, Any

from aos.app.agent.loop import Agent
from aos.app.team.shared import TeamError
from aos.common import service_wait
from aos.common.workhold import HOLD
from aos.domain.team.job import Job, JobStatus

_CHAIN_LIMIT = 20


class Holding:
    _chat_jobs: set[str]
    _stops: dict[str, str]

    if TYPE_CHECKING:
        wiring: Any

        def job(self, job_id: str) -> Job | None: ...

        def member(self, key: str) -> Any: ...

        def _service_waiter(self, job_id: str) -> Any: ...

    def _asked_at(self, job: Job) -> datetime | None:
        """When he asked for it in a chat, also for work handed on from there; else None."""
        steps = 0
        while job.parent and steps < _CHAIN_LIMIT:
            above = self.job(job.parent)
            if above is None:
                break
            job, steps = above, steps + 1
        return job.created_at if job.id in self._chat_jobs else None

    def _gives_way(self, job: Job) -> bool:
        """True while this queued job waits for the discussion to end."""
        return HOLD.shut and not HOLD.lets(self._asked_at(job))

    def waiting_for_talk(self) -> int:
        """How many queued jobs wait only for that."""
        queued = self.wiring.jobs.by_status([JobStatus.ASSIGNED])
        return sum(1 for job in queued if self._gives_way(job))

    def _between_steps(self, job_id: str) -> Callable[[], bool]:
        """What the agent asks before each step: waits here in a discussion; True to stop."""

        def stopped() -> bool:
            return job_id in self._stops

        def ask() -> bool:
            HOLD.rest(stopped)
            return stopped()

        return ask

    @contextlib.contextmanager
    def _at_work(self, job: Job | None, agent: Agent) -> Iterator[None]:
        if job is None:
            msg = "the job is no longer on the board"
            raise TeamError(msg)
        agent.stop = self._between_steps(job.id)
        who = self.member(job.member)
        name = who.name.split()[0] if who is not None else job.member
        with (
            HOLD.working(name, self._asked_at(job)),
            service_wait.listening(self._service_waiter(job.id)),
        ):
            HOLD.rest(lambda: job.id in self._stops)
            yield
