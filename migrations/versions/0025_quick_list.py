"""The shared `task:quick` model list, tried first for a simple request.

Additive: inserts the Nemotron 3 Ultra model (only where absent), and the list with one history
row (only where no rows exist for it). Anything the owner already set is untouched. On a fresh
install the first start seeds the list instead.

Revision ID: 0025
Revises: 0024
Created: 2026-12-05
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LIST = "task:quick"
MODEL_ID = "nvidia/nemotron-3-ultra-550b-a55b"
LABEL = "Nemotron 3 Ultra"
REF = f"nvidia:{MODEL_ID}"


def upgrade() -> None:
    bind = op.get_bind()
    if not bind.execute(sa.text("SELECT 1 FROM ai_provider WHERE id = 'nvidia'")).first():
        return  # a fresh install: the first start seeds the list
    if not bind.execute(sa.text("SELECT 1 FROM ai_model WHERE ref = :r"), {"r": REF}).first():
        bind.execute(
            sa.text(
                "INSERT INTO ai_model (ref, provider_id, model_id, label, capabilities,"
                " price_in, price_out, enabled, no_thinking) VALUES (:r, 'nvidia', :m, :l,"
                " 'chat', 0, 0, 1, 0)"
            ),
            {"r": REF, "m": MODEL_ID, "l": LABEL},
        )
    if bind.execute(sa.text("SELECT 1 FROM ai_assignment WHERE member = :m"), {"m": LIST}).first():
        return
    bind.execute(
        sa.text("INSERT INTO ai_assignment (member, position, model_ref) VALUES (:m, 0, :r)"),
        {"m": LIST, "r": REF},
    )
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")  # SQLAlchemy's own DateTime text
    bind.execute(
        sa.text(
            "INSERT INTO ai_assignment_history (member, refs, changed_at, source)"
            " VALUES (:m, :r, :t, 'seed')"
        ),
        {"m": LIST, "r": json.dumps([REF]), "t": now},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM ai_assignment WHERE member = :m"), {"m": LIST})
    bind.execute(sa.text("DELETE FROM ai_assignment_history WHERE member = :m"), {"m": LIST})
