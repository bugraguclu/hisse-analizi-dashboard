"""Hot-path indexes for quality checks and market/fundamentals freshness queries.

Revision ID: 032
Revises: 031
"""

from alembic import op

revision = "032"
down_revision = "031"
branch_labels = None
depends_on = None

_INDEXES: tuple[tuple[str, str, list[str]], ...] = (
    ("ix_price_bars_interval_date", "price_bars", ["interval", "bar_date"]),
    ("ix_data_quality_checks_name_subject_time", "data_quality_checks", ["check_name", "subject", "checked_at"]),
    ("ix_financial_statements_fetched_at", "financial_statements", ["fetched_at"]),
)


def upgrade() -> None:
    ctx = op.get_context()
    if ctx.dialect.name == "postgresql":
        # CONCURRENTLY: price_bars / data_quality_checks keep taking writes during the build
        # (needs to run outside the migration transaction). An interrupted CONCURRENTLY build
        # leaves an INVALID index behind, so any index of that name is dropped first.
        with ctx.autocommit_block():
            for name, table, columns in _INDEXES:
                op.drop_index(name, table_name=table, postgresql_concurrently=True, if_exists=True)
                op.create_index(name, table, columns, unique=False, postgresql_concurrently=True)
        return
    for name, table, columns in _INDEXES:
        op.create_index(name, table, columns, unique=False)


def downgrade() -> None:
    ctx = op.get_context()
    if ctx.dialect.name == "postgresql":
        with ctx.autocommit_block():
            for name, table, _columns in reversed(_INDEXES):
                op.drop_index(name, table_name=table, postgresql_concurrently=True, if_exists=True)
        return
    for name, table, _columns in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
