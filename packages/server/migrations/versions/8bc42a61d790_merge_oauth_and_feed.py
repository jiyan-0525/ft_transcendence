"""Merge OAuth and feed shares without changing either migration history.

Both branches descend from the events revision. Keep their published revision
IDs so databases already upgraded along either branch can converge safely.
"""

revision = '8bc42a61d790'
down_revision = ('e3e04c35769e', 'f12a67b83c90')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
