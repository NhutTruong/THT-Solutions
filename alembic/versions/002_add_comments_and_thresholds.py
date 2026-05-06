"""Add comments and thresholds

Revision ID: 002_add_comments_and_thresholds
Revises: 001_initial
Create Date: 2026-02-23 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "002_add_comments_and_thresholds"
down_revision = "001_initial"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return inspector.has_table(name)


def _has_column(table: str, column: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(table):
        return False
    return any(col["name"] == column for col in inspector.get_columns(table))


def upgrade() -> None:
    # Add new columns (safe for existing SQLite)
    if not _has_column("topics", "negative_threshold"):
        op.add_column("topics", sa.Column("negative_threshold", sa.Float(), server_default="0.3"))

    if not _has_column("news_articles", "content_hash"):
        op.add_column("news_articles", sa.Column("content_hash", sa.String(length=64), nullable=True))
        op.create_index("ix_news_articles_content_hash", "news_articles", ["content_hash"], unique=False)

    # Create analysis_history table
    if not _has_table("analysis_history"):
        op.create_table(
            "analysis_history",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=True),
            sa.Column("content", sa.Text(), nullable=True),
            sa.Column("input_text", sa.Text(), nullable=False),
            sa.Column("sentiment", sa.String(length=20), nullable=False, server_default="neutral"),
            sa.Column("sentiment_score", sa.Float(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_analysis_history_user_id", "analysis_history", ["user_id"], unique=False)
        op.create_index("ix_analysis_history_sentiment", "analysis_history", ["sentiment"], unique=False)
        op.create_index("ix_analysis_history_created_at", "analysis_history", ["created_at"], unique=False)

    # Create comments table
    if not _has_table("comments"):
        op.create_table(
            "comments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("news_article_id", sa.Integer(), nullable=False),
            sa.Column("source", sa.String(length=50), nullable=False),
            sa.Column("article_url", sa.String(length=500), nullable=False),
            sa.Column("comment_text", sa.Text(), nullable=False),
            sa.Column("username", sa.String(length=255), nullable=True),
            sa.Column("like_count", sa.Integer(), server_default="0"),
            sa.Column("reply_count", sa.Integer(), server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("sentiment", sa.String(length=20), nullable=False, server_default="neutral"),
            sa.Column("sentiment_score", sa.Float(), nullable=True),
            sa.Column("comment_hash", sa.String(length=64), nullable=False),
            sa.ForeignKeyConstraint(["news_article_id"], ["news_articles.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_comments_news_article_id", "comments", ["news_article_id"], unique=False)
        op.create_index("ix_comments_source", "comments", ["source"], unique=False)
        op.create_index("ix_comments_article_url", "comments", ["article_url"], unique=False)
        op.create_index("ix_comments_created_at", "comments", ["created_at"], unique=False)
        op.create_index("ix_comments_sentiment", "comments", ["sentiment"], unique=False)
        op.create_index("ix_comments_comment_hash", "comments", ["comment_hash"], unique=False)


def downgrade() -> None:
    # Drop comments
    if _has_table("comments"):
        op.drop_index("ix_comments_comment_hash", table_name="comments")
        op.drop_index("ix_comments_sentiment", table_name="comments")
        op.drop_index("ix_comments_created_at", table_name="comments")
        op.drop_index("ix_comments_article_url", table_name="comments")
        op.drop_index("ix_comments_source", table_name="comments")
        op.drop_index("ix_comments_news_article_id", table_name="comments")
        op.drop_table("comments")

    # Drop analysis_history
    if _has_table("analysis_history"):
        op.drop_index("ix_analysis_history_created_at", table_name="analysis_history")
        op.drop_index("ix_analysis_history_sentiment", table_name="analysis_history")
        op.drop_index("ix_analysis_history_user_id", table_name="analysis_history")
        op.drop_table("analysis_history")

    # Drop added columns if exist
    if _has_column("news_articles", "content_hash"):
        op.drop_index("ix_news_articles_content_hash", table_name="news_articles")
        op.drop_column("news_articles", "content_hash")

    if _has_column("topics", "negative_threshold"):
        op.drop_column("topics", "negative_threshold")
