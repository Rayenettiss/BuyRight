"""monthly limit can be switched off

Revision ID: b8d4f0e62a31
Revises: a7c3e9d51f20
Create Date: 2026-12-08
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b8d4f0e62a31"
down_revision: str | Sequence[str] | None = "a7c3e9d51f20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_budgets_monthly_limit_mode_valid"), "budgets", type_="check")
    op.create_check_constraint(
        op.f("ck_budgets_monthly_limit_mode_valid"),
        "budgets",
        "monthly_limit_mode IN ('off', 'fixed', 'percent')",
    )


def downgrade() -> None:
    # A switched-off limit becomes a fixed one again (its amount was kept).
    op.execute("UPDATE budgets SET monthly_limit_mode = 'fixed' WHERE monthly_limit_mode = 'off'")
    op.drop_constraint(op.f("ck_budgets_monthly_limit_mode_valid"), "budgets", type_="check")
    op.create_check_constraint(
        op.f("ck_budgets_monthly_limit_mode_valid"),
        "budgets",
        "monthly_limit_mode IN ('fixed', 'percent')",
    )
