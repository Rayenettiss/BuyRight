"""add user shops

Revision ID: ddf025668022
Revises: d04f860ae132
Create Date: 2026-11-17 15:33:53.946813

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ddf025668022'
down_revision: Union[str, Sequence[str], None] = 'd04f860ae132'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "user_shops",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("shop_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["shop_id"], ["shops.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "shop_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("user_shops")