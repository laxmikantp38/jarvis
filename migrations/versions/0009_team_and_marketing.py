"""The team board, and the marketing studio's assets and plans.

Bodies are JSON documents. These records change shape as the team learns what
it needs, and a document absorbs that without a migration per field; the
indexed columns are only the ones the pages actually filter on.

Revision ID: 0009
Revises: 0008
Created: 2026-11-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _documents(name: str, *columns: sa.Column[str]) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.String(length=16), primary_key=True),
        *columns,
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("doc", sa.JSON(), nullable=False),
    )
    op.create_index(f"ix_{name}_created_at", name, ["created_at"])


def upgrade() -> None:
    _documents(
        "team_job",
        sa.Column("member", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
    )
    op.create_index("ix_team_job_member", "team_job", ["member"])
    op.create_index("ix_team_job_status", "team_job", ["status"])
    _documents(
        "marketing_asset",
        sa.Column("brand", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
    )
    op.create_index("ix_marketing_asset_brand", "marketing_asset", ["brand"])
    op.create_index("ix_marketing_asset_status", "marketing_asset", ["status"])
    _documents("marketing_plan", sa.Column("brand", sa.String(length=32), nullable=False))
    op.create_index("ix_marketing_plan_brand", "marketing_plan", ["brand"])


def downgrade() -> None:
    op.drop_table("marketing_plan")
    op.drop_table("marketing_asset")
    op.drop_table("team_job")
