"""add persistent onboarding progress

Revision ID: d04f860ae132
Revises: c31d9b86a12e
Create Date: 2026-11-16
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d04f860ae132"
down_revision: str | Sequence[str] | None = "c31d9b86a12e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "onboarding_progress",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("step_key", sa.String(length=20), nullable=False),
        sa.Column("is_confirmed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_signature", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "step_key IN ('profile', 'income', 'budget', 'preferences', 'expenses', 'instalments')",
            name=op.f("ck_onboarding_progress_step_key_valid"),
        ),
        sa.CheckConstraint(
            "(is_confirmed AND confirmed_at IS NOT NULL AND source_signature IS NOT NULL) "
            "OR (NOT is_confirmed AND confirmed_at IS NULL AND source_signature IS NULL)",
            name=op.f("ck_onboarding_progress_confirmation_consistent"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_onboarding_progress_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_onboarding_progress")),
        sa.UniqueConstraint(
            "user_id",
            "step_key",
            name=op.f("uq_onboarding_progress_user_step"),
        ),
    )
    op.create_index(
        op.f("ix_onboarding_progress_user_id"),
        "onboarding_progress",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_onboarding_progress_user_id"), table_name="onboarding_progress"
    )
    op.drop_table("onboarding_progress")
