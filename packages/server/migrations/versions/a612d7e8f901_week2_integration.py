"""Merge media-storage, #29 interactions and #31 chat; add durable notifications.
Original interaction/chat revision identifiers are retained, so later merges
must not create those tables a second time. No existing data is dropped.
"""
from alembic import op
import sqlalchemy as sa
revision = 'a612d7e8f901'
down_revision = ('f30a68c2d971', '0018c3a50d0a', 'ba301ac8e475')
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        'notifications',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('recipient_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(32), nullable=False),
        sa.Column('resource_id', sa.Integer(), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_notifications_recipient_id_id', 'notifications', ['recipient_id', 'id'])

def downgrade():
    op.drop_table('notifications')
