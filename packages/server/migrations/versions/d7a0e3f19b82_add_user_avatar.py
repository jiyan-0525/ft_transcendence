"""Bind uploaded images as user avatars."""
from alembic import op
import sqlalchemy as sa

revision = 'd7a0e3f19b82'
down_revision = 'c0b4a2819d73'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('avatar_media_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_users_avatar_media_id', 'users', 'media_files', ['avatar_media_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_users_avatar_media_id', 'users', ['avatar_media_id'])


def downgrade():
    op.drop_index('ix_users_avatar_media_id', table_name='users')
    op.drop_constraint('fk_users_avatar_media_id', 'users', type_='foreignkey')
    op.drop_column('users', 'avatar_media_id')
