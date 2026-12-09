"""AI importance (triage) of KAP disclosures.

* ``triage_json``: the verdict that set ``severity`` — ``{"v", "source": "ai"|"form",
  "model", "severity", "summary", "rule_severity"}``; NULL = the keyword rules decided.
* ``triaged_at`` / ``triage_attempts``: the triage worker's queue bookkeeping
  (src/workers/triage_worker.py).

Plain nullable / defaulted columns: no table rewrite, instant on PostgreSQL 11+.

Revision ID: 029
Revises: 028
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "029"
down_revision = "028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '15s'")
    op.add_column("normalized_events", sa.Column("triage_json", postgresql.JSONB(), nullable=True))
    op.add_column("normalized_events", sa.Column("triaged_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "normalized_events",
        sa.Column("triage_attempts", sa.SmallInteger(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("normalized_events", "triage_attempts")
    op.drop_column("normalized_events", "triaged_at")
    op.drop_column("normalized_events", "triage_json")
