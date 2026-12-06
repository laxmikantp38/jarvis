"""AI budgets: a monthly limit in USD per scope (global, provider, model, member, workspace).

Additive only: a new table, nothing else changes. The spend itself is read from `model_usage`.

Revision ID: 0031
Revises: 0030
Created: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "budget",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("key", sa.String(length=180), nullable=False),
        sa.Column("limit_usd", sa.Float(), nullable=False),
        sa.Column("alert_pct", sa.Integer(), server_default="80", nullable=False),
        sa.Column("alerted_month", sa.String(length=7), server_default="", nullable=False),
        sa.Column("alerted_level", sa.String(length=8), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", "key", name="uq_budget_scope_key"),
    )


def downgrade() -> None:
    op.drop_table("budget")
