"""add search history and search results (M6-05)

Revision ID: a7c4e2f91b30
Revises: f3a9c2d7e810
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a7c4e2f91b30"
down_revision: str | Sequence[str] | None = "f3a9c2d7e810"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "search_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "type",
            sa.Enum(
                "TEXT",
                "PHOTO",
                name="search_type",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="TEXT",
            nullable=False,
        ),
        sa.Column("query", sa.String(length=500), nullable=True),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("result_count", sa.Integer(), server_default="0", nullable=False),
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
            "result_count >= 0",
            name=op.f("ck_search_history_result_count_nonneg"),
        ),
        sa.CheckConstraint(
            "length(trim(label)) > 0",
            name=op.f("ck_search_history_label_nonempty"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_search_history_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_search_history_category_id_categories"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_history")),
    )
    op.create_index(
        op.f("ix_search_history_user_id"),
        "search_history",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "search_results",
        sa.Column("search_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("price_at_search", sa.Numeric(12, 3), nullable=True),
        sa.CheckConstraint("rank >= 1", name=op.f("ck_search_results_rank_positive")),
        sa.ForeignKeyConstraint(
            ["search_id"],
            ["search_history.id"],
            name=op.f("fk_search_results_search_id_search_history"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_search_results_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("search_id", "product_id", name=op.f("pk_search_results")),
    )
    op.create_index(
        op.f("ix_search_results_product_id"),
        "search_results",
        ["product_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_search_results_product_id"), table_name="search_results")
    op.drop_table("search_results")
    op.drop_index(op.f("ix_search_history_user_id"), table_name="search_history")
    op.drop_table("search_history")
