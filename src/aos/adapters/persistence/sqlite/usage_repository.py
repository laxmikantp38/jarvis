"""The model usage ledger in SQLite."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import ModelUsageRow
from aos.domain.ai.usage import Attempt, ModelHealth, Outcome, Totals, UsageLine

Row = ModelUsageRow


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _attempt(row: Row) -> Attempt:
    return Attempt(
        at=_aware(row.at),
        member=row.member,
        job_id=row.job_id,
        provider_id=row.provider_id,
        model_id=row.model_id,
        outcome=Outcome(row.outcome),
        error=row.error,
        latency_ms=row.latency_ms,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cost_usd=row.cost_usd,
        priced=row.priced,
        fallback_from=row.fallback_from,
    )


class SqliteUsageRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def record(self, attempt: Attempt) -> None:
        with self._sessions() as session, session.begin():
            session.add(
                Row(
                    at=_naive(attempt.at),
                    member=attempt.member,
                    job_id=attempt.job_id,
                    provider_id=attempt.provider_id,
                    model_id=attempt.model_id,
                    outcome=attempt.outcome.value,
                    error=attempt.error[:240],
                    latency_ms=attempt.latency_ms,
                    input_tokens=attempt.input_tokens,
                    output_tokens=attempt.output_tokens,
                    cost_usd=attempt.cost_usd,
                    priced=attempt.priced,
                    fallback_from=attempt.fallback_from,
                )
            )

    def totals(self, since: datetime) -> Totals:
        with self._sessions() as session:
            calls, tokens, cost = session.execute(
                select(
                    func.count(Row.id),
                    func.coalesce(func.sum(Row.input_tokens + Row.output_tokens), 0),
                    func.coalesce(func.sum(Row.cost_usd), 0.0),
                ).where(Row.at >= _naive(since))
            ).one()
            return Totals(int(calls), int(tokens), float(cost))

    def today_by_member(self, since: datetime) -> list[UsageLine]:
        return self._grouped(since, Row.member)

    def today_by_model(self, since: datetime) -> list[UsageLine]:
        return self._grouped(since, Row.provider_id + ":" + Row.model_id)

    def _grouped(self, since: datetime, key: object) -> list[UsageLine]:
        label = key.label("k")  # type: ignore[attr-defined]
        with self._sessions() as session:
            rows = session.execute(
                select(
                    label,
                    func.count(Row.id),
                    func.coalesce(func.sum(Row.input_tokens), 0),
                    func.coalesce(func.sum(Row.output_tokens), 0),
                    func.coalesce(func.sum(Row.cost_usd), 0.0),
                )
                .where(Row.at >= _naive(since))
                .group_by(label)
                .order_by(func.sum(Row.cost_usd).desc(), label)
            ).all()
            return [UsageLine(str(k), int(c), int(i), int(o), float(x)) for k, c, i, o, x in rows]

    def recent(self, limit: int) -> list[Attempt]:
        with self._sessions() as session:
            rows = session.scalars(select(Row).order_by(Row.id.desc()).limit(limit)).all()
            return [_attempt(r) for r in rows]

    def attempts_since(self, since: datetime, limit: int = 50_000) -> list[Attempt]:
        with self._sessions() as session:
            rows = session.scalars(
                select(Row).where(Row.at >= _naive(since)).order_by(Row.id.desc()).limit(limit)
            ).all()
            return [_attempt(r) for r in rows]

    def health(self, now: datetime) -> dict[str, ModelHealth]:
        hour_ago = _naive(now - timedelta(hours=1))
        ref = (Row.provider_id + ":" + Row.model_id).label("ref")
        with self._sessions() as session:
            stats = session.execute(
                select(
                    ref,
                    func.max(case((Row.outcome != Outcome.SKIPPED.value, Row.id))),
                    func.max(case((Row.outcome == Outcome.OK.value, Row.id))),
                    func.sum(
                        case(
                            (
                                (Row.at >= hour_ago)
                                & Row.outcome.in_((Outcome.FAILED.value, Outcome.TIMEOUT.value)),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    func.sum(
                        case(
                            (
                                (Row.at >= hour_ago) & (Row.outcome == Outcome.SKIPPED.value),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                ).group_by(ref)
            ).all()
            ids = {i for _, last, ok, _, _ in stats for i in (last, ok) if i is not None}
            by_id = {r.id: r for r in session.scalars(select(Row).where(Row.id.in_(ids))).all()}
            found: dict[str, ModelHealth] = {}
            for name, last, ok, failures, skipped in stats:
                latest, good = by_id.get(last), by_id.get(ok)
                found[str(name)] = ModelHealth(
                    ref=str(name),
                    last_outcome=latest.outcome if latest else "",
                    last_at=_aware(latest.at) if latest else None,
                    last_ok_at=_aware(good.at) if good else None,
                    failures_last_hour=int(failures or 0),
                    skipped_last_hour=int(skipped or 0),
                )
            return found

    def prune(self, before: datetime) -> int:
        with self._sessions() as session, session.begin():
            result = session.execute(delete(Row).where(Row.at < _naive(before)))
            return int(getattr(result, "rowcount", 0) or 0)
