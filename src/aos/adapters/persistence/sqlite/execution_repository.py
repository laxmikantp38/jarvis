from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import ActionRow, ApprovalRow
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import Channel, Outcome, Request
from aos.domain.execution.permission import Level

# Results that actually changed something. A refusal never ran, so it must not
# block a later genuine attempt at the same work.
_TOOK_EFFECT = {Result.SUCCEEDED.value, Result.PARTIAL.value}


def _utc(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _joined(values: tuple[str, ...]) -> str:
    return "\n".join(values)


def _split(value: str) -> tuple[str, ...]:
    return tuple(line for line in value.split("\n") if line)


class SqliteApprovalRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def save(self, request: Request) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(ApprovalRow, request.id)
            if row is None:
                row = ApprovalRow(id=request.id)
                session.add(row)
            row.tool = request.tool
            row.level = int(request.level)
            row.action = request.action
            row.target = request.target
            row.consequences = request.consequences
            row.requested_at = request.requested_at
            row.fingerprint = request.fingerprint
            row.outcome = request.outcome.value
            row.decided_at = request.decided_at
            row.decided_by = request.decided_by.value if request.decided_by else None
            row.chosen = json.dumps(dict(request.chosen)) if request.chosen else ""

    def get(self, request_id: str) -> Request | None:
        with self._sessions() as session:
            row = session.get(ApprovalRow, request_id)
            return _to_request(row) if row else None

    def pending(self) -> list[Request]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ApprovalRow)
                .where(ApprovalRow.outcome == Outcome.PENDING.value)
                .order_by(ApprovalRow.requested_at)
            ).all()
            return [_to_request(row) for row in rows]

    def by_fingerprint(self, fingerprint: str) -> list[Request]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ApprovalRow).where(ApprovalRow.fingerprint == fingerprint)
            ).all()
            return [_to_request(row) for row in rows]

    def recent(self, limit: int) -> list[Request]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ApprovalRow).order_by(ApprovalRow.requested_at.desc()).limit(limit)
            ).all()
            return [_to_request(row) for row in rows]


class SqliteActionLog:
    """Append-only, and the database enforces it rather than this class."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def append(self, action: Action) -> None:
        with self._sessions() as session, session.begin():
            session.add(
                ActionRow(
                    id=action.id,
                    tool=action.tool,
                    level=int(action.level),
                    inputs=json.dumps(action.inputs),
                    outputs=json.dumps(action.outputs),
                    started_at=action.started_at,
                    finished_at=action.finished_at,
                    result=action.result.value,
                    fingerprint=action.fingerprint,
                    approved_by=action.approved_by.value if action.approved_by else None,
                    approval_id=action.approval_id,
                    landed=_joined(action.landed),
                    not_landed=_joined(action.not_landed),
                    error=action.error,
                    stage=action.stage,
                    contained=_joined(action.contained),
                )
            )

    def recent(self, limit: int = 50) -> list[Action]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ActionRow).order_by(ActionRow.finished_at.desc()).limit(limit)
            ).all()
            return [_to_action(row) for row in rows]

    def completed_fingerprints(self) -> set[str]:
        with self._sessions() as session:
            return set(
                session.scalars(
                    select(ActionRow.fingerprint).where(ActionRow.result.in_(_TOOK_EFFECT))
                ).all()
            )


def _to_request(row: ApprovalRow) -> Request:
    requested_at = _utc(row.requested_at)
    assert requested_at is not None  # noqa: S101 - the column is not nullable
    return Request(
        id=row.id,
        tool=row.tool,
        level=Level(row.level),
        action=row.action,
        target=row.target,
        consequences=row.consequences,
        requested_at=requested_at,
        fingerprint=row.fingerprint,
        outcome=Outcome(row.outcome),
        decided_at=_utc(row.decided_at),
        decided_by=Channel(row.decided_by) if row.decided_by else None,
        chosen=_chosen(row.chosen),
    )


def _chosen(text: str | None) -> tuple[tuple[str, str], ...]:
    """What he fixed when deciding, stored as a JSON object; anything unreadable is nothing."""
    if not text:
        return ()
    try:
        found = json.loads(text)
    except ValueError:
        return ()
    if not isinstance(found, dict):
        return ()
    return tuple((str(k), str(v)) for k, v in found.items())


def _to_action(row: ActionRow) -> Action:
    started, finished = _utc(row.started_at), _utc(row.finished_at)
    assert started is not None and finished is not None  # noqa: S101 - not nullable
    return Action(
        id=row.id,
        tool=row.tool,
        level=Level(row.level),
        inputs=json.loads(row.inputs),
        started_at=started,
        finished_at=finished,
        result=Result(row.result),
        fingerprint=row.fingerprint,
        approved_by=Channel(row.approved_by) if row.approved_by else None,
        approval_id=row.approval_id,
        outputs=json.loads(row.outputs),
        landed=_split(row.landed),
        not_landed=_split(row.not_landed),
        error=row.error,
        stage=row.stage,
        contained=_split(row.contained),
    )
