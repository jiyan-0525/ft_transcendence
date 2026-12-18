"""merge feed and article comments

Revision ID: d123be60aba7
Revises: 71cd9e582a40, f12a67b83c90
Create Date: 2026-12-15 15:06:40.596701

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd123be60aba7'
down_revision: Union[str, Sequence[str], None] = ('71cd9e582a40', 'f12a67b83c90')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
