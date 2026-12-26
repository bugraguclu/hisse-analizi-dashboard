"""Migration 032: an index build that was interrupted is repeated from scratch."""

import importlib.util
import io
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations

_PATH = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "032_data_platform_indexes.py"


def test_each_index_is_dropped_before_it_is_built():
    spec = importlib.util.spec_from_file_location("migration_032", _PATH)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    sql = io.StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": sql})
    with Operations.context(context):
        migration.upgrade()

    statements = [line for line in sql.getvalue().splitlines() if "INDEX" in line]
    assert len(statements) == 2 * len(migration._INDEXES)
    for position, (name, table, _columns) in enumerate(migration._INDEXES):
        drop, create = statements[2 * position : 2 * position + 2]
        assert drop == f"DROP INDEX CONCURRENTLY IF EXISTS {name};"
        assert create.startswith(f"CREATE INDEX CONCURRENTLY {name} ON {table} ")
