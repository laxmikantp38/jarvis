"""Publications in SQLite, kept beside `models.py`. The claim is one conditional UPDATE or an
INSERT against a unique key, so two callers racing for the same post cannot both win."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, Integer, String, UniqueConstraint, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from aos.adapters.persistence.sqlite.models import Base
from aos.domain.marketing.publication import Publication, PublicationStatus

_RETRYABLE = (PublicationStatus.PENDING.value, PublicationStatus.FAILED.value)


class PublicationRow(Base):
    """One post to one platform. Never holds a token."""

    __tablename__ = "social_publication"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_social_publication_key"),)

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    asset_id: Mapped[str] = mapped_column(String(64))
    content_version: Mapped[str] = mapped_column(String(64))
    platform: Mapped[str] = mapped_column(String(16))
    idempotency_key: Mapped[str] = mapped_column(String(160))
    mode: Mapped[str] = mapped_column(String(8), default="test")
    status: Mapped[str] = mapped_column(String(12), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    platform_post_id: Mapped[str] = mapped_column(String(120), default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    error: Mapped[str] = mapped_column(String(500), default="")
    approved_by: Mapped[str] = mapped_column(String(32), default="")
    approval_id: Mapped[str] = mapped_column(String(32), default="")
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


def _naive(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _publication(row: PublicationRow) -> Publication:
    return Publication(
        id=row.id,
        asset_id=row.asset_id,
        content_version=row.content_version,
        platform=row.platform,
        mode=row.mode,
        created_at=_aware(row.created_at) or datetime.now(UTC),
        updated_at=_aware(row.updated_at) or datetime.now(UTC),
        status=PublicationStatus(row.status),
        attempts=row.attempts,
        platform_post_id=row.platform_post_id,
        url=row.url,
        error=row.error,
        approved_by=row.approved_by,
        approval_id=row.approval_id,
        scheduled_for=_aware(row.scheduled_for),
        published_at=_aware(row.published_at),
    )


def _fill(row: PublicationRow, p: Publication) -> None:
    row.asset_id = p.asset_id
    row.content_version = p.content_version
    row.platform = p.platform
    row.idempotency_key = p.key
    row.mode = p.mode
    row.status = p.status.value
    row.attempts = p.attempts
    row.platform_post_id = p.platform_post_id[:120]
    row.url = p.url[:500]
    row.error = p.error[:500]
    row.approved_by = p.approved_by[:32]
    row.approval_id = p.approval_id[:32]
    row.scheduled_for = _naive(p.scheduled_for)
    row.published_at = _naive(p.published_at)
    row.created_at = _naive(p.created_at) or datetime.now(UTC).replace(tzinfo=None)
    row.updated_at = _naive(p.updated_at) or datetime.now(UTC).replace(tzinfo=None)


class SqlitePublicationRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def get(self, key: str) -> Publication | None:
        with self._sessions() as session:
            row = session.scalars(
                select(PublicationRow).where(PublicationRow.idempotency_key == key)
            ).first()
            return _publication(row) if row else None

    def claim(self, publication: Publication) -> Publication | None:
        if self._insert(publication, PublicationStatus.IN_FLIGHT):
            return self.get(publication.key)
        values: dict[str, object] = {
            "status": PublicationStatus.IN_FLIGHT.value,
            "attempts": PublicationRow.attempts + 1,
            "mode": publication.mode,
            "error": "",
            "updated_at": _naive(publication.updated_at),
        }
        if publication.approval_id:
            values["approval_id"] = publication.approval_id[:32]
            values["approved_by"] = publication.approved_by[:32]
        with self._sessions() as session, session.begin():
            moved = session.execute(
                update(PublicationRow)
                .where(
                    PublicationRow.idempotency_key == publication.key,
                    PublicationRow.status.in_(_RETRYABLE),
                )
                .values(**values)
            )
            won = bool(getattr(moved, "rowcount", 0))
        return self.get(publication.key) if won else None

    def add_pending(self, publication: Publication) -> Publication | None:
        if self._insert(publication, PublicationStatus.PENDING):
            return self.get(publication.key)
        return None

    def save(self, publication: Publication) -> None:
        with self._sessions() as session, session.begin():
            row = session.scalars(
                select(PublicationRow).where(PublicationRow.idempotency_key == publication.key)
            ).first()
            if row is None:
                row = PublicationRow(id=publication.id)
                session.add(row)
            _fill(row, publication)

    def for_asset(self, asset_id: str) -> list[Publication]:
        return self._where(PublicationRow.asset_id == asset_id)

    def in_flight_since(self, before: datetime) -> list[Publication]:
        return self._where(
            PublicationRow.status == PublicationStatus.IN_FLIGHT.value,
            PublicationRow.updated_at < _naive(before),
        )

    def due(self, now: datetime) -> list[Publication]:
        return self._where(
            PublicationRow.status == PublicationStatus.PENDING.value,
            PublicationRow.scheduled_for.is_not(None),
            PublicationRow.scheduled_for <= _naive(now),
        )

    def recent(self, limit: int = 50) -> list[Publication]:
        with self._sessions() as session:
            rows = session.scalars(
                select(PublicationRow).order_by(PublicationRow.created_at.desc()).limit(limit)
            ).all()
            return [_publication(r) for r in rows]

    def _where(self, *conditions: object) -> list[Publication]:
        with self._sessions() as session:
            rows = session.scalars(
                select(PublicationRow).where(*conditions).order_by(PublicationRow.created_at)  # type: ignore[arg-type]
            ).all()
            return [_publication(r) for r in rows]

    def _insert(self, publication: Publication, status: PublicationStatus) -> bool:
        row = PublicationRow(id=publication.id)
        _fill(row, publication)
        row.status = status.value
        row.attempts = 1 if status is PublicationStatus.IN_FLIGHT else 0
        try:
            with self._sessions() as session, session.begin():
                session.add(row)
        except IntegrityError:
            return False
        return True
