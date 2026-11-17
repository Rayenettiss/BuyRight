"""add product_chunks for the embedding pipeline

Revision ID: e5a1c7d3b942
Revises: d04f860ae132
Create Date: 2026-11-17
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e5a1c7d3b942"
down_revision: str | Sequence[str] | None = "d04f860ae132"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("chunk_idx", sa.Integer(), nullable=False),
        sa.Column("chunk_type", sa.String(length=20), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding_model", sa.String(length=200), nullable=True),
        sa.Column("embedded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_chunks_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_chunks")),
        sa.UniqueConstraint(
            "product_id", "chunk_idx", name=op.f("uq_product_chunks_product_idx")
        ),
    )
    op.create_index(
        op.f("ix_product_chunks_product_id"),
        "product_chunks",
        ["product_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_product_chunks_product_id"), table_name="product_chunks")
    op.drop_table("product_chunks")
