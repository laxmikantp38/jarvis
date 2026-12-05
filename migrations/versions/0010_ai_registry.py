"""The AI Control Center: providers, models and per-employee model lists.

Additive only. Keys are never stored here; a provider names the credential
(`secret_name`) that lives in the OS keychain.

Revision ID: 0010
Revises: 0009
Created: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_provider",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("base_url", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("secret_name", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "ai_model",
        sa.Column("ref", sa.String(length=180), primary_key=True),
        sa.Column("provider_id", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=140), nullable=False),
        sa.Column("label", sa.String(length=96), nullable=False, server_default=""),
        sa.Column("capabilities", sa.String(length=96), nullable=False),
        sa.Column("price_in", sa.Float(), nullable=True),
        sa.Column("price_out", sa.Float(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_ai_model_provider_id", "ai_model", ["provider_id"])
    op.create_table(
        "ai_assignment",
        sa.Column("member", sa.String(length=32), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("model_ref", sa.String(length=180), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("ai_assignment")
    op.drop_table("ai_model")
    op.drop_table("ai_provider")
