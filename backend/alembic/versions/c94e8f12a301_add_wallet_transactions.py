"""add wallet_transactions table

Revision ID: c94e8f12a301
Revises: b81d5f3a2c64
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c94e8f12a301"
down_revision: str | Sequence[str] | None = "b81d5f3a2c64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wallet_transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("amount", sa.Numeric(12, 3), nullable=False),
        sa.Column(
            "counts_toward_limit",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("instalment_id", sa.Integer(), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=False),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_wallet_transactions_amount_positive")),
        sa.CheckConstraint(
            "length(trim(label)) > 0",
            name=op.f("ck_wallet_transactions_label_nonempty"),
        ),
        sa.CheckConstraint(
            "kind IN ('TOP_UP', 'EXPENSE', 'INSTALMENT')",
            name=op.f("ck_wallet_transactions_wallet_operation_type"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_wallet_transactions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["instalment_id"],
            ["instalments.id"],
            name=op.f("fk_wallet_transactions_instalment_id_instalments"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wallet_transactions")),
    )
    op.create_index(
        op.f("ix_wallet_transactions_user_id"),
        "wallet_transactions",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_wallet_transactions_instalment_id"),
        "wallet_transactions",
        ["instalment_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_wallet_transactions_instalment_id"),
        table_name="wallet_transactions",
    )
    op.drop_index(
        op.f("ix_wallet_transactions_user_id"),
        table_name="wallet_transactions",
    )
    op.drop_table("wallet_transactions")
