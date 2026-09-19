"""Content items, their per-platform copy, and measured performance.

Copy is its own table rather than a blob on the item, because the invariant
worth enforcing is one row per platform per item: reusing a single text across
three platforms is the failure mode this whole epic exists to prevent, and a
unique constraint says so more durably than a docstring.

Revision ID: 0008
Revises: 0007
Created: 2026-09-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "content_item",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("idea", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False, server_default="idea"),
        sa.Column(
            "content_format",
            sa.String(length=16),
            nullable=False,
            server_default="talking head",
        ),
        sa.Column("concept", sa.Text(), nullable=False, server_default=""),
        sa.Column("footage_ref", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("thumbnail_idea", sa.Text(), nullable=False, server_default=""),
        sa.Column("publish_on", sa.Date(), nullable=True),
        sa.Column("platforms", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("learnings", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index("ix_content_publish_on", "content_item", ["publish_on"])
    op.create_index("ix_content_stage", "content_item", ["stage"])

    op.create_table(
        "content_copy",
        sa.Column(
            "item_id",
            sa.String(length=36),
            sa.ForeignKey("content_item.id"),
            primary_key=True,
        ),
        sa.Column("platform", sa.String(length=16), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("hook", sa.Text(), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("tags", sa.Text(), nullable=False, server_default=""),
        sa.Column("caption", sa.Text(), nullable=False, server_default=""),
    )

    op.create_table(
        "content_performance",
        sa.Column(
            "item_id",
            sa.String(length=36),
            sa.ForeignKey("content_item.id"),
            primary_key=True,
        ),
        sa.Column("platform", sa.String(length=16), primary_key=True),
        sa.Column("measured_on", sa.Date(), nullable=False),
        sa.Column("views", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("watch_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("likes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("comments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("shares", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("saves", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("followers_gained", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("revenue_paise", sa.BigInteger(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("content_performance")
    op.drop_table("content_copy")
    op.drop_table("content_item")
