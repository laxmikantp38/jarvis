"""Full-text index over project memory, so recall ranks by relevance.

Additive: creates an FTS5 table that mirrors `project_memory.text` (external content, so the text
is stored once), three triggers that keep it in step, and fills it from the existing rows.
`project_memory` itself is unchanged.

Revision ID: 0023
Revises: 0022
Created: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STEPS = (
    "CREATE VIRTUAL TABLE project_memory_fts USING fts5("
    "text, content='project_memory', content_rowid='id')",
    "CREATE TRIGGER project_memory_fts_ai AFTER INSERT ON project_memory BEGIN "
    "INSERT INTO project_memory_fts(rowid, text) VALUES (new.id, new.text); END",
    "CREATE TRIGGER project_memory_fts_ad AFTER DELETE ON project_memory BEGIN "
    "INSERT INTO project_memory_fts(project_memory_fts, rowid, text) "
    "VALUES ('delete', old.id, old.text); END",
    "CREATE TRIGGER project_memory_fts_au AFTER UPDATE OF text ON project_memory BEGIN "
    "INSERT INTO project_memory_fts(project_memory_fts, rowid, text) "
    "VALUES ('delete', old.id, old.text); "
    "INSERT INTO project_memory_fts(rowid, text) VALUES (new.id, new.text); END",
    "INSERT INTO project_memory_fts(project_memory_fts) VALUES ('rebuild')",
)


def upgrade() -> None:
    bind = op.get_bind()
    for step in STEPS:
        bind.execute(sa.text(step))


def downgrade() -> None:
    bind = op.get_bind()
    for trigger in ("ai", "ad", "au"):
        bind.execute(sa.text(f"DROP TRIGGER IF EXISTS project_memory_fts_{trigger}"))
    bind.execute(sa.text("DROP TABLE IF EXISTS project_memory_fts"))
