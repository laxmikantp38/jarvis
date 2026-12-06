"""Escalations of important items in SQLite: one row per item, kept beside `models.py`."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Integer, String, delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from aos.adapters.persistence.sqlite.models import Base
from aos.app.notification.escalation import Escalation


class EscalationRow(Base):
    """Where one important item stands: steps done, when the next is due, why it stopped."""

    __tablename__ = "escalation"

    item_kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    step: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    stopped_reason: Mapped[str] = mapped_column(String(32), default="", index=True)
    critical: Mapped[bool] = mapped_column(Boolean, default=False)


def _naive(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _utc(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _escalation(row: EscalationRow) -> Escalation:
    return Escalation(
        item_kind=row.item_kind,
        item_id=row.item_id,
        started_at=_utc(row.started_at) or datetime.now(UTC),
        step=row.step,
        next_at=_utc(row.next_at),
        stopped_reason=row.stopped_reason,
        critical=bool(row.critical),
    )


class SqliteEscalationRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def get(self, item_kind: str, item_id: str) -> Escalation | None:
        with self._sessions() as session:
            row = session.get(EscalationRow, (item_kind, item_id))
            return _escalation(row) if row else None

    def save(self, escalation: Escalation) -> None:
        with self._sessions() as session, session.begin():
            key = (escalation.item_kind, escalation.item_id)
            row = session.get(EscalationRow, key)
            if row is None:
                row = EscalationRow(item_kind=escalation.item_kind, item_id=escalation.item_id)
                session.add(row)
            row.step = escalation.step
            row.next_at = _naive(escalation.next_at)
            row.started_at = _naive(escalation.started_at)  # type: ignore[assignment]
            row.stopped_reason = escalation.stopped_reason
            row.critical = escalation.critical

    def active(self) -> list[Escalation]:
        with self._sessions() as session:
            rows = session.scalars(
                select(EscalationRow)
                .where(EscalationRow.stopped_reason == "")
                .order_by(EscalationRow.started_at)
            )
            return [_escalation(row) for row in rows]

    def prune(self, before: datetime) -> int:
        with self._sessions() as session, session.begin():
            result = session.execute(
                delete(EscalationRow).where(
                    EscalationRow.stopped_reason != "",
                    EscalationRow.started_at < _naive(before),
                )
            )
            return int(getattr(result, "rowcount", 0) or 0)
