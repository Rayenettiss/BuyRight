"""payday deposits record the fixed expenses

Revision ID: c2f7a9d4e613
Revises: b8d4f0e62a31
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2f7a9d4e613"
down_revision: str | Sequence[str] | None = "b8d4f0e62a31"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "payday_deposits",
        sa.Column(
            "fixed_expenses_deducted",
            sa.Numeric(12, 3),
            server_default="0",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_payday_deposits_fixed_expenses_deducted_nonnegative"),
        "payday_deposits",
        "fixed_expenses_deducted >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_payday_deposits_fixed_expenses_deducted_nonnegative"),
        "payday_deposits",
        type_="check",
    )
    op.drop_column("payday_deposits", "fixed_expenses_deducted")
