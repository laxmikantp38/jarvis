from __future__ import annotations

import logging
import re
from datetime import UTC, datetime

from sqlalchemy import bindparam, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import (
    EventRow,
    ProjectMemoryRow,
    ProjectRow,
    SocialAccountRow,
    TaskRow,
    UserFactRow,
)
from aos.common.timeutil import utc_now
from aos.domain.memory.classification import Confidentiality
from aos.domain.work.event import Event, EventType
from aos.domain.work.memory import MemoryEntry, MemoryKind
from aos.domain.work.project import Division, Project, ProjectStatus, keys_of, resolve_key
from aos.domain.work.social import SocialAccount
from aos.domain.work.task import Attention, Task, TaskStatus

log = logging.getLogger(__name__)
_FTS_WARNED: list[bool] = []
"""Set once the missing-index fallback has been logged."""

_SEARCH = text(
    "SELECT m.id AS id, -bm25(project_memory_fts) AS score FROM project_memory_fts "
    "JOIN project_memory m ON m.id = project_memory_fts.rowid "
    "WHERE project_memory_fts MATCH :match AND m.project IN :projects "
    "ORDER BY score DESC, m.id DESC LIMIT :limit"
).bindparams(bindparam("projects", expanding=True))


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class SqliteProjectRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def all(self) -> list[Project]:
        with self._sessions() as session:
            rows = session.scalars(select(ProjectRow).order_by(ProjectRow.key)).all()
            return [_project(row) for row in rows]

    def get(self, key: str) -> Project | None:
        wanted = resolve_key(key)
        return next((p for p in self.all() if p.key == wanted), None)

    def add_missing(
        self, projects: list[Project], superseded: dict[str, dict[str, str]] | None = None
    ) -> list[str]:
        inserted: list[str] = []
        old_seeds = superseded or {}
        with self._sessions() as session, session.begin():
            existing = {row.key: row for row in session.scalars(select(ProjectRow)).all()}
            for project in projects:
                row = existing.get(project.key)
                if row is None:
                    session.add(
                        ProjectRow(
                            key=project.key,
                            name=project.name,
                            objective=project.objective,
                            status=project.status.value,
                            site=project.site,
                            repo=project.repo,
                            brand=project.brand,
                            summary=project.summary,
                            division=project.division.value if project.division else "",
                        )
                    )
                    inserted.append(project.key)
                    continue
                for field in ("site", "repo", "brand", "summary"):
                    if not getattr(row, field) and getattr(project, field):
                        setattr(row, field, getattr(project, field))
                if not row.division and project.division:
                    row.division = project.division.value
                for field, old in old_seeds.get(project.key, {}).items():
                    if getattr(row, field) == old:  # still the old seed, so never edited
                        setattr(row, field, getattr(project, field))
        return inserted


def _division(text: str | None) -> Division | None:
    """An unknown stored value is no division rather than a crash."""
    try:
        return Division(text) if text else None
    except ValueError:
        return None


def _project(row: ProjectRow) -> Project:
    return Project(
        key=row.key,
        name=row.name,
        objective=row.objective,
        status=ProjectStatus(row.status),
        site=row.site or "",
        repo=row.repo or "",
        brand=row.brand or "",
        summary=row.summary or "",
        division=_division(row.division),
    )


class SqliteProjectMemoryRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def add(
        self, project: str, kind: MemoryKind, text: str, source: str, at: datetime
    ) -> MemoryEntry:
        with self._sessions() as session, session.begin():
            row = ProjectMemoryRow(
                project=project,
                kind=kind.value,
                text=text,
                source=source,
                created_at=at.astimezone(UTC).replace(tzinfo=None) if at.tzinfo else at,
                pinned=False,
            )
            session.add(row)
            session.flush()
            return _entry(row)

    def get(self, entry_id: int) -> MemoryEntry | None:
        with self._sessions() as session:
            row = session.get(ProjectMemoryRow, entry_id)
            return _entry(row) if row else None

    def for_project(self, project: str) -> list[MemoryEntry]:
        query = (
            select(ProjectMemoryRow)
            .where(ProjectMemoryRow.project == project)
            .order_by(ProjectMemoryRow.pinned.desc(), ProjectMemoryRow.id.desc())
        )
        with self._sessions() as session:
            return [_entry(row) for row in session.scalars(query).all()]

    def set_pinned(self, entry_id: int, *, pinned: bool) -> bool:
        with self._sessions() as session, session.begin():
            row = session.get(ProjectMemoryRow, entry_id)
            if row is None:
                return False
            row.pinned = pinned
            return True

    def remove(self, entry_id: int) -> bool:
        with self._sessions() as session, session.begin():
            row = session.get(ProjectMemoryRow, entry_id)
            if row is None:
                return False
            session.delete(row)
            return True

    def count(self, project: str) -> int:
        with self._sessions() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(ProjectMemoryRow)
                    .where(ProjectMemoryRow.project == project)
                )
                or 0
            )

    def search(
        self, projects: tuple[str, ...], match: str, limit: int
    ) -> list[tuple[MemoryEntry, float]]:
        if not projects or not match:
            return []
        try:
            with self._sessions() as session:
                hits = session.execute(
                    _SEARCH, {"match": match, "projects": list(projects), "limit": limit}
                ).all()
                rows = {
                    r.id: r
                    for r in session.scalars(
                        select(ProjectMemoryRow).where(
                            ProjectMemoryRow.id.in_([h.id for h in hits])
                        )
                    ).all()
                }
                return [(_entry(rows[h.id]), float(h.score)) for h in hits if h.id in rows]
        except OperationalError:
            if not _FTS_WARNED:
                _FTS_WARNED.append(True)
                log.warning("memory search index is missing; using the plain word filter")
            return self._word_filter(projects, match, limit)

    def _word_filter(
        self, projects: tuple[str, ...], match: str, limit: int
    ) -> list[tuple[MemoryEntry, float]]:
        """The old behaviour: entries holding every word, pinned then newest."""
        words = re.findall(r'"(\w+)"\*', match)
        found = [e for p in projects for e in self.for_project(p)]
        found = [e for e in found if all(w in e.text.lower() for w in words)]
        found.sort(key=lambda e: (not e.pinned, -e.id))
        return [(e, 0.0) for e in found[:limit]]


def _entry(row: ProjectMemoryRow) -> MemoryEntry:
    return MemoryEntry(
        id=row.id,
        project=row.project,
        kind=MemoryKind(row.kind),
        text=row.text,
        source=row.source,
        created_at=_utc(row.created_at),
        pinned=bool(row.pinned),
    )


class SqliteTaskRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def open_tasks(self, project_key: str | None = None) -> list[Task]:
        with self._sessions() as session:
            query = select(TaskRow).where(TaskRow.status == TaskStatus.OPEN.value)
            if project_key:
                query = query.where(TaskRow.project_key.in_(keys_of(project_key)))
            rows = session.scalars(query.order_by(TaskRow.created_at)).all()
            return [self._to_domain(row) for row in rows]

    def get(self, task_id: str) -> Task | None:
        with self._sessions() as session:
            row = session.get(TaskRow, task_id)
            return self._to_domain(row) if row else None

    def save(self, task: Task) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(TaskRow, task.id)
            if row is None:
                row = TaskRow(id=task.id)
                session.add(row)
            row.project_key = task.project_key
            row.title = task.title
            row.status = task.status.value
            row.attention = task.attention.value
            row.confidentiality = task.confidentiality.value
            row.notes = task.notes
            row.created_at = task.created_at
            row.completed_at = task.completed_at

    def remove(self, task_id: str) -> bool:
        with self._sessions() as session, session.begin():
            row = session.get(TaskRow, task_id)
            if row is None:
                return False
            session.delete(row)
            return True

    @staticmethod
    def _to_domain(row: TaskRow) -> Task:
        return Task(
            id=row.id,
            project_key=row.project_key,
            title=row.title,
            created_at=_utc(row.created_at),
            status=TaskStatus(row.status),
            attention=Attention(row.attention),
            confidentiality=Confidentiality(row.confidentiality),
            notes=row.notes,
            completed_at=_utc(row.completed_at) if row.completed_at else None,
        )


