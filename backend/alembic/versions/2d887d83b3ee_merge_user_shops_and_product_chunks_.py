"""merge user_shops and product_chunks heads

Revision ID: 2d887d83b3ee
Revises: ddf025668022, e5a1c7d3b942
Create Date: 2026-11-17 17:13:39.635404

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2d887d83b3ee'
down_revision: Union[str, Sequence[str], None] = ('ddf025668022', 'e5a1c7d3b942')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
