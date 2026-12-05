"""The activity log: each event keeps its job's parent, and lifecycles are read by job.

Additive only: one nullable column and three indexes. Existing rows stay as they are
(their `parent_job` is empty).

Revision ID: 0027
Revises: 0026
Created: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("event_log", sa.Column("parent_job", sa.String(length=32), nullable=True))
    op.create_index("ix_event_log_parent_job", "event_log", ["parent_job"])
    op.create_index("ix_event_log_job_id", "event_log", ["job_id"])
    op.create_index("ix_model_usage_job_id", "model_usage", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_model_usage_job_id", table_name="model_usage")
    op.drop_index("ix_event_log_job_id", table_name="event_log")
    op.drop_index("ix_event_log_parent_job", table_name="event_log")
    op.drop_column("event_log", "parent_job")
