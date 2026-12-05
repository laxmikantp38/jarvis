"""Temporary model overrides and the history of model lists.

Additive: creates `model_override` (one temporary first model per employee) and
`ai_assignment_history` (a list as it was before a change), and writes one snapshot row per
current list so the first change after this can already be undone. Nothing existing is altered.

Revision ID: 0024
Revises: 0023
Created: 2026-12-05
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_override",
        sa.Column("member", sa.String(32), primary_key=True),
        sa.Column("model_ref", sa.String(180), nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("set_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "ai_assignment_history",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("member", sa.String(32), nullable=False, index=True),
        sa.Column("refs", sa.Text, nullable=False),
        sa.Column("changed_at", sa.DateTime, nullable=False),
        sa.Column("source", sa.String(24), nullable=False),
    )
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT member, model_ref FROM ai_assignment ORDER BY member, position")
    ).all()
    lists: dict[str, list[str]] = {}
    for member, ref in rows:
        lists.setdefault(member, []).append(ref)
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")  # SQLAlchemy's own DateTime text
    for member, refs in lists.items():
        bind.execute(
            sa.text(
                "INSERT INTO ai_assignment_history (member, refs, changed_at, source)"
                " VALUES (:m, :r, :t, 'seed')"
            ),
            {"m": member, "r": json.dumps(refs), "t": now},
        )


def downgrade() -> None:
    op.drop_table("ai_assignment_history")
    op.drop_table("model_override")
