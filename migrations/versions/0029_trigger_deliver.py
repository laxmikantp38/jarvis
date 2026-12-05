"""Alarms: how a Telegram alarm is said - typed, a voice note, or a call.

Additive only: one defaulted column on `trigger`. Existing rows keep their meaning (`text`,
sent as a typed message, exactly as before).

Revision ID: 0029
Revises: 0028
Created: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "trigger",
        sa.Column("deliver", sa.String(length=8), nullable=False, server_default="text"),
    )


def downgrade() -> None:
    op.drop_column("trigger", "deliver")
