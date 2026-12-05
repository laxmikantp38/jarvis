"""The shared `task:verify` model list, for the independent answer check.

Additive: inserts the two seeded checker models (only where absent) and the list itself (only
where no rows exist for it). Anything the owner already set is untouched. On a fresh install the
first start seeds the list instead.

Revision ID: 0022
Revises: 0021
Created: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LIST = "task:verify"
MODELS = (
    ("nvidia/nemotron-3-ultra-550b-a55b", "Nemotron 3 Ultra"),
    ("mistralai/mistral-large-4-1t-a52b", "Mistral Large 4"),
)


def upgrade() -> None:
    bind = op.get_bind()
    if not bind.execute(sa.text("SELECT 1 FROM ai_provider WHERE id = 'nvidia'")).first():
        return  # a fresh install: the first start seeds the list
    for model_id, label in MODELS:
        ref = f"nvidia:{model_id}"
        if not bind.execute(sa.text("SELECT 1 FROM ai_model WHERE ref = :r"), {"r": ref}).first():
            bind.execute(
                sa.text(
                    "INSERT INTO ai_model (ref, provider_id, model_id, label, capabilities,"
                    " price_in, price_out, enabled, no_thinking) VALUES (:r, 'nvidia', :m, :l,"
                    " 'chat', 0, 0, 1, 0)"
                ),
                {"r": ref, "m": model_id, "l": label},
            )
    if bind.execute(sa.text("SELECT 1 FROM ai_assignment WHERE member = :m"), {"m": LIST}).first():
        return
    for position, (model_id, _) in enumerate(MODELS):
        bind.execute(
            sa.text("INSERT INTO ai_assignment (member, position, model_ref) VALUES (:m, :p, :r)"),
            {"m": LIST, "p": position, "r": f"nvidia:{model_id}"},
        )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM ai_assignment WHERE member = :m"), {"m": LIST})
