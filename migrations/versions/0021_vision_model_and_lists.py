"""Models that need thinking off, the last model test, and a vision model.

Additive: two columns on `ai_model`, then (only where absent) the NVIDIA VL
model and the shared `task:vision` list. Existing assignments are untouched.

Revision ID: 0021
Revises: 0020
Created: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VL_ID = "nvidia/nemotron-3.5-super-vl-120b-a12b"
VL_REF = f"nvidia:{VL_ID}"


def upgrade() -> None:
    op.add_column(
        "ai_model", sa.Column("no_thinking", sa.Boolean(), nullable=False, server_default="0")
    )
    op.add_column("ai_model", sa.Column("verified", sa.String(), nullable=True))
    bind = op.get_bind()
    if not bind.execute(sa.text("SELECT 1 FROM ai_provider WHERE id = 'nvidia'")).first():
        return  # a fresh install: the first start seeds the model and the list
    if not bind.execute(sa.text("SELECT 1 FROM ai_model WHERE ref = :r"), {"r": VL_REF}).first():
        bind.execute(
            sa.text(
                "INSERT INTO ai_model (ref, provider_id, model_id, label, capabilities, price_in,"
                " price_out, enabled, no_thinking) VALUES (:r, 'nvidia', :m, 'Nemotron 3.5 VL',"
                " 'chat,vision', 0, 0, 1, 1)"
            ),
            {"r": VL_REF, "m": VL_ID},
        )
    if not bind.execute(
        sa.text("SELECT 1 FROM ai_assignment WHERE member = 'task:vision'")
    ).first():
        bind.execute(
            sa.text(
                "INSERT INTO ai_assignment (member, position, model_ref)"
                " VALUES ('task:vision', 0, :r)"
            ),
            {"r": VL_REF},
        )


def downgrade() -> None:
    op.execute("DELETE FROM ai_assignment WHERE member = 'task:vision'")
    op.execute(f"DELETE FROM ai_model WHERE ref = '{VL_REF}'")
    with op.batch_alter_table("ai_model") as batch:
        batch.drop_column("verified")
        batch.drop_column("no_thinking")
