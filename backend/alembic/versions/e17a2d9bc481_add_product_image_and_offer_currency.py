"""add product image and offer currency fields

Revision ID: e17a2d9bc481
Revises: c31d9b86a12e
Create Date: 2026-11-17
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e17a2d9bc481"
down_revision: str | Sequence[str] | None = "c31d9b86a12e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("products", sa.Column("image_url", sa.String(length=1000), nullable=True))
    op.add_column(
        "product_offers",
        sa.Column("currency", sa.String(length=3), server_default="TND", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("product_offers", "currency")
    op.drop_column("products", "image_url")
