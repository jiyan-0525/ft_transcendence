"""Add stable public user IDs without replacing numeric primary keys."""
from secrets import token_hex
from alembic import op
import sqlalchemy as sa

revision = 'f30a68c2d971'
down_revision = 'e29d651a4b70'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('public_id', sa.String(19), nullable=True))
    connection = op.get_bind()
    ids = list(connection.execute(sa.text('SELECT id FROM users')).scalars())
    used = set()
    for user_id in ids:
        public_id = 'SN-' + token_hex(8).upper()
        while public_id in used:
            public_id = 'SN-' + token_hex(8).upper()
        used.add(public_id)
        connection.execute(sa.text('UPDATE users SET public_id = :public_id WHERE id = :id'),
                           {'id': user_id, 'public_id': public_id})
    op.alter_column('users', 'public_id', nullable=False)
    op.create_unique_constraint('users_public_id_key', 'users', ['public_id'])


def downgrade():
    op.drop_constraint('users_public_id_key', 'users', type_='unique')
    op.drop_column('users', 'public_id')
