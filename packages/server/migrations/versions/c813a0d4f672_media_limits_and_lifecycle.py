"""Bound uploads and track the age of unused images.

Revision ID: c813a0d4f672
Revises: a612d7e8f901
"""
from alembic import op
import sqlalchemy as sa

revision = 'c813a0d4f672'
down_revision = 'a612d7e8f901'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('media_files', sa.Column('unreferenced_since', sa.DateTime(timezone=True),
                                         nullable=True, server_default=sa.func.now()))
    op.create_index('ix_media_files_unreferenced_since', 'media_files', ['unreferenced_since'])
    op.execute("""UPDATE media_files m SET unreferenced_since = NULL
        WHERE EXISTS (SELECT 1 FROM users u WHERE u.avatar_media_id = m.id)
           OR EXISTS (SELECT 1 FROM posts p WHERE p.media_id = m.id)""")
    op.create_table('media_upload_windows',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False))


def downgrade():
    op.drop_table('media_upload_windows')
    op.drop_index('ix_media_files_unreferenced_since', table_name='media_files')
    op.drop_column('media_files', 'unreferenced_since')
