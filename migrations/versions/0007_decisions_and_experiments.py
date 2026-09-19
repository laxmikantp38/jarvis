"""The decision journal and the experiment log.

Both are mutable by design, unlike the action log: a decision gets superseded
and an experiment gets concluded, and those are the states that make them
worth keeping. What must not change is that a decision keeps its reasoning and
an experiment keeps its baseline, which the domain enforces on construction.

Revision ID: 0007
Revises: 0006
Created: 2026-09-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "decision",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("decided_on", sa.Date(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("alternatives", sa.Text(), nullable=False, server_default=""),
        sa.Column("expected", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("project_key", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("goal_key", sa.String(length=48), nullable=False, server_default=""),
        sa.Column("superseded_by", sa.String(length=36), nullable=False, server_default=""),
        sa.Column("revisit_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("trigger_kind", sa.String(length=16), nullable=False, server_default="never"),
        sa.Column("trigger_on", sa.Date(), nullable=True),
        sa.Column("trigger_metric", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("trigger_crosses", sa.Numeric(), nullable=True),
        sa.Column("trigger_event", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index("ix_decision_status", "decision", ["status"])

    op.create_table(
        "experiment",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("metric", sa.String(length=64), nullable=False),
        sa.Column("baseline", sa.Numeric(), nullable=False),
        sa.Column("target", sa.Numeric(), nullable=False),
        sa.Column("started_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("project_key", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("result", sa.Numeric(), nullable=True),
        sa.Column("conclusion", sa.String(length=20), nullable=True),
        sa.Column("learned", sa.Text(), nullable=False, server_default=""),
        sa.Column("decision_id", sa.String(length=36), nullable=False, server_default=""),
    )
    op.create_index("ix_experiment_ends", "experiment", ["ends_on"])


def downgrade() -> None:
    op.drop_table("experiment")
    op.drop_table("decision")
