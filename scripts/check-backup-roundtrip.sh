#!/usr/bin/env bash
# check-backup-roundtrip.sh — backs up, test-restores and restores a scratch
# database with the real backup.sh and restore.sh, then compares the copy with
# the original. Used by CI; it needs a PostgreSQL server, not the compose stack.
#
# Usage:
#   scripts/check-backup-roundtrip.sh <template_db>
#
#   template_db   A migrated database without data (alembic upgrade head). It is
#                 only read.
#
# The backup scripts call `docker compose exec -T db ...`. Here a stand-in for
# docker runs those commands in the container PG_CONTAINER, or directly on this
# machine (PGHOST, PGPORT, ...) when PG_CONTAINER is empty. PGUSER must be a
# superuser (default: hisse).
#
# Creates and drops databases named hisse_roundtrip_*, and like every backup.sh
# run drops unused hisse_verify_* ones. The scripts run from a temporary copy, so
# this checkout's .env and backups are not touched. The encrypted off-site copy
# is not covered.

set -euo pipefail

TEMPLATE_DB="${1:?usage: check-backup-roundtrip.sh <template_db>}"
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

export PGUSER="${PGUSER:-hisse}"
export PG_CONTAINER="${PG_CONTAINER:-}"
SOURCE_DB="hisse_roundtrip_src_$$"
RESTORED_DB="hisse_roundtrip_new_$$"
WORK_DIR="$(mktemp -d)"

mkdir -p "${WORK_DIR}/repo/scripts/lib" "${WORK_DIR}/bin"
cp scripts/backup.sh scripts/restore.sh "${WORK_DIR}/repo/scripts/"
cp scripts/lib/backup-common.sh "${WORK_DIR}/repo/scripts/lib/"
# The rate limit line is not valid shell; reading .env must cope with it.
cat > "${WORK_DIR}/repo/.env" <<ENV
POSTGRES_USER=${PGUSER}
POSTGRES_DB=${SOURCE_DB}
ASSISTANT_RATE_LIMIT=6/minute;60/day
BACKUP_VERIFY=always
ENV

REAL_DOCKER="$(command -v docker || true)"
export REAL_DOCKER
cat > "${WORK_DIR}/bin/docker" <<'SHIM'
#!/usr/bin/env bash
[[ "$1 $2 $3 $4" == "compose exec -T db" ]] || { echo "unexpected: docker $*" >&2; exit 99; }
shift 4
[[ -n "$PG_CONTAINER" ]] || exec "$@"
exec "$REAL_DOCKER" exec -i "$PG_CONTAINER" "$@"
SHIM
chmod +x "${WORK_DIR}/bin/docker"
export PATH="${WORK_DIR}/bin:${PATH}"

db() { docker compose exec -T db "$@"; }

die() {
  echo "FAILED: $*" >&2
  exit 1
}

finish() {
  local rc=$?
  trap - EXIT
  db dropdb -U "$PGUSER" --if-exists --force "$SOURCE_DB" </dev/null || rc=1
  db dropdb -U "$PGUSER" --if-exists --force "$RESTORED_DB" </dev/null || rc=1
  rm -rf "$WORK_DIR"
  exit "$rc"
}
trap finish EXIT

# Schema and rows as SQL, without the random token newer pg_dump versions add.
plain_dump() {
  db pg_dump -U "$PGUSER" -d "$1" --no-owner --no-privileges </dev/null \
    | sed -E '/^\\(un)?restrict /d' > "$2"
}

echo "== Preparing ${SOURCE_DB}"
db createdb -U "$PGUSER" -T template0 "$SOURCE_DB" </dev/null
# Copied through a dump, not with createdb -T: PostgreSQL rewrites some CHECK
# expressions on the first restore, which would look like a difference below.
plain_dump "$TEMPLATE_DB" "${WORK_DIR}/template.sql"
db psql -X -q -U "$PGUSER" -d "$SOURCE_DB" -v ON_ERROR_STOP=1 --single-transaction < "${WORK_DIR}/template.sql" >/dev/null
# One company, one disclosure and enough price rows to make the dump non-trivial.
db psql -X -q -U "$PGUSER" -d "$SOURCE_DB" -v ON_ERROR_STOP=1 --single-transaction <<'SQL'
INSERT INTO companies (id, ticker, legal_name, display_name, is_active)
VALUES (gen_random_uuid(), 'DENEME', 'Örnek Şirket A.Ş.', E'Örnek; ''tırnak'', $1 ve \\ters\tsekme', true);
INSERT INTO sources (id, code, name, kind, poll_interval_seconds, enabled)
VALUES (gen_random_uuid(), 'deneme', 'Deneme', (enum_range(NULL::sourcekind))[1], 60, true);
INSERT INTO raw_events (id, source_id, company_id, content_hash)
SELECT gen_random_uuid(), s.id, c.id, 'deneme' FROM sources s, companies c WHERE s.code = 'deneme' AND c.ticker = 'DENEME';
INSERT INTO normalized_events (id, raw_event_id, company_id, event_type, title, body_text, published_at,
                               source_code, severity, is_notifiable, dedup_key)
SELECT gen_random_uuid(), id, company_id, (enum_range(NULL::eventtype))[1], 'Özel durum açıklaması',
       E'İlk satır\nIğdır, çöğüş', now(), 'deneme', (enum_range(NULL::severity))[1], false, 'deneme'
FROM raw_events WHERE content_hash = 'deneme';
INSERT INTO price_bars (id, symbol, company_id, bar_date, close, source)
SELECT gen_random_uuid(), 'DENEME', c.id, date '2020-01-01' + n, 10 + n / 100.0, 'deneme'
FROM companies c, generate_series(1, 2000) n WHERE c.ticker = 'DENEME';
SQL

# As if an earlier restore check had been killed. Without flock (macOS) backup.sh
# leaves such databases alone.
if command -v flock >/dev/null 2>&1; then
  db createdb -U "$PGUSER" "hisse_verify_20200101_000000_$$" </dev/null
fi

echo "== Backup with restore check"
"${WORK_DIR}/repo/scripts/backup.sh" "${WORK_DIR}/backups" 14
cat "${WORK_DIR}/backups/status.json"
grep -q '"ok": true' "${WORK_DIR}/backups/status.json" || die "status.json does not report success"
grep -q '"last_verify_success": "' "${WORK_DIR}/backups/status.json" || die "the restore check did not run"
backups=("${WORK_DIR}/backups/${SOURCE_DB}"-*.sql.gz)
[[ "${#backups[@]}" -eq 1 && -f "${backups[0]}" ]] || die "expected exactly one backup file"

echo "== Restore into a new database"
"${WORK_DIR}/repo/scripts/restore.sh" --yes --target-db "$RESTORED_DB" "${backups[0]}"
plain_dump "$SOURCE_DB" "${WORK_DIR}/source.sql"
plain_dump "$RESTORED_DB" "${WORK_DIR}/restored.sql"
cmp "${WORK_DIR}/source.sql" "${WORK_DIR}/restored.sql" || die "the restored database differs from the original"

echo "== A filled database must be refused"
if "${WORK_DIR}/repo/scripts/restore.sh" --yes "${backups[0]}"; then
  die "restore.sh wrote into a database that already has tables"
fi

left="$(db psql -X -At -U "$PGUSER" -d "$SOURCE_DB" -c \
  "SELECT count(*) FROM pg_database WHERE datname LIKE 'hisse\_verify\_%'" </dev/null)"
[[ "$left" == "0" ]] || die "a restore-check database was left behind"

echo "Round trip passed."
