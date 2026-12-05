"""The `personal` workspace for his assistant, and her model list.

Additive only. Inserts the `personal` project when it is absent, or gives an existing one with no
division the personal division (a division already set is left alone). Gives the assistant
(member key `assistant`) the chief's current model list, with one history row, only where she
has none yet. Anything the owner already set is untouched. On a fresh install the first start
seeds her list instead.

Revision ID: 0028
Revises: 0027
Created: 2026-12-06
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KEY = "personal"
NAME = "Personal"
OBJECTIVE = "Family, health, and everything that is not a venture."
SUMMARY = "His personal day: routine, reminders and what he asks to be remembered."
MEMBER = "assistant"
CHIEF = "chief"


def upgrade() -> None:
    bind = op.get_bind()
    found = bind.execute(sa.text("SELECT division FROM project WHERE key = :k"), {"k": KEY}).first()
    if found is None:
        bind.execute(
            sa.text(
                "INSERT INTO project (key, name, objective, status, site, repo, brand, summary,"
                " division) VALUES (:k, :n, :o, 'active', '', '', '', :s, 'personal')"
            ),
            {"k": KEY, "n": NAME, "o": OBJECTIVE, "s": SUMMARY},
        )
    elif not found[0]:
        bind.execute(
            sa.text(
                "UPDATE project SET division = 'personal',"
                " summary = CASE WHEN COALESCE(summary, '') = '' THEN :s ELSE summary END"
                " WHERE key = :k"
            ),
            {"k": KEY, "s": SUMMARY},
        )
    _seed_list(bind)


def _seed_list(bind: sa.engine.Connection) -> None:
    """Her list as a copy of the chief's, when she has none and the chief has one."""
    if bind.execute(
        sa.text("SELECT 1 FROM ai_assignment WHERE member = :m"), {"m": MEMBER}
    ).first():
        return
    refs = [
        row[0]
        for row in bind.execute(
            sa.text("SELECT model_ref FROM ai_assignment WHERE member = :m ORDER BY position"),
            {"m": CHIEF},
        )
    ]
    if not refs:
        return  # a fresh install: the first start seeds her list
    for position, ref in enumerate(refs):
        bind.execute(
            sa.text("INSERT INTO ai_assignment (member, position, model_ref) VALUES (:m, :p, :r)"),
            {"m": MEMBER, "p": position, "r": ref},
        )
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")  # SQLAlchemy's own DateTime text
    bind.execute(
        sa.text(
            "INSERT INTO ai_assignment_history (member, refs, changed_at, source)"
            " VALUES (:m, :r, :t, 'seed')"
        ),
        {"m": MEMBER, "r": json.dumps(refs), "t": now},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM ai_assignment WHERE member = :m"), {"m": MEMBER})
    bind.execute(sa.text("DELETE FROM ai_assignment_history WHERE member = :m"), {"m": MEMBER})
    # The project row stays (memory and tasks may point at it); it only loses the division.
    bind.execute(sa.text("UPDATE project SET division = '' WHERE key = :k"), {"k": KEY})
