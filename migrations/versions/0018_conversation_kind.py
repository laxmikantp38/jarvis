"""Structured conversation messages: a kind (text, approval, suggestions) and a JSON payload.

Additive only: two columns on `conversation_message`. Existing rows stay plain text.

Revision ID: 0018
Revises: 0017
Created: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversation_message",
        sa.Column("kind", sa.String(length=12), nullable=False, server_default="text"),
    )
    op.add_column("conversation_message", sa.Column("payload", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("conversation_message", "payload")
    op.drop_column("conversation_message", "kind")
