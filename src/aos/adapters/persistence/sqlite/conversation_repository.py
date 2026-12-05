"""The owner's conversation in SQLite."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import ConversationMessageRow, ConversationSummaryRow
from aos.domain.team.conversation import Message, Summary

Row = ConversationMessageRow


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _message(row: Row) -> Message:
    return Message(
        id=row.id,
        member=row.member,
        speaker=row.speaker,
        text=row.text,
        at=row.created_at.replace(tzinfo=UTC),
        channel=row.channel,
        project=row.project,
        job_id=row.job_id or "",
        archived=bool(row.archived),
        kind=row.kind or "text",
        payload=dict(row.payload) if row.payload else None,
    )


class SqliteConversationRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def add(self, message: Message) -> Message:
        with self._sessions() as session, session.begin():
            row = Row(
                member=message.member,
                speaker=message.speaker,
                text=message.text,
                created_at=_naive(message.at),
                channel=message.channel,
                project=message.project,
                job_id=message.job_id or None,
                archived=False,
                kind=message.kind,
                payload=message.payload,
            )
            session.add(row)
            session.flush()
            return _message(row)

    def active(self, member: str, limit: int) -> list[Message]:
        query = (
            select(Row)
            .where(Row.member == member, Row.archived.is_(False))
            .order_by(Row.id.desc())
            .limit(limit)
        )
        with self._sessions() as session:
            return [_message(r) for r in reversed(session.scalars(query).all())]

    def page(self, member: str, before: int | None, limit: int) -> tuple[list[Message], bool]:
        query = select(Row).where(Row.member == member)
        if before is None:
            query = query.where(Row.archived.is_(False))
        else:
            query = query.where(Row.id < before)
        with self._sessions() as session:
            rows = list(reversed(session.scalars(query.order_by(Row.id.desc()).limit(limit)).all()))
            edge = rows[0].id if rows else (before or self._top(session, member) + 1)
            older = session.scalar(
                select(func.count()).select_from(Row).where(Row.member == member, Row.id < edge)
            )
            return [_message(r) for r in rows], bool(older)

    @staticmethod
    def _top(session: Session, member: str) -> int:
        return int(session.scalar(select(func.max(Row.id)).where(Row.member == member)) or 0)

    def last(self, member: str) -> Message | None:
        query = select(Row).where(Row.member == member).order_by(Row.id.desc()).limit(1)
        with self._sessions() as session:
            row = session.scalars(query).first()
            return _message(row) if row else None

    def for_job(self, job_id: str) -> Message | None:
        query = (
            select(Row)
            .where(Row.job_id == job_id, Row.speaker == "owner")
            .order_by(Row.id)
            .limit(1)
        )
        with self._sessions() as session:
            row = session.scalars(query).first()
            return _message(row) if row else None

    def get(self, message_id: int) -> Message | None:
        with self._sessions() as session:
            row = session.get(Row, message_id)
            return _message(row) if row else None

    def reply_of_job(self, job_id: str) -> Message | None:
        """The newest assistant message that answered this job."""
        query = (
            select(Row)
            .where(Row.job_id == job_id, Row.speaker == "assistant")
            .order_by(Row.id.desc())
            .limit(1)
        )
        with self._sessions() as session:
            row = session.scalars(query).first()
            return _message(row) if row else None

    def replies(self, limit: int) -> list[Message]:
        """The newest assistant answers to jobs, across every thread, newest first."""
        query = (
            select(Row)
            .where(Row.speaker == "assistant", Row.job_id.is_not(None), Row.kind == "text")
            .order_by(Row.id.desc())
            .limit(limit)
        )
        with self._sessions() as session:
            return [_message(r) for r in session.scalars(query).all()]

    def top_id(self, member: str) -> int:
        with self._sessions() as session:
            return self._top(session, member)

    def archive(self, member: str) -> int:
        with self._sessions() as session, session.begin():
            done = session.execute(
                update(Row)
                .where(Row.member == member, Row.archived.is_(False))
                .values(archived=True)
            )
            return int(getattr(done, "rowcount", 0) or 0)

    def between(self, member: str, after: int, limit: int) -> list[Message]:
        query = (
            select(Row)
            .where(Row.member == member, Row.id > after, Row.archived.is_(False))
            .order_by(Row.id)
            .limit(limit)
        )
        with self._sessions() as session:
            return [_message(r) for r in session.scalars(query).all()]

    def summary(self, member: str) -> Summary:
        with self._sessions() as session:
            row = session.get(ConversationSummaryRow, member)
            return Summary(member, row.text, row.upto_id) if row else Summary(member)

    def set_summary(self, summary: Summary) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(ConversationSummaryRow, summary.member)
            now = _naive(datetime.now(UTC))
            if row is None:
                session.add(
                    ConversationSummaryRow(
                        member=summary.member,
                        text=summary.text,
                        upto_id=summary.upto_id,
                        updated_at=now,
                    )
                )
            else:
                row.text, row.upto_id, row.updated_at = summary.text, summary.upto_id, now
