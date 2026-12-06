"""Monthly AI budgets in SQLite, kept beside `models.py`; the spend comes from `model_usage`."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    DateTime,
    Float,
    Integer,
    String,
    UniqueConstraint,
    delete,
    func,
    select,
    update,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from aos.adapters.persistence.sqlite.models import Base, ModelUsageRow, TeamJobRow
from aos.domain.ai.budget import DEFAULT_ALERT_PCT, Budget, Scope, SpendRow


class BudgetRow(Base):
    """One monthly limit in USD on one scope, and how far this month's notices have gone."""

    __tablename__ = "budget"
    __table_args__ = (UniqueConstraint("scope", "key", name="uq_budget_scope_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(16))
    key: Mapped[str] = mapped_column(String(180), default="")
    limit_usd: Mapped[float] = mapped_column(Float)
    alert_pct: Mapped[int] = mapped_column(Integer, default=DEFAULT_ALERT_PCT)
    alerted_month: Mapped[str] = mapped_column(String(7), default="")
    alerted_level: Mapped[str] = mapped_column(String(8), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime)


def _budget(row: BudgetRow) -> Budget:
    return Budget(
        scope=Scope(row.scope),
        key=row.key,
        limit_usd=row.limit_usd,
        alert_pct=row.alert_pct,
        id=row.id,
        alerted_month=row.alerted_month,
        alerted_level=row.alerted_level,
    )


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


class SqliteBudgetRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def all(self) -> list[Budget]:
        with self._sessions() as session:
            rows = session.scalars(select(BudgetRow).order_by(BudgetRow.id)).all()
            return [_budget(r) for r in rows]

    def save(self, budget: Budget) -> Budget:
        with self._sessions() as session, session.begin():
            row = session.scalars(
                select(BudgetRow).where(
                    BudgetRow.scope == budget.scope.value, BudgetRow.key == budget.key
                )
            ).first()
            if row is None:
                row = BudgetRow(
                    scope=budget.scope.value,
                    key=budget.key,
                    alerted_month="",
                    alerted_level="",
                    created_at=datetime.now(UTC).replace(tzinfo=None),
                )
                session.add(row)
            row.limit_usd = budget.limit_usd
            row.alert_pct = budget.alert_pct
            session.flush()
            return _budget(row)

    def delete(self, budget_id: int) -> bool:
        with self._sessions() as session, session.begin():
            result = session.execute(delete(BudgetRow).where(BudgetRow.id == budget_id))
            return bool(getattr(result, "rowcount", 0))

    def mark_alerted(self, budget_id: int, month: str, level: str) -> None:
        with self._sessions() as session, session.begin():
            session.execute(
                update(BudgetRow)
                .where(BudgetRow.id == budget_id)
                .values(alerted_month=month, alerted_level=level)
            )

    def spend_since(self, since: datetime) -> list[SpendRow]:
        usage, job = ModelUsageRow, TeamJobRow
        workspace = func.coalesce(job.project, "").label("workspace")
        with self._sessions() as session:
            rows = session.execute(
                select(
                    usage.provider_id,
                    usage.model_id,
                    usage.member,
                    workspace,
                    func.sum(usage.cost_usd),
                )
                .outerjoin(job, job.id == usage.job_id)
                .where(usage.at >= _naive(since), usage.cost_usd > 0)
                .group_by(usage.provider_id, usage.model_id, usage.member, workspace)
            ).all()
            return [
                SpendRow(str(p), str(m), str(who), str(w or ""), float(cost or 0.0))
                for p, m, who, w, cost in rows
            ]
