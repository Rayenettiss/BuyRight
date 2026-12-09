"""notifications table, notification switches and wishlist watch columns

Revision ID: b4e8c1d7a392
Revises: d8b3f1a26c45
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b4e8c1d7a392"
down_revision: str | Sequence[str] | None = "d8b3f1a26c45"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "type",
            sa.Enum(
                "PRICE_DROP",
                "BACK_IN_STOCK",
                "PAYDAY",
                name="notification_type",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("body", sa.String(length=300), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("link", sa.String(length=300), nullable=True),
        sa.Column("dedupe_key", sa.String(length=120), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_notifications_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_notifications_product_id_products"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_dedupe"),
    )
    op.create_index(op.f("ix_notifications_user_id"), "notifications", ["user_id"])
    op.create_index(
        "ix_notifications_user_id_created_at", "notifications", ["user_id", "created_at"]
    )

    for column in ("notify_price_drop", "notify_back_in_stock", "notify_payday"):
        op.add_column(
            "users",
            sa.Column(column, sa.Boolean(), server_default=sa.text("true"), nullable=False),
        )

    op.add_column(
        "wishlist_items", sa.Column("last_seen_price", sa.Numeric(precision=12, scale=3), nullable=True)
    )
    op.add_column("wishlist_items", sa.Column("last_seen_available", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("wishlist_items", "last_seen_available")
    op.drop_column("wishlist_items", "last_seen_price")
    for column in ("notify_payday", "notify_back_in_stock", "notify_price_drop"):
        op.drop_column("users", column)
    op.drop_index("ix_notifications_user_id_created_at", table_name="notifications")
    op.drop_index(op.f("ix_notifications_user_id"), table_name="notifications")
    op.drop_table("notifications")
