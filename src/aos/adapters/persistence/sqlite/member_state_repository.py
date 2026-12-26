"""Which employees are switched on, in SQLite: one row per member, kept beside `models.py`."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from aos.adapters.persistence.sqlite.models import Base
from aos.domain.team.workforce import MemberState


class MemberStateRow(Base):
    """An employee the owner switched on or off, why, and when."""

    __tablename__ = "member_state"

    member: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str] = mapped_column(String(300), default="")
    changed_at: Mapped[datetime] = mapped_column(DateTime)


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _state(row: MemberStateRow) -> MemberState:
    changed = row.changed_at
    return MemberState(
        member=row.member,
        enabled=bool(row.enabled),
        reason=row.reason,
        changed_at=changed if changed is None or changed.tzinfo else changed.replace(tzinfo=UTC),
    )


class SqliteMemberStateRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def all(self) -> list[MemberState]:
        with self._sessions() as session:
            return [_state(row) for row in session.scalars(select(MemberStateRow))]

    def save(self, state: MemberState) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(MemberStateRow, state.member)
            if row is None:
                row = MemberStateRow(member=state.member)
                session.add(row)
            row.enabled = state.enabled
            row.reason = state.reason[:300]
            row.changed_at = _naive(state.changed_at or datetime.now(UTC))
