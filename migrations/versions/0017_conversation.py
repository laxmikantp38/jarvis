"""The persistent conversation: its messages and a rolling summary per member.

Additive only: two new tables. No existing table is touched and no row is moved.

Revision ID: 0017
Revises: 0016
Created: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "conversation_message",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("member", sa.String(length=32), nullable=False),
        sa.Column("speaker", sa.String(length=12), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("channel", sa.String(length=12), nullable=False, server_default="local-ui"),
        sa.Column("project", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("job_id", sa.String(length=32), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_conversation_message_member", "conversation_message", ["member"])
    op.create_index("ix_conversation_message_job_id", "conversation_message", ["job_id"])
    op.create_table(
        "conversation_summary",
        sa.Column("member", sa.String(length=32), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("upto_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("conversation_summary")
    op.drop_index("ix_conversation_message_job_id", table_name="conversation_message")
    op.drop_index("ix_conversation_message_member", table_name="conversation_message")
    op.drop_table("conversation_message")
