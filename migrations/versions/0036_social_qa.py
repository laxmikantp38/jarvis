"""Content QA: one row per check of one content version, and what he fixed when approving.

Additive only: a new table, and one new column on approval_request (empty for every older
row). A package is sent for his approval only when its latest version has a passing row.

Revision ID: 0036
Revises: 0035
Created: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "social_qa",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("asset_id", sa.String(length=64), nullable=False),
        sa.Column("content_version", sa.String(length=64), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("problems", sa.Text(), server_default="[]", nullable=False),
        sa.Column("notes", sa.Text(), server_default="[]", nullable=False),
        sa.Column("checked_by", sa.String(length=32), server_default="", nullable=False),
        sa.Column("checked_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_social_qa_asset", "social_qa", ["asset_id", "content_version"])
    op.add_column(
        "approval_request",
        sa.Column("chosen", sa.Text(), server_default="", nullable=False),
    )


def downgrade() -> None:
    with op.batch_alter_table("approval_request") as batch:
        batch.drop_column("chosen")
    op.drop_index("ix_social_qa_asset", table_name="social_qa")
    op.drop_table("social_qa")
