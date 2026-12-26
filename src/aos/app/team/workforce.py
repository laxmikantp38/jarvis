"""The owner's controls over people rather than jobs; a mixin of `Team`, split out to keep it short.

Switching an employee off stops new work reaching them, with a reason and who else can do it;
what is queued for them waits. Reassigning moves a queued, paused or failed job to someone who
holds the tools it used and may work in its workspace. The state shown for each employee is
the live presence, unless it is calm: then a switch-off or a paused job shows as paused, and a
job that failed in the last few minutes as an error.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

from aos.app.team.presence import ACTIVE, Presences, State
from aos.app.team.shared import TeamError, Wiring, refuse_outside
from aos.common.service_wait import Listener
from aos.domain.team.job import Job, JobStatus, Step
from aos.domain.team.members import CHIEF, Member
from aos.domain.team.workforce import MemberState, lacks, stand_ins, tools_used

if TYPE_CHECKING:
    from aos.app.agent.loop import Agent

log = logging.getLogger(__name__)

ERROR_WINDOW = timedelta(minutes=10)
"""A failed job shows its employee in error for this long."""
STATE_SCAN = 200
REASSIGNABLE = frozenset(
    {JobStatus.CREATED, JobStatus.ASSIGNED, JobStatus.PAUSED, JobStatus.FAILED}
)
SERVICE = "service"
"""The step kind written when a job starts waiting on an outside service."""


def shown_state(
    live: State,
    *,
    enabled: bool,
    has_paused: bool,
    last_ended: Job | None,
    now: datetime,
) -> State:
    """What one employee looks like: work in hand first, then switched off, error, paused."""
    if live in ACTIVE:
        return live
    if not enabled:
        return State.PAUSED
    failed = last_ended is not None and last_ended.status is JobStatus.FAILED
    if failed and last_ended.finished_at and now - last_ended.finished_at <= ERROR_WINDOW:  # type: ignore[union-attr]
        return State.ERROR
    if has_paused:
        return State.PAUSED
    return live


class Workforce:
    wiring: Wiring
    members: tuple[Member, ...]
    presence: Presences
    _lock: threading.RLock

    if TYPE_CHECKING:
        _queued_agents: dict[str, Agent]
        _chat_jobs: set[str]

        def job(self, job_id: str) -> Job | None: ...

        def _save(self, job: Job) -> None: ...

        def _member(self, key: str) -> Member: ...

        def _dispatch(self) -> None: ...

        def _enqueue(self, job: Job, agent: Agent | None = None) -> None: ...

        def _log(self, job: Job, kind: str, detail: str, *, keep: bool = False) -> None: ...

        def _job_or_refuse(self, job_id: str) -> Job: ...

        def _is_running(self, job: Job) -> bool: ...

        def _refuse_cycles(self, who: Member, parent_id: str) -> None: ...

    # --- switched on or off ------------------------------------------------------------

    def _member_states(self) -> dict[str, MemberState]:
        held: dict[str, MemberState] | None = self.__dict__.get("_member_state_cache")
        if held is None:
            held = {}
            repo = self.wiring.member_states
            if repo is not None:
                try:
                    held = {s.member: s for s in repo.all()}
                except Exception:  # the table may not exist before its migration: all on
                    log.warning("could not read who is switched off", exc_info=True)
            self.__dict__["_member_state_cache"] = held
        return held

    def member_state(self, key: str) -> MemberState:
        return self._member_states().get(key) or MemberState(member=key)

    def enabled(self, key: str) -> bool:
        return self.member_state(key).enabled

    def set_enabled(self, key: str, *, enabled: bool, reason: str = "") -> MemberState:
        """Switch an employee on or off. Off: no new work; queued work waits for them."""
        who = self._member(key)
        if who.key == CHIEF and not enabled:
            msg = f"{who.name} runs the team and cannot be switched off; pause his work instead"
            raise TeamError(msg)
        state = MemberState(
            member=who.key,
            enabled=enabled,
            reason="" if enabled else reason.strip()[:300],
            changed_at=self.wiring.now(),
        )
        if self.wiring.member_states is not None:
            try:
                self.wiring.member_states.save(state)
            except Exception as failure:
                log.warning("could not save the state of %s", who.key, exc_info=True)
                msg = f"could not save the change: {failure}"
                raise TeamError(msg) from failure
        with self._lock:
            self._member_states()[who.key] = state
        self._announce_state(who.key)
        if enabled:
            self._dispatch()
        return state

    def _refuse_disabled(self, who: Member, project: str) -> None:
        """New work for someone switched off: refused, saying why and who else can do it."""
        state = self.member_state(who.key)
        if state.enabled:
            return
        why = f" ({state.reason})" if state.reason else ""
        on = [m.key for m in self.members if self.enabled(m.key)]
        others = stand_ins(who, self.members, project, on)[:3]
        if others:
            tail = ", ".join(f"{m.name} ({m.title})" for m in others) + " can do it instead"
        else:
            tail = "nobody else on the team can take it; switch them back on first"
        msg = f"{who.name} is switched off{why}; {tail}"
        raise TeamError(msg)

    def _announce_state(self, key: str) -> None:
        bus = self.wiring.events
        if bus is None:
            return
        try:
            bus.emit(
                "agent.status_changed",
                member=key,
                job_id="",
                project="",
                data={"state": self.state_of(key).value, "doing": "", "enabled": self.enabled(key)},
            )
        except Exception:  # the switch still holds without the event
            log.warning("could not announce the state of %s", key, exc_info=True)

    # --- what each one looks like --------------------------------------------------------

    def states(self) -> dict[str, State]:
        """Every member's shown state, from one read of the board."""
        now = self.wiring.now()
        try:
            recent = self.wiring.jobs.recent(STATE_SCAN)
            paused = {j.member for j in self.wiring.jobs.by_status([JobStatus.PAUSED])}
        except Exception:  # the live presence is still worth showing
            log.warning("could not read the board for member states", exc_info=True)
            recent, paused = [], set()
        last: dict[str, Job] = {}
        for job in recent:
            if job.finished_at is None or job.status.is_open:
                continue
            seen = last.get(job.member)
            if seen is None or (seen.finished_at and job.finished_at > seen.finished_at):
                last[job.member] = job
        return {
            m.key: shown_state(
                self.presence.presence(m.key).state,
                enabled=self.enabled(m.key),
                has_paused=m.key in paused,
                last_ended=last.get(m.key),
                now=now,
            )
            for m in self.members
        }

    def state_of(self, key: str) -> State:
        return self.states().get(key, State.IDLE)

    # --- reassigning -----------------------------------------------------------------------

    def reassign(self, job_id: str, member: str) -> Job:
        """Move a queued, paused or failed job to someone else; the history records the move.

        A failed job stays as it was and gets a new attempt with the new owner.
        """
        with self._lock:
            job = self._job_or_refuse(job_id)
            who = self._member(member)
            self._check_reassign(job, who)
            note = f"reassigned from {self._member(job.member).name} to {who.name}"
            if job.status is JobStatus.FAILED:
                moved = job.retried(uuid4().hex[:8], self.wiring.now(), member=who.key)
                self._log(job, "reassigned", f"{note} as job {moved.id}", keep=True)
                self._save(moved)
                self._log(moved, "reassigned", f"{note}, from job {job.id}", keep=True)
            else:
                self._queued_agents.pop(job.id, None)  # a chat thread belongs to the old owner
                self._chat_jobs.discard(job.id)
                moved = replace(self.job(job.id) or job, member=who.key)
                self._save(moved)
                self._log(moved, "reassigned", note, keep=True)
        if job.status is JobStatus.FAILED:
            self._enqueue(self.job(moved.id) or moved)
        else:
            self._dispatch()
        return self.job(moved.id) or moved

    def _check_reassign(self, job: Job, who: Member) -> None:
        if job.status not in REASSIGNABLE or self._is_running(job):
            msg = (
                f"job {job.id} is {job.status.value}; only a queued, paused or failed job "
                "can be reassigned"
            )
            raise TeamError(msg)
        if who.key == job.member:
            msg = f"job {job.id} is already {who.name}'s"
            raise TeamError(msg)
        if not self.enabled(who.key):
            msg = f"{who.name} is switched off; switch them on first"
            raise TeamError(msg)
        refuse_outside(who, job.project)
        missing = lacks(who, tools_used((s.kind, s.detail) for s in job.steps))
        if missing:
            msg = f"{who.name} does not hold the tools this job needs: {', '.join(missing)}"
            raise TeamError(msg)
        self._refuse_cycles(who, job.parent)

    # --- waiting on an outside service -------------------------------------------------------

    def _service_waiter(self, job_id: str) -> Listener:
        """While a model call waits on a provider retry or a cooling model, the job says so."""

        def heard(detail: str, waiting: bool) -> None:
            with self._lock:
                job = self.job(job_id)
                if job is None:
                    return
                if waiting and job.status is JobStatus.IN_PROGRESS:
                    step = Step(self.wiring.now(), SERVICE, f"awaiting external service: {detail}")
                    self._save(replace(job, status=JobStatus.AWAITING_SERVICE).noted(step))
                elif not waiting and job.status is JobStatus.AWAITING_SERVICE:
                    self._save(replace(job, status=JobStatus.IN_PROGRESS))

        return heard
