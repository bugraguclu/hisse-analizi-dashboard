"""Compact news store and the daily archive.

News: in ``news_items`` the URL was unique on its own, so a story about two companies
was kept for the first one only. Each row also carried a ~250-character unique index
key, two UUIDs and a ``snippet`` that repeated the headline. It becomes:

* ``news_sources``  — each outlet name once;
* ``news_articles`` — each article once (unique on the MD5 of its URL);
* ``news_mentions`` — which companies an article is about.

Existing rows are moved; ``snippet`` is dropped (it never held more than the title).

``daily_archive``: gzip-compressed daily copies of data the site overwrites
(``src/services/archive.py``).

Revision ID: 031
Revises: 030
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "031"
down_revision = "030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "news_sources",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
    )
    op.create_table(
        "news_articles",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("url_hash", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("source_id", sa.Integer, sa.ForeignKey("news_sources.id"), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "news_mentions",
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "article_id", sa.BigInteger, sa.ForeignKey("news_articles.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.execute(
        """
        INSERT INTO news_sources (name)
        SELECT DISTINCT source_name FROM news_items WHERE source_name IS NOT NULL AND source_name <> ''
        """
    )
    op.execute(
        """
        INSERT INTO news_articles (url_hash, url, title, source_id, published_at, created_at)
        SELECT md5(n.url)::uuid, n.url, n.title, s.id, n.published_at, n.created_at
        FROM news_items n
        LEFT JOIN news_sources s ON s.name = n.source_name
        ORDER BY n.published_at
        """
    )
    op.execute(
        """
        INSERT INTO news_mentions (company_id, article_id, published_at)
        SELECT n.company_id, a.id, a.published_at
        FROM news_items n
        JOIN news_articles a ON a.url_hash = md5(n.url)::uuid
        """
    )
    op.create_index("ix_news_articles_published", "news_articles", ["published_at"])
    op.create_index("ix_news_mentions_company_published", "news_mentions", ["company_id", "published_at"])
    op.drop_table("news_items")

    op.create_table(
        "daily_archive",
        sa.Column("dataset", sa.String(40), primary_key=True),
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("payload", sa.LargeBinary, nullable=False),
        sa.Column("content_hash", sa.String(32), nullable=False),
        sa.Column("row_count", sa.Integer, nullable=False),
        sa.Column("raw_bytes", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    # Already compressed: skip PostgreSQL's own compression attempt.
    op.execute("ALTER TABLE daily_archive ALTER COLUMN payload SET STORAGE EXTERNAL")


def downgrade() -> None:
    op.drop_table("daily_archive")

    op.create_table(
        "news_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("url", sa.String(1024), nullable=False, unique=True),
        sa.Column("snippet", sa.Text, nullable=True),
        sa.Column("source_name", sa.String(200), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    # The old table kept one company per URL: the earliest mention wins.
    op.execute(
        """
        INSERT INTO news_items (id, company_id, title, url, source_name, published_at, created_at)
        SELECT DISTINCT ON (a.id) gen_random_uuid(), m.company_id, a.title, left(a.url, 1024), s.name,
               a.published_at, a.created_at
        FROM news_articles a
        JOIN news_mentions m ON m.article_id = a.id
        LEFT JOIN news_sources s ON s.id = a.source_id
        ORDER BY a.id, m.company_id
        """
    )
    op.create_index("ix_news_published", "news_items", ["company_id", "published_at"])
    op.drop_table("news_mentions")
    op.drop_table("news_articles")
    op.drop_table("news_sources")