class SqliteEventStore:
    """Append-only in the application and in the database (AD-8)."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def append(self, event: Event) -> None:
        with self._sessions() as session, session.begin():
            session.add(
                EventRow(
                    id=event.id,
                    type=event.type.value,
                    occurred_at=event.occurred_at,
                    recorded_at=event.recorded_at,
                    payload=event.payload,
                    project_key=event.project_key,
                    task_id=event.task_id,
                )
            )

    def recent(self, limit: int = 50) -> list[Event]:
        with self._sessions() as session:
            rows = session.scalars(
                select(EventRow).order_by(EventRow.occurred_at.desc()).limit(limit)
            ).all()
            return [
                Event(
                    id=row.id,
                    type=EventType(row.type),
                    occurred_at=_utc(row.occurred_at),
                    recorded_at=_utc(row.recorded_at),
                    payload=row.payload,
                    project_key=resolve_key(row.project_key) if row.project_key else None,
                    task_id=row.task_id,
                )
                for row in rows
            ]


class SqliteUserFactRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def get(self, key: str) -> tuple[str, Confidentiality] | None:
        with self._sessions() as session:
            row = session.get(UserFactRow, key)
            if row is None:
                return None
            return row.value, Confidentiality(row.confidentiality)

    def set(self, key: str, value: str, confidentiality: Confidentiality) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(UserFactRow, key)
            if row is None:
                row = UserFactRow(key=key)
                session.add(row)
            row.value = value
            row.confidentiality = confidentiality.value
            row.updated_at = utc_now().replace(tzinfo=None)

    def all(self) -> dict[str, str]:
        with self._sessions() as session:
            rows = session.scalars(select(UserFactRow).order_by(UserFactRow.key)).all()
            return {row.key: row.value for row in rows}


class SqliteSocialAccountRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def all(self) -> list[SocialAccount]:
        with self._sessions() as session:
            rows = session.scalars(
                select(SocialAccountRow).order_by(SocialAccountRow.project, SocialAccountRow.id)
            ).all()
            return [_account(row) for row in rows]

    def for_project(self, project: str) -> list[SocialAccount]:
        wanted = resolve_key(project)
        return [a for a in self.all() if a.workspace == wanted]

    def get(self, project: str, platform: str) -> SocialAccount | None:
        wanted = resolve_key(project)
        return next(
            (a for a in self.all() if a.workspace == wanted and a.platform == platform), None
        )

    def add_missing(self, accounts: list[SocialAccount]) -> int:
        added = 0
        with self._sessions() as session, session.begin():
            have = {
                (r.project, r.platform) for r in session.scalars(select(SocialAccountRow)).all()
            }
            known = set(session.scalars(select(ProjectRow.key)).all())
            for account in accounts:
                if (account.workspace, account.platform) in have or account.workspace not in known:
                    continue
                session.add(
                    SocialAccountRow(
                        project=account.workspace,
                        platform=account.platform,
                        handle=account.handle,
                        url=account.url,
                        connected=account.connected,
                        credential=account.credential,
                    )
                )
                added += 1
        return added

    def set_connected(self, project: str, platform: str, *, connected: bool) -> None:
        with self._sessions() as session, session.begin():
            row = session.scalars(
                select(SocialAccountRow).where(
                    SocialAccountRow.project == resolve_key(project),
                    SocialAccountRow.platform == platform,
                )
            ).first()
            if row is not None:
                row.connected = connected


def _account(row: SocialAccountRow) -> SocialAccount:
    return SocialAccount(
        workspace=row.project,
        platform=row.platform,
        handle=row.handle,
        url=row.url,
        connected=bool(row.connected),
        credential=row.credential or "",
    )
