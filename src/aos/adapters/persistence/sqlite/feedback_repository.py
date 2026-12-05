"""The owner's ratings of replies in SQLite."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.feedback_models import ReplyFeedbackRow as Row
from aos.domain.team.feedback import Feedback


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _feedback(row: Row) -> Feedback:
    return Feedback(
        id=row.id,
        member=row.member,
        rating=row.rating,
        created_at=row.created_at.replace(tzinfo=UTC),
        project=row.project or "",
        job_id=row.job_id or "",
        conversation_message_id=row.conversation_message_id,
        reason=row.reason or "",
        request_excerpt=row.request_excerpt or "",
        reply_excerpt=row.reply_excerpt or "",
    )


class SqliteFeedbackRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def add(self, feedback: Feedback) -> Feedback:
        with self._sessions() as session, session.begin():
            row = Row(
                member=feedback.member,
                project=feedback.project,
                job_id=feedback.job_id,
                conversation_message_id=feedback.conversation_message_id,
                rating=feedback.rating,
                reason=feedback.reason,
                request_excerpt=feedback.request_excerpt,
                reply_excerpt=feedback.reply_excerpt,
                created_at=_naive(feedback.created_at),
            )
            session.add(row)
            session.flush()
            return _feedback(row)

    def get(self, feedback_id: int) -> Feedback | None:
        with self._sessions() as session:
            row = session.get(Row, feedback_id)
            return _feedback(row) if row else None

    def find(self, *, job_id: str = "", message_id: int | None = None) -> Feedback | None:
        same = []
        if message_id is not None:
            same.append(Row.conversation_message_id == message_id)
        if job_id:
            same.append(Row.job_id == job_id)
        if not same:
            return None
        query = select(Row).where(or_(*same)).order_by(Row.id.desc()).limit(1)
        with self._sessions() as session:
            row = session.scalars(query).first()
            return _feedback(row) if row else None

    def update(self, feedback: Feedback) -> Feedback:
        with self._sessions() as session, session.begin():
            row = session.get(Row, feedback.id)
            if row is None:
                msg = f"there is no rating {feedback.id}"
                raise LookupError(msg)
            row.rating = feedback.rating
            row.reason = feedback.reason
            row.created_at = _naive(feedback.created_at)
            if feedback.conversation_message_id is not None:
                row.conversation_message_id = feedback.conversation_message_id
            session.flush()
            return _feedback(row)

    def since(self, start: datetime) -> list[Feedback]:
        query = select(Row).where(Row.created_at >= _naive(start)).order_by(Row.id.desc())
        with self._sessions() as session:
            return [_feedback(r) for r in session.scalars(query).all()]
