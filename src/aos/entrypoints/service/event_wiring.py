"""Composition for the event log: who tells the bus about approvals.

The executor is built before the team, so it is given a function that finds the
team only when an approval happens.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.activity_repository import SqliteActivityRepository
from aos.adapters.persistence.sqlite.event_repository import SqliteEventRepository
from aos.adapters.persistence.sqlite.studio_repository import SqliteJobRepository
from aos.app.activity.timeline import Timeline
from aos.app.events.bus import EventBus
from aos.app.team.team import Team, current_job
from aos.domain.team.job import JobStatus
from aos.ports.persistence.studio import JobRepository

PARENTS_KEPT = 2000


def parent_lookup(jobs: JobRepository) -> Callable[[str], str]:
    """job id -> its parent's id, remembered: a job's parent never changes once it exists."""
    known: dict[str, str] = {}
    lock = threading.Lock()

    def parent_of(job_id: str) -> str:
        with lock:
            if job_id in known:
                return known[job_id]
        job = jobs.get(job_id)
        if job is None:  # not saved yet (or not a team job): ask again next time
            return ""
        with lock:
            if len(known) >= PARENTS_KEPT:
                known.pop(next(iter(known)))
            known[job_id] = job.parent
        return job.parent

    return parent_of


def event_bus(sessions: sessionmaker[Session], now: Callable[[], datetime]) -> EventBus:
    """The bus over the SQLite log, filling in each event's parent job."""
    lookup = parent_lookup(SqliteJobRepository(sessions))
    return EventBus(SqliteEventRepository(sessions), now, parent_of=lookup)


def activity_timeline(sessions: sessionmaker[Session]) -> Timeline:
    return Timeline(SqliteActivityRepository(sessions))


def approval_announcer(
    bus: EventBus, team_of: Callable[[], Team | None]
) -> Callable[[str, dict[str, str]], None]:
    """Tag each approval and tool event with the job it belongs to, when that can be told."""

    def announce(kind: str, data: dict[str, str]) -> None:
        team = team_of()
        job_id = current_job()
        job = team.job(job_id) if team is not None and job_id else None
        if job is None and team is not None and kind.startswith("approval."):
            # a decision arrives from the UI, outside any job
            parked = team.wiring.jobs.by_status([JobStatus.WAITING_APPROVAL])
            job = next((j for j in parked if data.get("approval_id") in j.approvals), None)
        bus.emit(
            kind,
            member=job.member if job else "",
            job_id=job.id if job else "",
            project=job.project if job else "",
            data=data,
        )

    return announce
