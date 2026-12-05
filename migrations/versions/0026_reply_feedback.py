"""The owner's ratings of replies (good or poor, and why), so the team can learn from them.

Additive only: a new table. Existing rows stay.

Revision ID: 0026
Revises: 0025
Created: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reply_feedback",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("member", sa.String(length=32), nullable=False),
        sa.Column("project", sa.String(length=32), server_default="", nullable=False),
        sa.Column("job_id", sa.String(length=32), server_default="", nullable=False),
        sa.Column("conversation_message_id", sa.Integer(), nullable=True),
        sa.Column("rating", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.Text(), server_default="", nullable=False),
        sa.Column("request_excerpt", sa.Text(), server_default="", nullable=False),
        sa.Column("reply_excerpt", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reply_feedback_member", "reply_feedback", ["member"])
    op.create_index("ix_reply_feedback_job_id", "reply_feedback", ["job_id"])
    op.create_index(
        "ix_reply_feedback_conversation_message_id", "reply_feedback", ["conversation_message_id"]
    )
    op.create_index("ix_reply_feedback_created_at", "reply_feedback", ["created_at"])


def downgrade() -> None:
    for name in ("created_at", "conversation_message_id", "job_id", "member"):
        op.drop_index(f"ix_reply_feedback_{name}", table_name="reply_feedback")
    op.drop_table("reply_feedback")
