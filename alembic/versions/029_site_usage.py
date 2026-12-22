"""Cookieless site usage counter: daily visitors and page views.

Revision ID: 029
Revises: 028
"""

import sqlalchemy as sa
from alembic import op

revision = "029"
down_revision = "028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "site_visits",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("visitor", sa.String(32), primary_key=True),
        sa.Column("is_returning", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pageviews", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("first_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "site_page_views",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("path", sa.String(64), primary_key=True),
        sa.Column("views", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("site_page_views")
    op.drop_table("site_visits")
