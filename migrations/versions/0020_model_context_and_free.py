"""A context limit per model, and NVIDIA models priced as free.

Additive only: one nullable column. The data step sets a price only where it is
empty, so a price the owner already typed is never touched.

Revision ID: 0020
Revises: 0019
Created: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ai_model", sa.Column("context_tokens", sa.Integer(), nullable=True))
    for column in ("price_in", "price_out"):
        op.execute(
            f"UPDATE ai_model SET {column} = 0 WHERE provider_id = 'nvidia' AND {column} IS NULL"
        )


def downgrade() -> None:
    # The free prices stay: they cannot be told apart from ones typed since.
    with op.batch_alter_table("ai_model") as batch:
        batch.drop_column("context_tokens")
