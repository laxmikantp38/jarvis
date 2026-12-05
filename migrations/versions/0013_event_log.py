"""The persistent event log behind the live event stream.

Additive only: one new table. The owner `event` table is untouched.

Revision ID: 0013
Revises: 0012
Created: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "event_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("type", sa.String(length=40), nullable=False),
        sa.Column("member", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("job_id", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("project", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("data", sa.JSON(), nullable=False),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_event_log_at", "event_log", ["at"])
    op.create_index("ix_event_log_type", "event_log", ["type"])


def downgrade() -> None:
    op.drop_table("event_log")
