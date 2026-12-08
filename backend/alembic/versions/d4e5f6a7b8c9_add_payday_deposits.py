"""add payday_deposits table

Revision ID: d4e5f6a7b8c9
Revises: c94e8f12a301
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c94e8f12a301"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payday_deposits",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("payday_amount", sa.Numeric(12, 3), nullable=False),
        sa.Column("savings_deducted", sa.Numeric(12, 3), nullable=False),
        sa.Column("instalments_deducted", sa.Numeric(12, 3), nullable=False),
        sa.Column("net_amount", sa.Numeric(12, 3), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("wallet_transaction_id", sa.Integer(), nullable=True),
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
            "month BETWEEN 1 AND 12",
            name=op.f("ck_payday_deposits_payday_month_range"),
        ),
        sa.CheckConstraint(
            "payday_amount > 0",
            name=op.f("ck_payday_deposits_payday_amount_positive"),
        ),
        sa.CheckConstraint(
            "savings_deducted >= 0",
            name=op.f("ck_payday_deposits_savings_deducted_nonnegative"),
        ),
        sa.CheckConstraint(
            "instalments_deducted >= 0",
            name=op.f("ck_payday_deposits_instalments_deducted_nonnegative"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_payday_deposits_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["wallet_transaction_id"],
            ["wallet_transactions.id"],
            name=op.f("fk_payday_deposits_wallet_transaction_id_wallet_transactions"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payday_deposits")),
        sa.UniqueConstraint(
            "user_id",
            "year",
            "month",
            name=op.f("uq_payday_deposits_user_month"),
        ),
    )
    op.create_index(
        op.f("ix_payday_deposits_user_id"),
        "payday_deposits",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_payday_deposits_wallet_transaction_id"),
        "payday_deposits",
        ["wallet_transaction_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_payday_deposits_wallet_transaction_id"),
        table_name="payday_deposits",
    )
    op.drop_index(
        op.f("ix_payday_deposits_user_id"),
        table_name="payday_deposits",
    )
    op.drop_table("payday_deposits")
