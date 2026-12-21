"""merge admin deletion and article comments

Revision ID: a727f8e0d8e0
Revises: a6c28f310d92, d123be60aba7
Create Date: 2026-12-18 16:20:54.505000

"""
from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = 'a727f8e0d8e0'
down_revision: Union[str, Sequence[str], None] = ('a6c28f310d92', 'd123be60aba7')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
