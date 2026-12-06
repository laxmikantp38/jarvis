"""The owner's automations and their runs in SQLite, kept beside `models.py`.

SQLite has no timezone-aware column: instants are stored as naive UTC and UTC is attached on
the way out, so a naive datetime never escapes this module. Runs carry the automation id as a
plain column; deleting an automation deletes its runs here.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, Time, delete, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from aos.adapters.persistence.sqlite.models import Base
from aos.domain.scheduling.automation import Automation, Fire, Notify, Outcome, Run
from aos.domain.scheduling.recurrence import Recurrence

RUNS_KEPT = 200
"""Runs kept per automation; older ones are dropped as new ones arrive."""


class AutomationRow(Base):
    __tablename__ = "automation"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    member: Mapped[str] = mapped_column(String(32))
    workspace: Mapped[str] = mapped_column(String(64), default="")
    instructions: Mapped[str] = mapped_column(Text)
    at: Mapped[time] = mapped_column(Time)
    days: Mapped[str] = mapped_column(String(16))
    """Weekday numbers as a sorted comma-separated list, e.g. "0,1,2,3,4"."""
    on_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    month_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    notify: Mapped[str] = mapped_column(String(8), default="finish")
    catch_up: Mapped[bool] = mapped_column(Boolean, default=False)
    catch_up_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    next_due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class AutomationRunRow(Base):
    __tablename__ = "automation_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    automation_id: Mapped[str] = mapped_column(String(32), index=True)
    fired_at: Mapped[datetime] = mapped_column(DateTime)
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    trigger: Mapped[str] = mapped_column(String(16), default="schedule")
    job_id: Mapped[str] = mapped_column(String(32), default="")
    outcome: Mapped[str] = mapped_column(String(24))
    error: Mapped[str] = mapped_column(String(500), default="")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


def _naive(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _enum[E: (Notify, Outcome, Fire)](kind: type[E], value: str, default: E) -> E:
    """The stored word as its enum; a row written by something newer falls back, never crashes."""
    try:
        return kind(value)
    except ValueError:
        return default


def _automation(row: AutomationRow) -> Automation:
    return Automation(
        id=row.id,
        name=row.name,
        member=row.member,
        workspace=row.workspace or "",
        instructions=row.instructions,
        recurrence=Recurrence(
            at=row.at,
            days=frozenset(int(d) for d in row.days.split(",") if d),
            on=row.on_date,
            month_day=row.month_day,
        ),
        enabled=row.enabled,
        notify=_enum(Notify, row.notify, Notify.FINISH),
        catch_up=row.catch_up,
        catch_up_pending=row.catch_up_pending,
        next_due_at=_aware(row.next_due_at),
        created_at=_aware(row.created_at),
    )


def _apply(row: AutomationRow, automation: Automation) -> None:
    rule = automation.recurrence
    row.name = automation.name
    row.member = automation.member
    row.workspace = automation.workspace
    row.instructions = automation.instructions
    row.at = rule.at
    row.days = ",".join(str(d) for d in sorted(rule.days))
    row.on_date = rule.on
    row.month_day = rule.month_day
    row.enabled = automation.enabled
    row.notify = automation.notify.value
    row.catch_up = automation.catch_up
    row.catch_up_pending = automation.catch_up_pending
    row.next_due_at = _naive(automation.next_due_at)


def _new_row(automation: Automation) -> AutomationRow:
    created = _naive(automation.created_at) or datetime.now(UTC).replace(tzinfo=None)
    return AutomationRow(id=automation.id, created_at=created)


def _run(row: AutomationRunRow) -> Run:
    return Run(
        id=row.id,
        automation_id=row.automation_id,
        fired_at=_aware(row.fired_at) or datetime.now(UTC),
        due_at=_aware(row.due_at),
        trigger=_enum(Fire, row.trigger, Fire.SCHEDULE),
        job_id=row.job_id or "",
        outcome=_enum(Outcome, row.outcome, Outcome.ERROR),
        error=row.error or "",
        finished_at=_aware(row.finished_at),
    )


def _apply_run(row: AutomationRunRow, run: Run) -> None:
    row.automation_id = run.automation_id
    row.fired_at = _naive(run.fired_at)  # type: ignore[assignment]
    row.due_at = _naive(run.due_at)
    row.trigger = run.trigger.value
    row.job_id = run.job_id
    row.outcome = run.outcome.value
    row.error = run.error[:500]
    row.finished_at = _naive(run.finished_at)


class SqliteAutomationRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def all(self) -> list[Automation]:
        with self._sessions() as session:
            rows = session.scalars(select(AutomationRow).order_by(AutomationRow.created_at)).all()
            return [_automation(r) for r in rows]

    def get(self, automation_id: str) -> Automation | None:
        with self._sessions() as session:
            row = session.get(AutomationRow, automation_id)
            return _automation(row) if row else None

    def save(self, automation: Automation) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(AutomationRow, automation.id)
            if row is None:
                row = _new_row(automation)
                session.add(row)
            _apply(row, automation)

    def delete(self, automation_id: str) -> bool:
        with self._sessions() as session, session.begin():
            row = session.get(AutomationRow, automation_id)
            if row is None:
                return False
            session.delete(row)
            session.execute(
                delete(AutomationRunRow).where(AutomationRunRow.automation_id == automation_id)
            )
            return True

    def add_missing(self, automations: list[Automation]) -> list[str]:
        inserted: list[str] = []
        with self._sessions() as session, session.begin():
            existing = set(session.scalars(select(AutomationRow.id)).all())
            for automation in automations:
                if automation.id in existing:
                    continue
                row = _new_row(automation)
                _apply(row, automation)
                session.add(row)
                inserted.append(automation.id)
        return inserted

    def add_run(self, run: Run) -> Run:
        with self._sessions() as session, session.begin():
            row = AutomationRunRow()
            _apply_run(row, run)
            session.add(row)
            session.flush()
            saved = _run(row)
            self._prune(session, run.automation_id)
            return saved

    def save_run(self, run: Run) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(AutomationRunRow, run.id)
            if row is not None:
                _apply_run(row, run)

    def runs(self, automation_id: str, limit: int = 50) -> list[Run]:
        with self._sessions() as session:
            rows = session.scalars(
                select(AutomationRunRow)
                .where(AutomationRunRow.automation_id == automation_id)
                .order_by(AutomationRunRow.id.desc())
                .limit(limit)
            ).all()
            return [_run(r) for r in rows]

    def open_runs(self) -> list[Run]:
        with self._sessions() as session:
            rows = session.scalars(
                select(AutomationRunRow).where(AutomationRunRow.outcome == Outcome.RUNNING.value)
            ).all()
            return [_run(r) for r in rows]

    def latest_runs(self) -> dict[str, Run]:
        with self._sessions() as session:
            newest = (
                select(func.max(AutomationRunRow.id))
                .group_by(AutomationRunRow.automation_id)
                .scalar_subquery()
            )
            rows = session.scalars(
                select(AutomationRunRow).where(AutomationRunRow.id.in_(newest))
            ).all()
            return {r.automation_id: _run(r) for r in rows}

    @staticmethod
    def _prune(session: Session, automation_id: str) -> None:
        keep = (
            select(AutomationRunRow.id)
            .where(AutomationRunRow.automation_id == automation_id)
            .order_by(AutomationRunRow.id.desc())
            .limit(RUNS_KEPT)
        )
        session.execute(
            delete(AutomationRunRow).where(
                AutomationRunRow.automation_id == automation_id,
                AutomationRunRow.id.not_in(keep.scalar_subquery()),
            )
        )
