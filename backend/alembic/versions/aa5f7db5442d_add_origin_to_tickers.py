"""add origin to tickers

Revision ID: aa5f7db5442d
Revises: 8ec846b31dd5
Create Date: 2026-07-18 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'aa5f7db5442d'
down_revision: Union[str, Sequence[str], None] = '8ec846b31dd5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('tickers', sa.Column('origin', sa.String(), nullable=False, server_default='configured'))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('tickers', 'origin')
