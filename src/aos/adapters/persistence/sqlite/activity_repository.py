"""The activity log's reads in SQLite: every query goes by an indexed job id or time."""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.event_repository import _event
from aos.adapters.persistence.sqlite.models import EventLogRow, ModelUsageRow, TeamJobRow
from aos.adapters.persistence.sqlite.studio_repository import _job
from aos.adapters.persistence.sqlite.usage_repository import _attempt
from aos.domain.ai.usage import Attempt
from aos.domain.events.entry import LogEvent
from aos.domain.team.job import Job
from aos.domain.work.project import keys_of

NOISE = ("agent.status_changed", "task.progress_updated")
"""Presence and step chatter: the job's own steps already say what it did."""
CHUNK = 400


def _utc(moment: datetime) -> datetime:
    """Job times are stored as UTC wall time; compare in the same terms."""
    return moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)


def _chunks(ids: Collection[str]) -> list[list[str]]:
    items = sorted({i for i in ids if i})
    return [items[n : n + CHUNK] for n in range(0, len(items), CHUNK)]


class SqliteActivityRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def roots(
        self,
        *,
        before: datetime | None,
        since: datetime | None,
        until: datetime | None,
        project: str,
        limit: int,
    ) -> list[Job]:
        top = or_(
            TeamJobRow.doc["parent"].as_string() == "",
            TeamJobRow.doc["parent"].as_string().is_(None),
        )
        query = select(TeamJobRow).where(top)
        if before is not None:
            query = query.where(TeamJobRow.created_at < _utc(before))
        if since is not None:
            query = query.where(TeamJobRow.created_at >= _utc(since))
        if until is not None:
            query = query.where(TeamJobRow.created_at < _utc(until))
        if project:
            query = query.where(TeamJobRow.project.in_(keys_of(project)))
        with self._sessions() as session:
            rows = session.scalars(query.order_by(TeamJobRow.created_at.desc()).limit(limit))
            return [_job(row.doc) for row in rows.all()]

    def jobs(self, ids: Collection[str]) -> list[Job]:
        found: list[Job] = []
        with self._sessions() as session:
            for part in _chunks(ids):
                rows = session.scalars(select(TeamJobRow).where(TeamJobRow.id.in_(part))).all()
                found.extend(_job(row.doc) for row in rows)
        return found

    def children(self, ids: Collection[str]) -> list[Job]:
        found: list[Job] = []
        parent = TeamJobRow.doc["parent"].as_string()
        with self._sessions() as session:
            for part in _chunks(ids):
                rows = session.scalars(select(TeamJobRow).where(parent.in_(part))).all()
                found.extend(_job(row.doc) for row in rows)
        return found

    def events(self, ids: Collection[str]) -> list[LogEvent]:
        found: dict[int, LogEvent] = {}
        with self._sessions() as session:
            for part in _chunks(ids):
                query = select(EventLogRow).where(
                    or_(EventLogRow.job_id.in_(part), EventLogRow.parent_job.in_(part)),
                    EventLogRow.type.not_in(NOISE),
                )
                for row in session.scalars(query).all():
                    found[row.id] = _event(row)
        return [found[k] for k in sorted(found)]

    def usage(self, ids: Collection[str]) -> list[Attempt]:
        found: list[tuple[int, Attempt]] = []
        with self._sessions() as session:
            for part in _chunks(ids):
                rows = session.scalars(
                    select(ModelUsageRow).where(ModelUsageRow.job_id.in_(part))
                ).all()
                found.extend((row.id, _attempt(row)) for row in rows)
        return [a for _, a in sorted(found, key=lambda pair: pair[0])]
