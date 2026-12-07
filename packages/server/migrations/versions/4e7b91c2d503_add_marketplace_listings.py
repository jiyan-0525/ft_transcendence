"""Add marketplace listings and listing media attachments.

Revision ID: 4e7b91c2d503
Revises: e904b1f307a2
"""
from alembic import op
import sqlalchemy as sa

revision = '4e7b91c2d503'
down_revision = 'e904b1f307a2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'listings',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('seller_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('title', sa.String(length=120), nullable=False),
        sa.Column('description', sa.String(length=2000), nullable=False),
        sa.Column('price_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), server_default='EUR', nullable=False),
        sa.Column('category', sa.String(length=32), nullable=False),
        sa.Column('condition', sa.String(length=16), nullable=False),
        sa.Column('location', sa.String(length=120), nullable=True),
        sa.Column('status', sa.String(length=16), server_default='AVAILABLE', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('price_cents >= 0 AND price_cents <= 100000000', name='ck_listings_price_cents'),
        sa.CheckConstraint("currency IN ('EUR', 'USD', 'GBP')", name='ck_listings_currency'),
        sa.CheckConstraint(
            "category IN ('electronics', 'books', 'furniture', 'clothing', 'sports', 'musical_instruments', 'other')",
            name='ck_listings_category',
        ),
        sa.CheckConstraint("condition IN ('new', 'like_new', 'good', 'fair')", name='ck_listings_condition'),
        sa.CheckConstraint("status IN ('AVAILABLE', 'RESERVED', 'SOLD')", name='ck_listings_status'),
    )
    op.create_index(op.f('ix_listings_seller_id'), 'listings', ['seller_id'], unique=False)
    op.create_index('ix_listings_status_category_price', 'listings', ['status', 'category', 'price_cents'], unique=False)
    op.create_index('ix_listings_created_at_id', 'listings', ['created_at', 'id'], unique=False)

    op.create_table(
        'listing_media',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('listing_id', sa.Integer(), sa.ForeignKey('listings.id', ondelete='CASCADE'), nullable=False),
        sa.Column(
            'media_id',
            sa.Integer(),
            sa.ForeignKey('media_files.id', name='fk_listing_media_media_id', ondelete='RESTRICT'),
            nullable=False,
        ),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.CheckConstraint('position >= 0', name='ck_listing_media_position'),
        sa.UniqueConstraint('listing_id', 'media_id', name='uq_listing_media_pair'),
        sa.UniqueConstraint('listing_id', 'position', name='uq_listing_media_position'),
    )
    op.create_index(op.f('ix_listing_media_listing_id'), 'listing_media', ['listing_id'], unique=False)
    op.create_index(op.f('ix_listing_media_media_id'), 'listing_media', ['media_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_listing_media_media_id'), table_name='listing_media')
    op.drop_index(op.f('ix_listing_media_listing_id'), table_name='listing_media')
    op.drop_table('listing_media')
    op.drop_index('ix_listings_created_at_id', table_name='listings')
    op.drop_index('ix_listings_status_category_price', table_name='listings')
    op.drop_index(op.f('ix_listings_seller_id'), table_name='listings')
    op.drop_table('listings')
