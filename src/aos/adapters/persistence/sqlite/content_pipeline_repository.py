from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import (
    ContentCopyRow,
    ContentItemRow,
    ContentPerformanceRow,
)
from aos.domain.content.item import (
    ContentItem,
    Copy,
    Format,
    Performance,
    Platform,
    Stage,
)

LIST_SEPARATOR = ","


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _split(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(LIST_SEPARATOR) if part.strip())


class SqliteContentRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def save(self, item: ContentItem) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(ContentItemRow, item.id) or ContentItemRow(id=item.id)
            row.idea = item.idea
            row.created_at = item.created_at
            row.stage = item.stage.value
            row.content_format = item.content_format.value
            row.concept = item.concept
            row.footage_ref = item.footage_ref
            row.thumbnail_idea = item.thumbnail_idea
            row.publish_on = item.publish_on
            row.platforms = LIST_SEPARATOR.join(p.value for p in item.platforms)
            row.learnings = item.learnings
            session.merge(row)

            for written in item.copy:
                session.merge(
                    ContentCopyRow(
                        item_id=item.id,
                        platform=written.platform.value,
                        title=written.title,
                        hook=written.hook,
                        description=written.description,
                        tags=LIST_SEPARATOR.join(written.tags),
                        caption=written.caption,
                    )
                )

    def get(self, item_id: str) -> ContentItem | None:
        with self._sessions() as session:
            row = session.get(ContentItemRow, item_id)
            if row is None:
                return None
            return _to_item(row, self._copy_for(session, item_id))

    def all(self) -> list[ContentItem]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ContentItemRow).order_by(ContentItemRow.created_at.desc())
            ).all()
            return [_to_item(row, self._copy_for(session, row.id)) for row in rows]

    def record(self, reading: Performance) -> None:
        with self._sessions() as session, session.begin():
            session.merge(
                ContentPerformanceRow(
                    item_id=reading.item_id,
                    platform=reading.platform.value,
                    measured_on=reading.measured_on,
                    views=reading.views,
                    watch_seconds=reading.watch_seconds,
                    likes=reading.likes,
                    comments=reading.comments,
                    shares=reading.shares,
                    saves=reading.saves,
                    followers_gained=reading.followers_gained,
                    revenue_paise=reading.revenue_paise,
                )
            )

    def readings(self) -> list[Performance]:
        with self._sessions() as session:
            rows = session.scalars(select(ContentPerformanceRow)).all()
            return [
                Performance(
                    item_id=row.item_id,
                    platform=Platform(row.platform),
                    measured_on=row.measured_on,
                    views=row.views,
                    watch_seconds=row.watch_seconds,
                    likes=row.likes,
                    comments=row.comments,
                    shares=row.shares,
                    saves=row.saves,
                    followers_gained=row.followers_gained,
                    revenue_paise=row.revenue_paise,
                )
                for row in rows
            ]

    def _copy_for(self, session: Session, item_id: str) -> tuple[Copy, ...]:
        rows = session.scalars(
            select(ContentCopyRow).where(ContentCopyRow.item_id == item_id)
        ).all()
        return tuple(
            Copy(
                platform=Platform(row.platform),
                title=row.title,
                hook=row.hook,
                description=row.description,
                tags=_split(row.tags),
                caption=row.caption,
            )
            for row in rows
        )


def _to_item(row: ContentItemRow, copy: tuple[Copy, ...]) -> ContentItem:
    return ContentItem(
        id=row.id,
        idea=row.idea,
        created_at=_utc(row.created_at),
        stage=Stage(row.stage),
        content_format=Format(row.content_format),
        concept=row.concept,
        footage_ref=row.footage_ref,
        thumbnail_idea=row.thumbnail_idea,
        publish_on=row.publish_on,
        platforms=tuple(Platform(p) for p in _split(row.platforms)),
        copy=copy,
        learnings=row.learnings,
    )
