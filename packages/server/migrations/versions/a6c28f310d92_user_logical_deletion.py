"""Track logical account deletion without removing retained data."""
from alembic import op
import sqlalchemy as sa
revision = 'a6c28f310d92'
down_revision = 'f12a67b83c90'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('users', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint('ck_users_deleted_inactive', 'users', 'deleted_at IS NULL OR NOT is_active')

def downgrade():
    op.drop_constraint('ck_users_deleted_inactive', 'users', type_='check')
    op.drop_column('users', 'deleted_at')
