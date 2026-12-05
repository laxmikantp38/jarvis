"""Handled inbound messages in SQLite."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import InboundMessageRow as Row


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


class SqliteInboundRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def seen_or_record(self, channel: str, external_id: str, at: datetime) -> bool:
        try:
            with self._sessions() as session, session.begin():
                if session.get(Row, (channel, external_id)) is not None:
                    return True
                session.add(Row(channel=channel, external_id=external_id, received_at=_naive(at)))
        except IntegrityError:  # a racing twin won the key: it handles the message
            return True
        return False

    def prune(self, before: datetime) -> int:
        with self._sessions() as session, session.begin():
            result = session.execute(delete(Row).where(Row.received_at < _naive(before)))
            return int(getattr(result, "rowcount", 0) or 0)
