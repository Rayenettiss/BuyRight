"""shop reader kind and who added a shop

Revision ID: d8b3f1a26c45
Revises: a7c3e91b5d24
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d8b3f1a26c45"
down_revision: str | Sequence[str] | None = "a7c3e91b5d24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "shops",
        sa.Column("reader", sa.String(length=20), server_default="BUILTIN", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_shops_shop_reader"), "shops", "reader IN ('BUILTIN', 'WEB_CATALOG')"
    )
    op.add_column("shops", sa.Column("added_by_user_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_shops_added_by_user_id_users"),
        "shops",
        "users",
        ["added_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_shops_added_by_user_id"), "shops", ["added_by_user_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_shops_added_by_user_id"), table_name="shops")
    op.drop_constraint(op.f("fk_shops_added_by_user_id_users"), "shops", type_="foreignkey")
    op.drop_column("shops", "added_by_user_id")
    op.drop_constraint(op.f("ck_shops_shop_reader"), "shops", type_="check")
    op.drop_column("shops", "reader")
