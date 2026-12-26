"""Publications: one row per (asset, content version, platform), written before the post is sent.

Additive only: a new table, nothing else changes. The unique idempotency key is what stops a
post from going out twice.

Revision ID: 0034
Revises: 0033
Created: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "social_publication",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("asset_id", sa.String(length=64), nullable=False),
        sa.Column("content_version", sa.String(length=64), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("mode", sa.String(length=8), server_default="test", nullable=False),
        sa.Column("status", sa.String(length=12), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("platform_post_id", sa.String(length=120), server_default="", nullable=False),
        sa.Column("url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("error", sa.String(length=500), server_default="", nullable=False),
        sa.Column("approved_by", sa.String(length=32), server_default="", nullable=False),
        sa.Column("approval_id", sa.String(length=32), server_default="", nullable=False),
        sa.Column("scheduled_for", sa.DateTime(), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_social_publication_key"),
    )
    op.create_index("ix_social_publication_asset", "social_publication", ["asset_id"])
    op.create_index("ix_social_publication_status", "social_publication", ["status"])


def downgrade() -> None:
    op.drop_index("ix_social_publication_status", table_name="social_publication")
    op.drop_index("ix_social_publication_asset", table_name="social_publication")
    op.drop_table("social_publication")
