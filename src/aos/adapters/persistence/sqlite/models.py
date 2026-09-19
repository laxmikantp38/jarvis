"""SQLAlchemy tables. Nothing outside this package imports them (AD-2)."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Time,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TriggerRow(Base):
    __tablename__ = "trigger"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(2000))

    at: Mapped[time] = mapped_column(Time)
    days: Mapped[str] = mapped_column(String(16))
    """Weekday numbers as a sorted comma-separated list, e.g. "0,1,2,3,4"."""

    notification_class: Mapped[str] = mapped_column(String(16))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    # Stored in UTC (AD-16). SQLite has no native timezone, so the adapter
    # attaches it on the way out rather than trusting the column.
    last_fired_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    next_due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class FootageReserveRow(Base):
    """One row. The reserve is a single running count, not a ledger."""

    __tablename__ = "footage_reserve"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    clips_available: Mapped[int] = mapped_column(Integer, default=0)
    clips_per_publish: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DailyCheckRow(Base):
    __tablename__ = "daily_check"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_local_day: Mapped[str] = mapped_column(String(10))


class ProjectRow(Base):
    __tablename__ = "project"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    objective: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20))


class TaskRow(Base):
    __tablename__ = "task"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_key: Mapped[str] = mapped_column(String(32), ForeignKey("project.key"))
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16))
    attention: Mapped[str] = mapped_column(String(16))
    # Not nullable by design: a permissive default is a leak waiting to happen.
    confidentiality: Mapped[str] = mapped_column(String(24))
    notes: Mapped[str] = mapped_column(String(4000), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EventRow(Base):
    """Append-only, enforced by database triggers (AD-8)."""

    __tablename__ = "event"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    type: Mapped[str] = mapped_column(String(40))
    occurred_at: Mapped[datetime] = mapped_column(DateTime)
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    payload: Mapped[dict[str, str]] = mapped_column(JSON)
    project_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class UserFactRow(Base):
    __tablename__ = "user_fact"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(4000))
    confidentiality: Mapped[str] = mapped_column(String(24))
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class RevenueRow(Base):
    __tablename__ = "revenue_record"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    paise: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    stream: Mapped[str] = mapped_column(String(24))
    certainty: Mapped[str] = mapped_column(String(16))
    probability: Mapped[float] = mapped_column(Float, default=1.0)
    occurred_on: Mapped[date] = mapped_column(Date)
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    note: Mapped[str] = mapped_column(String(500), default="")


class ExpenseRow(Base):
    __tablename__ = "expense_record"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    paise: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    category: Mapped[str] = mapped_column(String(24))
    project_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recurrence: Mapped[str] = mapped_column(String(16))
    occurred_on: Mapped[date] = mapped_column(Date)
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    note: Mapped[str] = mapped_column(String(500), default="")


class GoalRow(Base):
    __tablename__ = "goal"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    parent_key: Mapped[str | None] = mapped_column(String(48), nullable=True)
    name: Mapped[str] = mapped_column(String(160))
    goal_type: Mapped[str] = mapped_column(String(20))
    # Null is unallocated, reported as such and never as zero.
    target: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    current: Mapped[Decimal] = mapped_column(Numeric, default=0)
    unit: Mapped[str] = mapped_column(String(32), default="")
    start_on: Mapped[date] = mapped_column(Date)
    deadline: Mapped[date] = mapped_column(Date)
    rollup: Mapped[str] = mapped_column(String(16))
    weight: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16))


class ApprovalRow(Base):
    __tablename__ = "approval_request"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tool: Mapped[str] = mapped_column(String(64))
    level: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text)
    consequences: Mapped[str] = mapped_column(Text, default="")
    requested_at: Mapped[datetime] = mapped_column(DateTime)
    fingerprint: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16), default="pending")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(16), nullable=True)


class ActionRow(Base):
    """Append-only. Database triggers reject an update or a delete (AD-8)."""

    __tablename__ = "action_record"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tool: Mapped[str] = mapped_column(String(64))
    level: Mapped[int] = mapped_column(Integer)
    inputs: Mapped[str] = mapped_column(Text, default="{}")
    outputs: Mapped[str] = mapped_column(Text, default="{}")
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime] = mapped_column(DateTime)
    result: Mapped[str] = mapped_column(String(16))
    fingerprint: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[str | None] = mapped_column(String(16), nullable=True)
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    landed: Mapped[str] = mapped_column(Text, default="")
    not_landed: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    stage: Mapped[str] = mapped_column(String(32), default="")
    contained: Mapped[str] = mapped_column(Text, default="")


class DecisionRow(Base):
    __tablename__ = "decision"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    statement: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    decided_on: Mapped[date] = mapped_column(Date)
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    alternatives: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="active")
    project_key: Mapped[str] = mapped_column(String(32), default="")
    goal_key: Mapped[str] = mapped_column(String(48), default="")
    superseded_by: Mapped[str] = mapped_column(String(36), default="")
    revisit_note: Mapped[str] = mapped_column(Text, default="")
    trigger_kind: Mapped[str] = mapped_column(String(16), default="never")
    trigger_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    trigger_metric: Mapped[str] = mapped_column(String(64), default="")
    trigger_crosses: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    trigger_event: Mapped[str] = mapped_column(Text, default="")


class ExperimentRow(Base):
    __tablename__ = "experiment"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    hypothesis: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    metric: Mapped[str] = mapped_column(String(64))
    baseline: Mapped[Decimal] = mapped_column(Numeric)
    target: Mapped[Decimal] = mapped_column(Numeric)
    started_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    project_key: Mapped[str] = mapped_column(String(32), default="")
    result: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    conclusion: Mapped[str | None] = mapped_column(String(20), nullable=True)
    learned: Mapped[str] = mapped_column(Text, default="")
    decision_id: Mapped[str] = mapped_column(String(36), default="")


class ContentItemRow(Base):
    __tablename__ = "content_item"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    idea: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    stage: Mapped[str] = mapped_column(String(16), default="idea")
    content_format: Mapped[str] = mapped_column(String(16), default="talking head")
    concept: Mapped[str] = mapped_column(Text, default="")
    footage_ref: Mapped[str] = mapped_column(String(200), default="")
    thumbnail_idea: Mapped[str] = mapped_column(Text, default="")
    publish_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    platforms: Mapped[str] = mapped_column(String(120), default="")
    learnings: Mapped[str] = mapped_column(Text, default="")


class ContentCopyRow(Base):
    """One row per platform per item. The primary key is the invariant."""

    __tablename__ = "content_copy"

    item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("content_item.id"), primary_key=True
    )
    platform: Mapped[str] = mapped_column(String(16), primary_key=True)
    title: Mapped[str] = mapped_column(Text, default="")
    hook: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[str] = mapped_column(Text, default="")
    caption: Mapped[str] = mapped_column(Text, default="")


class ContentPerformanceRow(Base):
    __tablename__ = "content_performance"

    item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("content_item.id"), primary_key=True
    )
    platform: Mapped[str] = mapped_column(String(16), primary_key=True)
    measured_on: Mapped[date] = mapped_column(Date)
    views: Mapped[int] = mapped_column(Integer, default=0)
    watch_seconds: Mapped[int] = mapped_column(Integer, default=0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    saves: Mapped[int] = mapped_column(Integer, default=0)
    followers_gained: Mapped[int] = mapped_column(Integer, default=0)
    revenue_paise: Mapped[int] = mapped_column(BigInteger, default=0)
