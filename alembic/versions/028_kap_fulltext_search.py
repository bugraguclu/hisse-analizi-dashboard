"""Full-text search over KAP disclosure texts + background content prefetch bookkeeping.

* ``fold_tr(text)``: Turkish case/diacritic folding in SQL (same as Python's
  ``fold_turkish``), immutable so a generated column can use it.
* ``normalized_events.search_tsv``: generated tsvector of title (A), KAP summary (B) and
  the full text incl. PDF attachments (C), with a GIN index. PostgreSQL keeps it current
  on every write, so no code path has to remember to re-index.
* ``content_attempts`` / ``content_attempted_at``: the content worker's retry bookkeeping.

Adding a STORED generated column rewrites ``normalized_events`` once (exclusive lock for
the rewrite, bounded by lock_timeout while waiting for it). The GIN index is built
CONCURRENTLY. The migration can be re-run after a partial failure.

Revision ID: 028
Revises: 026
"""

from alembic import op

revision = "028"
down_revision = "026"
branch_labels = None
depends_on = None

FOLD_TR_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION fold_tr(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
AS $$ SELECT lower(translate(t, 'ÇĞİIÖŞÜÂÎÛçğıöşüâîû' || chr(775), 'cgiiosuaiucgiosuaiu')) $$
"""

SEARCH_TSV_EXPRESSION = (
    "setweight(to_tsvector('simple'::regconfig, fold_tr(coalesce(title, ''))), 'A') || "
    "setweight(to_tsvector('simple'::regconfig, fold_tr(coalesce(excerpt, ''))), 'B') || "
    "setweight(to_tsvector('simple'::regconfig, fold_tr(coalesce(body_text, ''))), 'C')"
)


def upgrade() -> None:
    # Fail fast instead of queueing every reader behind the table rewrite; re-running
    # after a failure is safe (IF NOT EXISTS everywhere, the index is rebuilt).
    op.execute("SET LOCAL lock_timeout = '15s'")
    op.execute(FOLD_TR_FUNCTION_SQL)
    # One ALTER, so the table is rewritten once for the generated column.
    op.execute(
        "ALTER TABLE normalized_events "
        "ADD COLUMN IF NOT EXISTS content_attempts smallint NOT NULL DEFAULT 0, "
        "ADD COLUMN IF NOT EXISTS content_attempted_at timestamptz, "
        f"ADD COLUMN IF NOT EXISTS search_tsv tsvector GENERATED ALWAYS AS ({SEARCH_TSV_EXPRESSION}) STORED"
    )
    with op.get_context().autocommit_block():
        # A CONCURRENTLY build that failed earlier leaves an INVALID index behind.
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_normalized_events_search_tsv")
        op.execute("CREATE INDEX CONCURRENTLY ix_normalized_events_search_tsv ON normalized_events USING gin (search_tsv)")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_normalized_events_search_tsv")
    op.drop_column("normalized_events", "search_tsv")
    op.drop_column("normalized_events", "content_attempted_at")
    op.drop_column("normalized_events", "content_attempts")
    op.execute("DROP FUNCTION IF EXISTS fold_tr(text)")
