"""Allow comments on published articles while preserving existing post comments."""
from alembic import op
import sqlalchemy as sa

revision = "71cd9e582a40"
down_revision = "e3e04c35769e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("comments", sa.Column("article_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_comments_article_id", "comments", "articles", ["article_id"], ["id"],
        ondelete="CASCADE",
    )
    op.alter_column("comments", "post_id", existing_type=sa.Integer(), nullable=True)
    op.create_check_constraint(
        "ck_comments_one_target", "comments",
        "(post_id IS NOT NULL AND article_id IS NULL) OR "
        "(post_id IS NULL AND article_id IS NOT NULL)",
    )
    op.create_index("ix_comments_article_id_id", "comments", ["article_id", "id"])


def downgrade():
    # Never silently erase article discussions to make post_id NOT NULL again.
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM comments WHERE article_id IS NOT NULL)")):
        raise RuntimeError("Archive/export and remove article comments before downgrading this revision.")
    op.drop_index("ix_comments_article_id_id", table_name="comments")
    op.drop_constraint("ck_comments_one_target", "comments", type_="check")
    op.alter_column("comments", "post_id", existing_type=sa.Integer(), nullable=False)
    op.drop_constraint("fk_comments_article_id", "comments", type_="foreignkey")
    op.drop_column("comments", "article_id")
