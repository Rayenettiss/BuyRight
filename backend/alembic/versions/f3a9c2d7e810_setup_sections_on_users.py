"""setup sections: finished_at and skipped on users, drop onboarding_progress

Onboarding completion is now computed from the saved data (4 sections), so the
per-step confirmation table is no longer needed. Users who had confirmed a
step had been through the wizard: they keep a finished date.

Revision ID: f3a9c2d7e810
Revises: e45b8109d201
Create Date: 2026-11-17
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "f3a9c2d7e810"
down_revision: str | Sequence[str] | None = "e45b8109d201"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("onboarding_finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "onboarding_skipped",
            postgresql.ARRAY(sa.String(length=20)),
            server_default="{}",
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE users SET onboarding_finished_at = now() "
        "WHERE setup_completed OR id IN (SELECT user_id FROM onboarding_progress)"
    )
    op.drop_index(op.f("ix_onboarding_progress_user_id"), table_name="onboarding_progress")
    op.drop_table("onboarding_progress")


def downgrade() -> None:
    op.create_table(
        "onboarding_progress",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("step_key", sa.String(length=20), nullable=False),
        sa.Column("is_confirmed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_signature", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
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
            ["user_id"], ["users.id"],
            name=op.f("fk_onboarding_progress_user_id_users"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_onboarding_progress")),
        sa.UniqueConstraint("user_id", "step_key", name=op.f("uq_onboarding_progress_user_step")),
    )
    op.create_index(op.f("ix_onboarding_progress_user_id"), "onboarding_progress", ["user_id"], unique=False)
    op.drop_column("users", "onboarding_skipped")
    op.drop_column("users", "onboarding_finished_at")
