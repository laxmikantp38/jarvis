"""Insights: the numbers a published post had at 48 hours, at a week, or when asked by hand.

Additive only: a new table, nothing else changes. A metric the platform would not give is
stored as an explicit null, with the reason beside it, so "not available" is never shown as 0.

Revision ID: 0035
Revises: 0034
Created: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "social_insight",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("publication_id", sa.String(length=16), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("stage", sa.String(length=8), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(length=300), server_default="", nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_social_insight_publication", "social_insight", ["publication_id"])


def downgrade() -> None:
    op.drop_index("ix_social_insight_publication", table_name="social_insight")
    op.drop_table("social_insight")
