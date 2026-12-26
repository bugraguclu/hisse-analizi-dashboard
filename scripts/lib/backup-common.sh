# shellcheck shell=bash
# backup-common.sh — helpers shared by scripts/backup.sh and scripts/restore.sh.
# Sourced, never executed. Callers set POSTGRES_USER / POSTGRES_DB and use
# `set -o pipefail`; the working directory is the repository root.
#
# Must run on bash 3.2 (macOS) as well as on Ubuntu, with GNU or BSD tools.

# Restore checks only ever create and drop databases with this name shape.
VERIFY_DB_PATTERN='^hisse_verify_[0-9]{8}_[0-9]{6}_[0-9]+$'

# shellcheck disable=SC2034  # used by backup.sh
ISO_PATTERN='[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'

# env_file_value KEY — prints KEY's value from ./.env. The file is read as text
# and never sourced: values such as `6/minute;60/day` are valid for Docker
# Compose but would be run as commands by a shell.
env_file_value() {
  local key="$1" line raw="" value
  [[ -f .env ]] || return 0
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"
    if [[ "$line" == export[[:space:]]* ]]; then
      line="${line#export}"
      line="${line#"${line%%[![:space:]]*}"}"
    fi
    # The last occurrence wins, as in Docker Compose.
    if [[ "$line" == "${key}="* ]]; then
      raw="${line#*=}"
    fi
  done < .env

  value="${raw#"${raw%%[![:space:]]*}"}"
  case "$value" in
    \"*) value="${value#\"}"; value="${value%%\"*}" ;;
    \'*) value="${value#\'}"; value="${value%%\'*}" ;;
    *)
      value="${raw%%[[:space:]]#*}"
      value="${value#"${value%%[![:space:]]*}"}"
      value="${value%"${value##*[![:space:]]}"}"
      ;;
  esac
  printf '%s' "$value"
}

# config_value KEY [DEFAULT] — .env first, then the environment, then DEFAULT.
config_value() {
  local value
  value="$(env_file_value "$1")"
  [[ -n "$value" ]] || value="${!1:-}"
  printf '%s' "${value:-${2:-}}"
}

utc_now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# iso_to_epoch 2026-01-31T04:30:00Z — GNU date first, then BSD date.
iso_to_epoch() {
  date -u -d "$1" +%s 2>/dev/null || date -u -j -f '%Y-%m-%dT%H:%M:%SZ' "$1" +%s 2>/dev/null
}

# stamp_days_ago DAYS — a past time in the format used in backup file names.
stamp_days_ago() {
  date -d "$1 days ago" +%Y%m%d-%H%M%S 2>/dev/null || date -v "-${1}d" +%Y%m%d-%H%M%S 2>/dev/null
}

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum < "$1" | cut -d' ' -f1
  else
    shasum -a 256 < "$1" | cut -d' ' -f1
  fi
}

bytes_in() { wc -c | tr -d '[:space:]'; }
bytes_of() { bytes_in < "$1"; }

# is_complete_dump — reads SQL on stdin. pg_dump writes the marker last, so a
# dump cut short by a crash or a full disk does not have it. Newer versions add
# an \unrestrict line after it, hence a window rather than the very last line.
is_complete_dump() {
  local ending
  ending="$(tail -n 10)" || return 1
  [[ "$ending" == *"PostgreSQL database dump complete"* ]]
}

db_exec() { docker compose exec -T db "$@"; }

# db_query DATABASE SQL
db_query() {
  db_exec psql -X -U "$POSTGRES_USER" -d "$1" -v ON_ERROR_STOP=1 -At -c "$2" </dev/null
}

# create_database NAME — template0 is what pg_dump output expects to start from.
create_database() {
  db_exec createdb -U "$POSTGRES_USER" -T template0 "$1" </dev/null
}

# load_sql DATABASE — SQL on stdin, all or nothing.
load_sql() {
  db_exec psql -X -q -U "$POSTGRES_USER" -d "$1" -v ON_ERROR_STOP=1 --single-transaction >/dev/null
}

# database_bytes NAME — asked through "postgres", which exists on every server.
database_bytes() {
  db_query postgres "SELECT pg_database_size('$1')"
}

# require_free_space BYTES — a new database must not fill the disk the live one
# is on. Does not connect to POSTGRES_DB: it may be the one that is lost.
require_free_space() {
  local data_dir free_kb
  data_dir="$(db_query postgres "SHOW data_directory")" || return 1
  free_kb="$(db_exec df -Pk "$data_dir" </dev/null | awk 'NR == 2 { print $4 }')" || return 1
  if ! [[ "$1" =~ ^[0-9]+$ && "$free_kb" =~ ^[0-9]+$ ]]; then
    echo "Could not read the needed size or the free disk space." >&2
    return 1
  fi
  if (( free_kb <= $1 / 1024 )); then
    echo "Not enough free disk space for a second copy: $((free_kb / 1024)) MB free, more than $(($1 / 1048576)) MB needed." >&2
    return 1
  fi
}

# check_restored_database NAME — the core tables must exist and have rows.
check_restored_database() {
  local result
  result="$(db_query "$1" "
    SELECT coalesce(string_agg(name, ', '), 'ok') FROM (
      SELECT 'alembic_version' AS name WHERE NOT EXISTS (SELECT 1 FROM alembic_version)
      UNION ALL SELECT 'companies' WHERE NOT EXISTS (SELECT 1 FROM companies)
      UNION ALL SELECT 'normalized_events' WHERE NOT EXISTS (SELECT 1 FROM normalized_events)
      UNION ALL SELECT 'price_bars' WHERE NOT EXISTS (SELECT 1 FROM price_bars)
    ) AS empty_tables")" || return 1
  if [[ "$result" != "ok" ]]; then
    echo "Restored database '$1' has empty core tables: ${result:-unknown}" >&2
    return 1
  fi
}

# drop_verify_database NAME — refuses anything but a restore-check database.
drop_verify_database() {
  if ! [[ "$1" =~ $VERIFY_DB_PATTERN ]] || [[ "$1" == "$POSTGRES_DB" ]]; then
    echo "Refusing to drop '$1': not a restore-check database." >&2
    return 1
  fi
  db_exec dropdb -U "$POSTGRES_USER" --if-exists --force "$1" </dev/null
}
