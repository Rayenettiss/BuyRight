"""add seeded product catalog tables

Revision ID: c31d9b86a12e
Revises: b02c0717c0f4
Create Date: 2026-11-16
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c31d9b86a12e"
down_revision: str | Sequence[str] | None = "b02c0717c0f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shops",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("slug", sa.String(60), nullable=False),
        sa.Column("base_url", sa.String(500), nullable=False),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shops")),
        sa.UniqueConstraint("domain", name=op.f("uq_shops_domain")),
    )
    op.create_index(op.f("ix_shops_slug"), "shops", ["slug"], unique=True)
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("catalog_key", sa.String(160), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("brand", sa.String(100), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("specifications", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_products_name_nonempty")),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name=op.f("fk_products_category_id_categories"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
    )
    op.create_index(op.f("ix_products_catalog_key"), "products", ["catalog_key"], unique=True)
    op.create_index(op.f("ix_products_name"), "products", ["name"], unique=False)
    op.create_index(op.f("ix_products_brand"), "products", ["brand"], unique=False)
    op.create_index(op.f("ix_products_category_id"), "products", ["category_id"], unique=False)
    op.create_table(
        "product_offers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("shop_id", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(160), nullable=False),
        sa.Column("price", sa.Numeric(12, 3), nullable=False),
        sa.Column("product_url", sa.String(1000), nullable=False),
        sa.Column("availability", sa.String(40), server_default="unknown", nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("price >= 0", name=op.f("ck_product_offers_price_nonnegative")),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name=op.f("fk_product_offers_product_id_products"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["shop_id"], ["shops.id"], name=op.f("fk_product_offers_shop_id_shops"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_offers")),
        sa.UniqueConstraint("shop_id", "external_id", name=op.f("uq_product_offers_shop_external_id")),
    )
    op.create_index(op.f("ix_product_offers_product_id"), "product_offers", ["product_id"], unique=False)
    op.create_index(op.f("ix_product_offers_shop_id"), "product_offers", ["shop_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_product_offers_shop_id"), table_name="product_offers")
    op.drop_index(op.f("ix_product_offers_product_id"), table_name="product_offers")
    op.drop_table("product_offers")
    op.drop_index(op.f("ix_products_category_id"), table_name="products")
    op.drop_index(op.f("ix_products_brand"), table_name="products")
    op.drop_index(op.f("ix_products_name"), table_name="products")
    op.drop_index(op.f("ix_products_catalog_key"), table_name="products")
    op.drop_table("products")
    op.drop_index(op.f("ix_shops_slug"), table_name="shops")
    op.drop_table("shops")
