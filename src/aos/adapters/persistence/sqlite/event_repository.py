"""The event log in SQLite."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import EventLogRow
from aos.domain.events.entry import LogEvent
from aos.domain.work.project import keys_of

Row = EventLogRow


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _event(row: Row) -> LogEvent:
    return LogEvent(
        id=row.id,
        at=_aware(row.at),
        type=row.type,
        member=row.member,
        job_id=row.job_id,
        project=row.project,
        data=dict(row.data or {}),
        parent_job=row.parent_job or "",
    )


class SqliteEventRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def append(  # noqa: PLR0913, PLR0917 - the fields of one event
        self,
        at: datetime,
        type: str,
        member: str,
        job_id: str,
        project: str,
        data: dict[str, Any],
        *,
        parent_job: str = "",
    ) -> LogEvent:
        with self._sessions() as session, session.begin():
            row = Row(
                at=_naive(at),
                type=type,
                member=member,
                job_id=job_id,
                project=project,
                data=data,
                parent_job=parent_job or None,
            )
            session.add(row)
            session.flush()
            return _event(row)

    def after(self, after_id: int, limit: int = 500, type: str = "") -> list[LogEvent]:
        query = select(Row).where(Row.id > after_id)
        if type:
            query = query.where(Row.type == type)
        with self._sessions() as session:
            rows = session.scalars(query.order_by(Row.id).limit(limit)).all()
            return [_event(r) for r in rows]

    def newest(self, limit: int = 100, type: str = "") -> list[LogEvent]:
        query = select(Row)
        if type:
            query = query.where(Row.type == type)
        with self._sessions() as session:
            rows = session.scalars(query.order_by(Row.id.desc()).limit(limit)).all()
            return [_event(r) for r in reversed(rows)]

    def for_project(self, project: str, limit: int = 30) -> list[LogEvent]:
        query = select(Row).where(Row.project.in_(keys_of(project)))
        with self._sessions() as session:
            rows = session.scalars(query.order_by(Row.id.desc()).limit(limit)).all()
            return [_event(r) for r in reversed(rows)]

    def last_id(self) -> int:
        with self._sessions() as session:
            return int(session.scalar(select(func.max(Row.id))) or 0)

    def first_id(self) -> int:
        with self._sessions() as session:
            return int(session.scalar(select(func.min(Row.id))) or 0)

    def prune(self, before: datetime) -> int:
        with self._sessions() as session, session.begin():
            result = session.execute(delete(Row).where(Row.at < _naive(before)))
            return int(getattr(result, "rowcount", 0) or 0)
