"""Turns a job's change of state into events, so no caller has to remember to.

The team saves every job through one place; comparing the stored job with the
one being saved there is what keeps the log honest about every transition.
"""

from __future__ import annotations

import logging

from aos.app.events.bus import EventBus
from aos.app.events.qa import qa_result
from aos.domain.team.job import Job, JobStatus

log = logging.getLogger(__name__)

_RAN = {JobStatus.IN_PROGRESS, JobStatus.WAITING_APPROVAL, JobStatus.AWAITING_SERVICE}
_ENDINGS = {
    JobStatus.COMPLETED: "task.completed",
    JobStatus.VERIFIED: "task.completed",
    JobStatus.FAILED: "task.failed",
    JobStatus.CANCELLED: "task.cancelled",
}


def _data(job: Job, *, outcome: bool = False) -> dict[str, object]:
    data: dict[str, object] = {
        "title": job.title,
        "status": job.status.value,
        "priority": job.priority.value,
        "attempt": job.attempt,
    }
    if job.verification:
        data["verification"] = job.verification.value
    if job.parent:
        data["parent"] = job.parent
    if job.retry_of:
        data["retry_of"] = job.retry_of
    if outcome:
        data["result"] = job.result
    return data


def announce_change(bus: EventBus, before: Job | None, after: Job) -> None:
    """Emit what changed between the stored job and the one now being stored."""
    who = {"member": after.member, "job_id": after.id, "project": after.project}
    old = before.status if before is not None else None
    if before is None:
        _created(bus, after, who)
        old = JobStatus.CREATED
    new = after.status
    if new is old or old is None:
        return
    if old in _RAN and new not in _RAN and new not in _ENDINGS:
        # Stopped or cut short: the run is over, unfinished; or done and held for QA.
        _agent_ended(bus, after, who, ok=new is JobStatus.UNDER_REVIEW)
    if new is JobStatus.ASSIGNED:
        kind = "task.resumed" if old is JobStatus.PAUSED else "task.assigned"
        bus.emit(kind, data=_data(after), **who)
    elif new is JobStatus.IN_PROGRESS and old in {JobStatus.ASSIGNED, JobStatus.CREATED}:
        bus.emit("task.started", data=_data(after), **who)
        bus.emit("agent.started", data=_data(after), **who)
    elif (new in _RAN or new is JobStatus.UNDER_REVIEW) and old in _RAN:
        # Parked on an approval or a provider, carried on after, or held for QA: a note.
        bus.emit("task.progress_updated", data={**_data(after), "kind": "status"}, **who)
    elif new is JobStatus.PAUSED:
        bus.emit("task.paused", data=_data(after), **who)
    elif new in _ENDINGS:
        bus.flush(after.id)  # the last held step, before the ending
        bus.emit(_ENDINGS[new], data=_data(after, outcome=True), **who)
        _qa(bus, after, who)
        if old in _RAN:
            _agent_ended(bus, after, who)
        bus.forget(after.id)
    else:
        log.debug("job %s: no event for %s -> %s", after.id, old.value, new.value)


def _qa(bus: EventBus, job: Job, who: dict[str, str]) -> None:
    """The QA member's verdict, right after her job's own ending."""
    verdict = qa_result(job)
    if verdict is not None:
        bus.emit("qa.result", data=verdict, **who)


def _created(bus: EventBus, job: Job, who: dict[str, str]) -> None:
    bus.emit("task.created", data=_data(job), **who)
    if job.retry_of:
        bus.emit("task.retried", data=_data(job), **who)


def _agent_ended(bus: EventBus, job: Job, who: dict[str, str], *, ok: bool = False) -> None:
    data = {**_data(job, outcome=True), "ok": ok or job.status.succeeded}
    bus.emit("agent.completed", data=data, **who)
