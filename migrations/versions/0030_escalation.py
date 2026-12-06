"""Important approvals and jobs escalate: reminders, then calls. Where each one stands.

Additive only: a new table, nothing else changes.

Revision ID: 0030
Revises: 0029
Created: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "escalation",
        sa.Column("item_kind", sa.String(length=16), nullable=False),
        sa.Column("item_id", sa.String(length=36), nullable=False),
        sa.Column("step", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_at", sa.DateTime(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("stopped_reason", sa.String(length=32), server_default="", nullable=False),
        sa.Column("critical", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.PrimaryKeyConstraint("item_kind", "item_id"),
    )
    op.create_index("ix_escalation_stopped_reason", "escalation", ["stopped_reason"])


def downgrade() -> None:
    op.drop_index("ix_escalation_stopped_reason", table_name="escalation")
    op.drop_table("escalation")
