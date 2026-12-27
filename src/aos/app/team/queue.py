"""The queue behind the team: who runs next, and the owner's controls over it.

A mixin of `Team`, split out to keep each module readable. It holds no state of
its own; it works on the team's database-backed job board and its worker pools.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import TYPE_CHECKING
from uuid import uuid4

from aos.app.agent.loop import Agent
from aos.app.team.jobspec import find_cycle
from aos.app.team.presence import Event, Presences
from aos.app.team.shared import WORKERS_PER_MEMBER, TeamError, Wiring
from aos.domain.execution.approval import Channel
from aos.domain.team.job import Job, JobStatus, Step
from aos.domain.team.members import Member

log = logging.getLogger(__name__)

_STOPPED_SAYS = {"cancelled": "Cancelled at your request.", "paused": "Paused."}
_DEAD_ENDS = {JobStatus.FAILED, JobStatus.CANCELLED}
_CHAIN_LIMIT = 20
STALLED = "stalled"


class QueueControls:
    wiring: Wiring
    presence: Presences
    _pools: dict[str, ThreadPoolExecutor]
    _agents: dict[str, Agent]
    _queued_agents: dict[str, Agent]
    _chats: dict[str, Agent]
    _chat_jobs: set[str]
    _running: dict[str, set[str]]
    _stops: dict[str, str]
    _lock: threading.RLock
    recovered: int = 0
    """Jobs put (back) in the queue by the last start-up recovery."""
    closed_waiting: int = 0
    """Jobs parked on the owner that the last start-up closed instead of retrying."""
    closed_stale: int = 0
    """Cut-short jobs too old to retry that the last start-up closed."""

    if TYPE_CHECKING:

        def job(self, job_id: str) -> Job | None: ...

        def _gives_way(self, job: Job) -> bool: ...

        def _save(self, job: Job) -> None: ...

        def _member(self, key: str) -> Member: ...

        def member(self, key: str) -> Member | None: ...

        def _fresh_agent(self, who: Member, *, read_only: bool = False) -> Agent: ...

        def _work(self, job_id: str, agent: Agent) -> None: ...

        def _report(self, job: Job) -> None: ...

        def _remember_reply(self, job: Job, text: str) -> None: ...

        def _reassigned(self, job: Job) -> str: ...

        def enabled(self, key: str) -> bool: ...

        def _qa_done(self, check: Job | None) -> None: ...

        def _resume(
            self, job_id: str, agent: Agent, approval_id: str, granted: bool, feedback: str = ""
        ) -> None: ...

        def assign(  # noqa: PLR0913 - mirrors Team.assign
            self,
            member: str,
            brief: str,
            *,
            title: str = "",
            origin: str = "",
            project: str = "",
            priority: str = "",
            expected_output: str = "",
        ) -> Job: ...

    def label(self, project: str) -> str:
        """`GHUMR: ` for a workspace job, so every message says whose work it is; else empty."""
        name = self.wiring.workspace_name(project) if project and self.wiring.workspace_name else ""
        return f"{name}: " if name else ""

    # --- the queue -----------------------------------------------------------

    def _enqueue(self, job: Job, agent: Agent | None = None) -> None:
        with self._lock:
            self._save(job.queued())
            if agent is not None:
                self._queued_agents[job.id] = agent
        self._log(job, "queued", job.title)
        self._dispatch()

    def _dispatch(self) -> None:
        """Start the next eligible job on every desk with a free worker."""
        failed: list[Job] = []
        with self._lock:
            self._flag_overdue(self.wiring.jobs.open())
            if self.wiring.paused():
                return  # a global pause: queued work waits, nobody picks it up
            settled = False
            while not settled:
                settled = True
                queue = sorted(
                    self.wiring.jobs.by_status([JobStatus.ASSIGNED]),
                    key=lambda j: (-j.priority.rank, j.created_at),
                )
                for job in queue:
                    if self.wiring.holds(job) or self._gives_way(job):
                        continue  # queued before this computer stood by, or he is talking now
                    if job.member not in self._running:
                        reason = f"nobody called {job.member!r} is on the team"
                        failed.append(self._fail_quietly(job, reason))
                        settled = False
                        continue
                    if not self._member(job.member).may_work_in(job.project):
                        reason = self._reassigned(job)
                        failed.append(self._fail_quietly(job, reason))
                        settled = False
                        continue
                    if not self.enabled(job.member):
                        continue  # switched off: it waits until they are on, or reassigned
                    ready, broken = self._dependencies(job)
                    if broken:
                        reason = f"dependency {broken} did not complete"
                        failed.append(self._fail_quietly(job, reason))
                        settled = False
                    elif ready and len(self._running[job.member]) < self._capacity(job.member):
                        self._start(job)
        for job in failed:  # told after the lock is let go: a channel may be slow or down
            self._report_safely(job)

    def _dependencies(self, job: Job) -> tuple[bool, str]:
        """(all completed, the id of one that ended failed or cancelled for good).

        A dependency that failed but was retried counts as whatever its newest
        attempt is: still open means keep waiting, completed means satisfied.
        """
        ready = True
        for dep_id in job.depends_on:
            dep = self.job(dep_id)
            if dep is None:
                return False, dep_id
            if dep.status in _DEAD_ENDS:
                dep = self._latest_attempt(dep)
            if dep.status in _DEAD_ENDS:
                return False, dep_id
            ready = ready and dep.status.succeeded
        return ready, ""

    def _latest_attempt(self, job: Job) -> Job:
        seen: set[str] = set()
        while job.id not in seen and len(seen) < _CHAIN_LIMIT:
            seen.add(job.id)
            retries = self.wiring.jobs.retries_of(job.id)
            if not retries:
                break
            job = max(retries, key=lambda j: (j.attempt, j.created_at))
        return job

    def _capacity(self, member: str) -> int:
        return WORKERS_PER_MEMBER + int(self._member(member).delegates)

    def _start(self, job: Job) -> None:
        agent = self._queued_agents.pop(job.id, None) or self._fresh_agent(
            self._member(job.member), read_only=job.read_only
        )
        longer = getattr(self.wiring, "step_budget_for", None)
        budget = longer(job) if longer else 0
        if budget and budget > getattr(agent, "max_steps", 0):  # the lead's daily run is long: plan, make, verify, send
            agent.max_steps = budget
        self._save(job.started(self.wiring.now()))
        self._running[job.member].add(job.id)
        try:
            self._pools[job.member].submit(self._work, job.id, agent)
        except RuntimeError:  # the pool is shut down; the job stays in progress for recovery
            self._running[job.member].discard(job.id)

    def _check_dependencies(self, new_id: str, depends_on: tuple[str, ...]) -> None:
        for dep_id in depends_on:
            if self.job(dep_id) is None:
                msg = f"there is no job {dep_id} to depend on"
                raise TeamError(msg)
        loop = find_cycle(new_id, depends_on, self.job)
        if loop:
            msg = "dependency cycle: " + " -> ".join(loop)
            raise TeamError(msg)

    def _fail_quietly(self, job: Job, reason: str) -> Job:
        self._log(job, "failed", reason, keep=True)
        fresh = self.job(job.id) or job
        done = fresh.finished(self.wiring.now(), f"I could not start this: {reason}", ok=False)
        self._save(done)
        return done

    def _flag_overdue(self, jobs: list[Job]) -> bool:
        """Write one 'overdue' line into the log of each open job past its deadline."""
        flagged = False
        for job in jobs:
            if not job.is_overdue(self.wiring.now()) or job.overdue_noted():
                continue
            with self._lock:
                fresh = self.job(job.id)
                now = self.wiring.now()
                if fresh and fresh.is_overdue(now) and not fresh.overdue_noted():
                    self.presence.log(
                        Event(now, fresh.member, "overdue", "past its deadline", fresh.id)
                    )
                    step = Step(now, "overdue", "past its deadline")
                    self._save(fresh.flagged_overdue(step))
                    flagged = True
        return flagged

    # --- answering what the owner was asked --------------------------------
    def decided(self, approval_id: str, *, granted: bool, feedback: str = "") -> bool:
        """Carry on whichever job was parked on this approval.

        With `feedback` the job is sent back to its employee with the owner's note instead.
        """
        with self._lock:
            match = next(
                ((jid, a) for jid, a in self._agents.items() if approval_id in a.waiting_on()),
                None,
            )
            if match is None:
                return False
            job_id, agent = match
            job = self.job(job_id)
            if job is None or job.status is not JobStatus.WAITING_APPROVAL:
                return False  # paused, cancelled or already carried on in the meantime
            # Visibly back at work at once, so nobody waiting on it sees it parked. The agent
            # stays registered: if more approvals are open it parks again on the same one.
            self._running[job.member].add(job_id)
            if self.wiring.paused():
                self._stops[job_id] = "paused"  # approved during a pause: one step, then park
            self._save(replace(job, status=JobStatus.IN_PROGRESS))
        try:
            self._pools[job.member].submit(
                self._resume, job_id, agent, approval_id, granted, feedback
            )
        except RuntimeError:  # the pool is shut down
            self._running[job.member].discard(job_id)
        return True

    def job_waiting_on(self, approval_id: str) -> Job | None:
        """The job parked on this approval, for assigned and chat jobs alike.

        Read from the saved job (its parked approvals), not from the agents held in
        memory, and only while it is still waiting: once it carries on it is not found.
        """
        return next(
            (
                job
                for job in self.wiring.jobs.open()
                if job.status is JobStatus.WAITING_APPROVAL and approval_id in job.approvals
            ),
            None,
        )

    def request_changes(self, approval_id: str, feedback: str) -> Job | None:
        """Neither yes nor no but "change this": back to the employee with the owner's note.

        The job carries on in memory when its agent is still there. After a restart there
        is no agent to resume, so the same brief goes out again with the note, as a new job.
        Returns the job that now holds the work, or None when nothing was waiting on it.
        """
        with self._lock:  # one decision at a time: a resumed job is never also re-created
            parked = self.job_waiting_on(approval_id)
            if parked is None:
                return None
            agent = self._agents.get(parked.id)
            if agent is not None and approval_id in agent.waiting_on():
                if not self.decided(approval_id, granted=False, feedback=feedback):
                    return None
                return self.job(parked.id) or parked
            self.cancel(parked.id)
            return self.assign(
                parked.member,
                f"{parked.brief}\n\nThe owner asked for changes to your last attempt: {feedback}",
                title=parked.title,
                origin=parked.origin,
                project=parked.project,
                priority=parked.priority.value,
                expected_output=parked.expected_output,
            )

    # --- owner controls ------------------------------------------------------

    def running_job_ids(self) -> list[str]:
        """The jobs a worker has in hand right now."""
        with self._lock:
            return [job_id for running in self._running.values() for job_id in running]

    def kick(self) -> None:
        """Start whatever is queued; called when a global pause ends."""
        self._dispatch()

    def flag_stalled(self, job_id: str, detail: str) -> bool:
        """Write one 'stalled' line into a job's log. False when it already has one.

        Only a note: the job is not touched, killed or moved, so it can still finish.
        """
        with self._lock:
            job = self.job(job_id)
            if job is None or any(step.kind == STALLED for step in job.steps):
                return False
            self._log(job, STALLED, detail, keep=True)
        return True

    def stopping(self, job_id: str) -> bool:
        """True while a pause or cancel waits for the job's current step to end."""
        return job_id in self._stops

    def pause(self, job_id: str) -> Job:
        """Hold a job: at once if it has not started, after the current step if it has."""
        with self._lock:
            job = self._open_job(job_id)
            if job.status is JobStatus.PAUSED:
                msg = f"job {job.id} is already paused"
                raise TeamError(msg)
            if job.status is JobStatus.UNDER_REVIEW:
                msg = f"job {job.id} is waiting for its QA check; pause that job instead"
                raise TeamError(msg)
            if self._stops.get(job.id) == "cancelled":
                msg = f"job {job.id} is already being cancelled"
                raise TeamError(msg)
            if self._is_running(job):
                self._stops[job.id] = "paused"
            else:
                self._hold(job, job.paused(), "paused")
        return self.job(job.id) or job

    def resume(self, job_id: str) -> Job:
        """Put a paused job back in the queue; it starts again from its brief."""
        with self._lock:
            job = self._job_or_refuse(job_id)
            if self._stops.get(job.id) == "paused" and self._is_running(job):
                del self._stops[job.id]  # asked to pause but still going: just carry on
                return job
            if job.status is not JobStatus.PAUSED:
                msg = f"job {job.id} is {job.status.value}, not paused"
                raise TeamError(msg)
            self._save(job.queued())
            mode = "ro" if job.read_only else "rw"
            chat = self._chats.get(f"{job.member}:{job.project}:{mode}")
            if job.id in self._chat_jobs and chat is not None:
                self._queued_agents[job.id] = chat  # a conversation keeps its thread
            self._log(job, "resumed", "back in the queue", keep=True)
        self._dispatch()
        return self.job(job.id) or job

    def cancel(self, job_id: str) -> Job:
        """Stop a job for good, and every job below it that is still open."""
        held: list[Job] = []
        with self._lock:
            job = self._open_job(job_id)
            for item in [job, *self._descendants(job)]:
                if self._is_running(item):
                    self._stops[item.id] = "cancelled"
                else:
                    held.append(self._hold(item, item.cancelled(self.wiring.now()), "cancelled"))
        for done in held:
            self._report_safely(done)
            self._qa_done(done)
        self._dispatch()
        return self.job(job.id) or job

    def retry(self, job_id: str) -> Job:
        """The same work again as a new linked attempt; the original stays as it was."""
        with self._lock:
            job = self._job_or_refuse(job_id)
            if job.status not in _DEAD_ENDS:
                msg = (
                    f"job {job.id} is {job.status.value}; only a failed or cancelled one is retried"
                )
                raise TeamError(msg)
            again = job.retried(uuid4().hex[:8], self.wiring.now())
            self._save(again)
        self._enqueue(again)
        return self.job(again.id) or again

    def _descendants(self, root: Job) -> list[Job]:
        """Open jobs anywhere below this one, however many finished jobs lie between."""
        found = []
        for candidate in self.wiring.jobs.open():
            parent, steps = candidate.parent, 0
            while parent and steps < _CHAIN_LIMIT:
                if parent == root.id:
                    found.append(candidate)
                    break
                above = self.job(parent)
                parent, steps = (above.parent if above else ""), steps + 1
        return found

    def _job_or_refuse(self, job_id: str) -> Job:
        job = self.job(job_id.strip())
        if job is None:
            msg = f"there is no job {job_id!r}"
            raise TeamError(msg)
        return job

    def _open_job(self, job_id: str) -> Job:
        job = self._job_or_refuse(job_id)
        if not job.status.is_open:
            msg = f"job {job.id} is already {job.status.value}"
            raise TeamError(msg)
        return job

    def _is_running(self, job: Job) -> bool:
        return job.id in self._running.get(job.member, ())

    def _hold(self, job: Job, held: Job, kind: str) -> Job:
        """Move a job nobody is working on to a resting state."""
        self._agents.pop(job.id, None)
        self._queued_agents.pop(job.id, None)
        self._withdraw(job.approvals)
        self._save(held)
        self._log(job, kind, f"job {kind}", keep=True)
        if kind in _STOPPED_SAYS:
            self._remember_reply(held, _STOPPED_SAYS[kind])
        return self.job(job.id) or held

    def _withdraw(self, request_ids: Iterable[str]) -> None:
        """Refuse the approvals a job was parked on, so a late tap cannot do anything."""
        decide = getattr(self.wiring.executor, "decide", None)
        for request_id in request_ids:
            try:
                if decide is not None:
                    decide(request_id, granted=False, via=Channel.LOCAL_UI)
            except Exception:  # already decided, expired or unknown: nothing left to withdraw
                log.info("approval %s was not withdrawn", request_id, exc_info=True)

    def _stopped(self, job_id: str) -> None:
        """The agent stopped between steps because the owner asked."""
        told: Job | None = None
        with self._lock:
            job = self.job(job_id)
            if job is None:
                return
            reason = self._stops.get(job_id)
            self._agents.pop(job_id, None)
            if reason is None:  # resumed while it was stopping: back in the queue
                self._save(job.queued())
                self._log(job, "resumed", "back in the queue", keep=True)
                return
            cancelled = reason == "cancelled"
            kind = "cancelled" if cancelled else "paused"
            saved = job.cancelled(self.wiring.now()) if cancelled else job.paused()
            self._save(saved)
            self._log(job, kind, "stopped after a step", keep=True)
            self._remember_reply(saved, _STOPPED_SAYS[kind])
            self.presence.log(
                Event(self.wiring.now(), job.member, "stopped", job.title, job.id), idle=True
            )
            told = saved if cancelled else None
        if told is not None:
            self._report_safely(told)
            self._qa_done(told)

    def _report_safely(self, job: Job) -> None:
        try:
            self._report(job)
        except Exception:  # the channel may be down or not wired yet
            log.warning("could not report job %s", job.id, exc_info=True)

    def _tell(self, job: Job, text: str) -> None:
        """A short notice to the channel the job came from; never raises."""
        if not job.origin or job.parent:
            return
        try:
            name = self._member(job.member).name
            self.wiring.notify(job.origin, f"{self.label(job.project)}{name}: {text}", ())
        except Exception:
            log.warning("could not tell %s about job %s", job.origin, job.id, exc_info=True)

    def _log(self, job: Job, kind: str, detail: str, *, keep: bool = False) -> None:
        """An event on the activity feed that leaves the member's state alone."""
        now = self.wiring.now()
        self.presence.log(Event(now, job.member, kind, detail, job.id))
        if keep:
            fresh = self.job(job.id) or job
            self._save(fresh.noted(Step(now, kind, detail[:300])))
