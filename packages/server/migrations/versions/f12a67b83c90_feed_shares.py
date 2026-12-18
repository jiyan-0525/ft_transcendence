"""Add live references for article/event shares; preserve existing content."""
from alembic import op
import sqlalchemy as sa

revision = "f12a67b83c90"
down_revision = "e3e04c35769e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shares",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("article_id", sa.Integer(), sa.ForeignKey("articles.id", ondelete="CASCADE")),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("events.id", ondelete="CASCADE")),
        sa.Column("body", sa.String(2000), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("(article_id IS NOT NULL AND event_id IS NULL) OR (article_id IS NULL AND event_id IS NOT NULL)", name="ck_shares_one_target"),
        sa.UniqueConstraint("author_id", "article_id", name="uq_shares_author_article"),
        sa.UniqueConstraint("author_id", "event_id", name="uq_shares_author_event"),
    )
    for column in ("author_id", "article_id", "event_id"):
        op.create_index("ix_shares_" + column, "shares", [column])
    op.create_index("ix_shares_created_at_id", "shares", ["created_at", "id"])


def downgrade() -> None:
    op.drop_table("shares")
