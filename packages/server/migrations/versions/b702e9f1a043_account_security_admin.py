"""Account verification, one-use account tokens, rate limits and admin audit."""
from alembic import op
import sqlalchemy as sa

revision = 'b702e9f1a043'
down_revision = 'a612d7e8f901'
branch_labels = None
depends_on = None


def upgrade():
    # Existing accounts keep access; all future registrations start unverified.
    op.add_column('users', sa.Column('email_verified', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.alter_column('users', 'email_verified', server_default=sa.false())
    op.create_table('account_tokens',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('purpose', sa.String(20), nullable=False),
        sa.Column('target_email', sa.String(254), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True)),
        sa.CheckConstraint("purpose IN ('verify', 'reset', 'email_change')", name='ck_account_tokens_purpose'))
    op.create_index('ix_account_tokens_user_id', 'account_tokens', ['user_id'])
    op.create_table('account_limits',
        sa.Column('bucket', sa.String(64), primary_key=True),
        sa.Column('window_start', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_attempt', sa.DateTime(timezone=True), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False))
    op.create_table('admin_audit',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('target_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('action', sa.String(32), nullable=False),
        sa.Column('changes', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))


def downgrade():
    op.drop_table('admin_audit')
    op.drop_table('account_limits')
    op.drop_table('account_tokens')
    op.drop_column('users', 'email_verified')
