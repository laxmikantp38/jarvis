"""Model usage ledger and a per-model timeout.

Additive only: one new table and one nullable column.

Revision ID: 0011
Revises: 0010
Created: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ai_model", sa.Column("timeout_s", sa.Integer(), nullable=True))
    op.create_table(
        "model_usage",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("member", sa.String(length=32), nullable=False),
        sa.Column("job_id", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("provider_id", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=140), nullable=False),
        sa.Column("outcome", sa.String(length=12), nullable=False),
        sa.Column("error", sa.String(length=240), nullable=False, server_default=""),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("priced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("fallback_from", sa.String(length=180), nullable=False, server_default=""),
    )
    op.create_index("ix_model_usage_at", "model_usage", ["at"])
    op.create_index("ix_model_usage_member", "model_usage", ["member"])


def downgrade() -> None:
    op.drop_table("model_usage")
    op.drop_column("ai_model", "timeout_s")
