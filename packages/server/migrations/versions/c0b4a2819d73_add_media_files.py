"""Add shared image storage metadata.

Revision ID: c0b4a2819d73
Revises: 8e808924404d
"""
from alembic import op
import sqlalchemy as sa

revision = "c0b4a2819d73"
down_revision = "8e808924404d"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "media_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("storage_key", sa.String(64), nullable=False, unique=True),
        sa.Column("content_type", sa.String(32), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("size_bytes > 0", name="ck_media_files_size"),
        sa.CheckConstraint("width > 0 AND height > 0", name="ck_media_files_dimensions"),
        sa.CheckConstraint("content_type IN ('image/jpeg', 'image/png', 'image/webp')", name="ck_media_files_type"),
    )
    op.create_index("ix_media_files_owner_id", "media_files", ["owner_id"])


def downgrade():
    op.drop_index("ix_media_files_owner_id", table_name="media_files")
    op.drop_table("media_files")
