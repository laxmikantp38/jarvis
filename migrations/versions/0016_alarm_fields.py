"""Alarms: one-time date, day of the month, kind, channel, snooze and acknowledgement.

Additive only: six nullable or defaulted columns on `trigger`. Existing rows keep
their meaning (a daily or weekday trigger, sent to Telegram, kind alarm).

Revision ID: 0016
Revises: 0015
Created: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_COLUMNS = ("kind", "channel", "on_date", "month_day", "snooze_until", "acknowledged_at")


def upgrade() -> None:
    op.add_column(
        "trigger",
        sa.Column("kind", sa.String(length=16), nullable=False, server_default="alarm"),
    )
    op.add_column(
        "trigger",
        sa.Column("channel", sa.String(length=16), nullable=False, server_default="telegram"),
    )
    op.add_column("trigger", sa.Column("on_date", sa.Date(), nullable=True))
    op.add_column("trigger", sa.Column("month_day", sa.Integer(), nullable=True))
    op.add_column("trigger", sa.Column("snooze_until", sa.DateTime(), nullable=True))
    op.add_column("trigger", sa.Column("acknowledged_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    for name in reversed(NEW_COLUMNS):
        op.drop_column("trigger", name)
