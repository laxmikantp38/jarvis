"""Post numbers in SQLite, kept beside `models.py`. Metrics are JSON; a missing one is null."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Integer, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from aos.adapters.persistence.sqlite.models import Base
from aos.domain.marketing.insight import SocialInsight


class SocialInsightRow(Base):
    """One reading of one publication's numbers."""

    __tablename__ = "social_insight"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    publication_id: Mapped[str] = mapped_column(String(16), index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime)
    stage: Mapped[str] = mapped_column(String(8))
    metrics: Mapped[dict[str, object]] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(String(300), default="")


def _numbers(raw: object) -> dict[str, int | None]:
    if not isinstance(raw, dict):
        return {}
    found: dict[str, int | None] = {}
    for name, value in raw.items():
        found[str(name)] = value if isinstance(value, int) and not isinstance(value, bool) else None
    return found


def _insight(row: SocialInsightRow) -> SocialInsight:
    fetched = row.fetched_at
    return SocialInsight(
        id=row.id,
        publication_id=row.publication_id,
        stage=row.stage,
        fetched_at=fetched if fetched.tzinfo else fetched.replace(tzinfo=UTC),
        metrics=_numbers(row.metrics),
        reason=row.reason,
    )


class SqliteSocialInsightRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def add(self, insight: SocialInsight) -> None:
        moment = insight.fetched_at
        with self._sessions() as session, session.begin():
            session.add(
                SocialInsightRow(
                    publication_id=insight.publication_id[:16],
                    fetched_at=moment.astimezone(UTC).replace(tzinfo=None)
                    if moment.tzinfo
                    else moment,
                    stage=insight.stage[:8],
                    metrics=dict(insight.metrics),
                    reason=insight.reason[:300],
                )
            )

    def for_publications(self, ids: list[str]) -> list[SocialInsight]:
        if not ids:
            return []
        with self._sessions() as session:
            rows = session.scalars(
                select(SocialInsightRow)
                .where(SocialInsightRow.publication_id.in_(ids))
                .order_by(SocialInsightRow.fetched_at, SocialInsightRow.id)
            ).all()
            return [_insight(r) for r in rows]
