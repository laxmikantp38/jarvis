"""Approvals and the action log.

Two tables with opposite rules. An approval changes state - pending becomes
granted becomes used - so it is updatable. An action is a record of something
that already happened, so the database itself refuses to alter or remove it
(AD-8). An audit log that can be edited is not an audit log.

Revision ID: 0005
Revises: 0004
Created: 2026-09-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "approval_request",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tool", sa.String(length=64), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("consequences", sa.Text(), nullable=False, server_default=""),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.String(length=16), nullable=True),
    )
    op.create_index("ix_approval_outcome", "approval_request", ["outcome"])
    op.create_index("ix_approval_fingerprint", "approval_request", ["fingerprint"])

    op.create_table(
        "action_record",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tool", sa.String(length=64), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("inputs", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("outputs", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("approved_by", sa.String(length=16), nullable=True),
        sa.Column("approval_id", sa.String(length=36), nullable=True),
        sa.Column("landed", sa.Text(), nullable=False, server_default=""),
        sa.Column("not_landed", sa.Text(), nullable=False, server_default=""),
        sa.Column("error", sa.Text(), nullable=False, server_default=""),
        sa.Column("stage", sa.String(length=32), nullable=False, server_default=""),
    )
    op.create_index("ix_action_finished", "action_record", ["finished_at"])
    op.create_index("ix_action_fingerprint", "action_record", ["fingerprint"])

    # AD-8: enforced by the storage layer, not by discipline.
    op.execute(
        "CREATE TRIGGER action_is_append_only_update "
        "BEFORE UPDATE ON action_record BEGIN "
        "SELECT RAISE(ABORT, 'action_record is append-only'); END"
    )
    op.execute(
        "CREATE TRIGGER action_is_append_only_delete "
        "BEFORE DELETE ON action_record BEGIN "
        "SELECT RAISE(ABORT, 'action_record is append-only'); END"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS action_is_append_only_delete")
    op.execute("DROP TRIGGER IF EXISTS action_is_append_only_update")
    op.drop_table("action_record")
    op.drop_table("approval_request")
