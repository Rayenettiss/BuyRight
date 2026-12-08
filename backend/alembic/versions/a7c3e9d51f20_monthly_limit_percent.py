"""monthly limit as a percentage of what is left each month

Revision ID: a7c3e9d51f20
Revises: d4e5f6a7b8c9
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a7c3e9d51f20"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "budgets",
        sa.Column(
            "monthly_limit_mode", sa.String(10), nullable=False, server_default="fixed"
        ),
    )
    op.add_column("budgets", sa.Column("monthly_limit_percent", sa.Numeric(5, 2), nullable=True))
    op.create_check_constraint(
        op.f("ck_budgets_monthly_limit_mode_valid"),
        "budgets",
        "monthly_limit_mode IN ('fixed', 'percent')",
    )
    op.create_check_constraint(
        op.f("ck_budgets_monthly_limit_percent_range"),
        "budgets",
        "monthly_limit_percent IS NULL OR "
        "(monthly_limit_percent > 0 AND monthly_limit_percent <= 100)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_budgets_monthly_limit_percent_range"), "budgets", type_="check")
    op.drop_constraint(op.f("ck_budgets_monthly_limit_mode_valid"), "budgets", type_="check")
    op.drop_column("budgets", "monthly_limit_percent")
    op.drop_column("budgets", "monthly_limit_mode")
