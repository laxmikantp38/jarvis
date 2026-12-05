"""Project workspaces and per-project memory.

Additive only: four text columns on `project` (blank for existing rows) and one new
table, `project_memory`.

Revision ID: 0014
Revises: 0013
Created: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (("site", 200), ("repo", 64), ("brand", 64), ("summary", 500))


def upgrade() -> None:
    for name, size in _COLUMNS:
        op.add_column(
            "project",
            sa.Column(name, sa.String(length=size), nullable=False, server_default=""),
        )
    op.create_table(
        "project_memory",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project", sa.String(length=32), sa.ForeignKey("project.key"), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("text", sa.String(length=1000), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default="0"),
    )
    op.create_index("ix_project_memory_project", "project_memory", ["project"])


def downgrade() -> None:
    op.drop_table("project_memory")
    with op.batch_alter_table("project") as batch:
        for name, _ in _COLUMNS:
            batch.drop_column(name)
