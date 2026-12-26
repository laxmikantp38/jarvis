"""Content QA results in SQLite, kept beside `models.py`: one row per check, never updated."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from aos.adapters.persistence.sqlite.models import Base
from aos.domain.marketing.qa import QaResult


class SocialQaRow(Base):
    __tablename__ = "social_qa"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    asset_id: Mapped[str] = mapped_column(String(64))
    content_version: Mapped[str] = mapped_column(String(64))
    passed: Mapped[bool] = mapped_column(Boolean)
    problems: Mapped[str] = mapped_column(Text, default="[]")
    notes: Mapped[str] = mapped_column(Text, default="[]")
    checked_by: Mapped[str] = mapped_column(String(32), default="")
    checked_at: Mapped[datetime] = mapped_column(DateTime)


def _lines(text: str) -> tuple[str, ...]:
    try:
        found = json.loads(text or "[]")
    except ValueError:
        return ()
    return tuple(str(line) for line in found) if isinstance(found, list) else ()


def _result(row: SocialQaRow) -> QaResult:
    at = row.checked_at
    return QaResult(
        id=row.id,
        asset_id=row.asset_id,
        content_version=row.content_version,
        passed=bool(row.passed),
        checked_at=at if at.tzinfo else at.replace(tzinfo=UTC),
        problems=_lines(row.problems),
        notes=_lines(row.notes),
        checked_by=row.checked_by,
    )


class SqliteQaRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def save(self, result: QaResult) -> None:
        at = result.checked_at
        with self._sessions() as session, session.begin():
            session.add(
                SocialQaRow(
                    id=result.id,
                    asset_id=result.asset_id,
                    content_version=result.content_version,
                    passed=result.passed,
                    problems=json.dumps(list(result.problems), ensure_ascii=False),
                    notes=json.dumps(list(result.notes), ensure_ascii=False),
                    checked_by=result.checked_by[:32],
                    checked_at=at.astimezone(UTC).replace(tzinfo=None) if at.tzinfo else at,
                )
            )

    def latest(self, asset_id: str, content_version: str = "") -> QaResult | None:
        query = select(SocialQaRow).where(SocialQaRow.asset_id == asset_id)
        if content_version:
            query = query.where(SocialQaRow.content_version == content_version)
        with self._sessions() as session:
            row = session.scalars(query.order_by(SocialQaRow.checked_at.desc()).limit(1)).first()
            return _result(row) if row else None
