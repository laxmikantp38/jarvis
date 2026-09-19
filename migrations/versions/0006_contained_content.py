"""Record content that tried to give instructions.

Kept in its own column rather than folded into the error text, because an
injection attempt is not a failure: the read succeeded, and what it returned
was hostile. Conflating the two would make every such read look broken.

Revision ID: 0006
Revises: 0005
Created: 2026-09-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "action_record",
        sa.Column("contained", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("action_record", "contained")
