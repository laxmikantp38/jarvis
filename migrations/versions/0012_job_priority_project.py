"""Durable team jobs: indexed priority and project columns on team_job.

Additive only. The other new job fields (deadline, dependencies, attempt and so
on) live in the job document, so old rows keep reading as they were.

Revision ID: 0012
Revises: 0011
Created: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "team_job",
        sa.Column("priority", sa.String(length=8), nullable=False, server_default="normal"),
    )
    op.add_column(
        "team_job",
        sa.Column("project", sa.String(length=16), nullable=False, server_default=""),
    )
    op.create_index("ix_team_job_priority", "team_job", ["priority"])
    op.create_index("ix_team_job_project", "team_job", ["project"])


def downgrade() -> None:
    # The old code only knows five status names; map the new ones back so it can still
    # read every job. Jobs that were cancelled, paused or never started read as failed.
    op.execute(
        "UPDATE team_job SET status = CASE status "
        "WHEN 'assigned' THEN 'queued' WHEN 'in_progress' THEN 'working' "
        "WHEN 'waiting_approval' THEN 'waiting' WHEN 'completed' THEN 'done' "
        "WHEN 'created' THEN 'queued' WHEN 'planning' THEN 'working' "
        "WHEN 'under_review' THEN 'working' WHEN 'waiting_input' THEN 'waiting' "
        "WHEN 'cancelled' THEN 'failed' WHEN 'paused' THEN 'failed' ELSE status END"
    )
    op.execute("UPDATE team_job SET doc = json_set(doc, '$.status', status)")
    op.drop_index("ix_team_job_project", table_name="team_job")
    op.drop_index("ix_team_job_priority", table_name="team_job")
    op.drop_column("team_job", "project")
    op.drop_column("team_job", "priority")
