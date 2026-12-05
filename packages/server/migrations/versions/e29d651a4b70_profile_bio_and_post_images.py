"""Add profile biography and a single optional post image."""
from alembic import op
import sqlalchemy as sa
revision = 'e29d651a4b70'
down_revision = 'd7a0e3f19b82'
branch_labels = None
depends_on = None

def upgrade():
    if 'bio' not in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('users')}:
        op.add_column('users', sa.Column('bio', sa.String(500), nullable=True))
    op.add_column('posts', sa.Column('media_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_posts_media_id', 'posts', 'media_files', ['media_id'], ['id'], ondelete='RESTRICT')
    op.create_index('ix_posts_media_id', 'posts', ['media_id'])

def downgrade():
    op.drop_index('ix_posts_media_id', table_name='posts')
    op.drop_constraint('fk_posts_media_id', 'posts', type_='foreignkey')
    op.drop_column('posts', 'media_id')
    if 'avatar_path' not in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('users')}:
        op.drop_column('users', 'bio')
