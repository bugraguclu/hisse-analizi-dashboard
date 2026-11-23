"""Hot-path indexes for quality checks and market/fundamentals freshness queries.

Revision ID: 027
Revises: 026
"""

from alembic import op

revision = "027"
down_revision = "026"
branch_labels = None
depends_on = None

_INDEXES: tuple[tuple[str, str, list[str]], ...] = (
    ("ix_price_bars_interval_date", "price_bars", ["interval", "bar_date"]),
    ("ix_data_quality_checks_name_subject_time", "data_quality_checks", ["check_name", "subject", "checked_at"]),
    ("ix_financial_statements_fetched_at", "financial_statements", ["fetched_at"]),
)


def upgrade() -> None:
    for name, table, columns in _INDEXES:
        op.create_index(name, table, columns, unique=False)


def downgrade() -> None:
    for name, table, _columns in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
