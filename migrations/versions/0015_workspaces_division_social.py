"""Four workspaces: a business/personal division, social accounts, and `content` -> `etu`.

Additive: one new column on `project`, one new table, and the old `content` project
renamed to `etu` (Explore The Unmapped) in every table that stores a project key:
task, project_memory, expense_record, decision, experiment, team_job (column and document)
and event_log. The project row itself is carried over to `etu`; when `etu` already exists
the two are merged, keeping whichever field is not blank. The append-only `event` table is
left untouched (its triggers forbid edits); readers map the old key to the new one, as they
do for any row still holding `content`. Downgrade renames back.

Revision ID: 0015
Revises: 0014
Created: 2026-11-28
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

_BUSINESS = ("ghumr", "bazaar", "railzy")
_FIELDS = ("name", "objective", "site", "repo", "brand", "summary")
_DEFAULT_ETU = (
    "Explore The Unmapped",
    "Grow the audience to the point it earns.",
    "His personal vlogging channel. Kept apart from every business.",
)
_FOLLOWING = {
    "task": "project_key",
    "project_memory": "project",
    "expense_record": "project_key",
    "decision": "project_key",
    "experiment": "project_key",
    "team_job": "project",
    "event_log": "project",
}
"""Table -> the column holding a project key."""


def upgrade() -> None:
    op.add_column(
        "project",
        sa.Column("division", sa.String(length=12), nullable=False, server_default=""),
    )
    op.create_table(
        "social_account",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project", sa.String(length=32), sa.ForeignKey("project.key"), nullable=False),
        sa.Column("platform", sa.String(length=12), nullable=False),
        sa.Column("handle", sa.String(length=120), nullable=False),
        sa.Column("url", sa.String(length=300), nullable=False),
        sa.Column("connected", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("credential", sa.String(length=80), nullable=False, server_default=""),
        sa.UniqueConstraint("project", "platform", name="uq_social_account"),
    )
    op.create_index("ix_social_account_project", "social_account", ["project"])
    bind = op.get_bind()
    for key in _BUSINESS:
        bind.execute(sa.text("UPDATE project SET division='business' WHERE key=:k"), {"k": key})
    _rename(bind, "content", "etu", "personal")


def _row(bind: sa.engine.Connection, key: str) -> dict[str, str] | None:
    found = (
        bind.execute(
            sa.text(
                "SELECT name, objective, site, repo, brand, summary, status FROM project "
                "WHERE key=:k"
            ),
            {"k": key},
        )
        .mappings()
        .first()
    )
    return dict(found) if found else None


def _rename(bind: sa.engine.Connection, old: str, new: str, division: str) -> None:
    """Move every row of project `old` to `new`, merging the project rows when both exist."""
    before, after = _row(bind, old), _row(bind, new)
    if after is None:
        copy = before or {
            "name": _DEFAULT_ETU[0],
            "objective": _DEFAULT_ETU[1],
            "site": "",
            "repo": "",
            "brand": "",
            "summary": _DEFAULT_ETU[2],
            "status": "active",
        }
        bind.execute(
            sa.text(
                "INSERT INTO project (key, name, objective, status, site, repo, brand, summary,"
                " division) VALUES (:k, :name, :objective, :status, :site, :repo, :brand,"
                " :summary, :division)"
            ),
            {"k": new, "division": division, **copy},
        )
    elif before is not None:
        merged = {f: after[f] or before[f] for f in _FIELDS}
        log.info("project %s already exists: merged %s into it, keeping non-blank fields", new, old)
        bind.execute(
            sa.text(
                "UPDATE project SET name=:name, objective=:objective, site=:site, repo=:repo,"
                " brand=:brand, summary=:summary WHERE key=:k"
            ),
            {"k": new, **merged},
        )
    bind.execute(sa.text("UPDATE project SET division=:d WHERE key=:k"), {"d": division, "k": new})
    for table, column in _FOLLOWING.items():
        bind.execute(
            sa.text(f"UPDATE {table} SET {column}=:new WHERE {column}=:old"),  # noqa: S608
            {"new": new, "old": old},
        )
    bind.execute(
        sa.text(
            "UPDATE team_job SET doc=json_set(doc, '$.project', :new) "
            "WHERE json_extract(doc, '$.project')=:old"
        ),
        {"new": new, "old": old},
    )
    if before is not None:
        bind.execute(sa.text("DELETE FROM project WHERE key=:k"), {"k": old})


def downgrade() -> None:
    bind = op.get_bind()
    op.drop_table("social_account")  # first: its rows point at the project being renamed
    if _row(bind, "etu") is not None:
        _rename(bind, "etu", "content", "")
    with op.batch_alter_table("project") as batch:
        batch.drop_column("division")
