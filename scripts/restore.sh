#!/usr/bin/env bash
# restore.sh — restores a pg_dump backup made by backup.sh, either a local
# .sql.gz file or an encrypted off-site .sql.gz.age file, using the running
# "db" compose service.
#
# Usage:
#   scripts/restore.sh [-y|--yes] [--target-db NAME] [--identity FILE] <backup_file>
#
#   -y, --yes          Skip the confirmation prompt (for non-interactive use).
#   --target-db NAME   Create the new database NAME and restore into it. The
#                      live database is not touched.
#   --identity FILE    age private key, needed for .age files.
#
# Without --target-db the backup goes into POSTGRES_DB, which must be empty:
# a dump does not drop existing tables, so it cannot replace a filled database.
# The restore is a single transaction, so a failed one leaves nothing behind.
#
# Drill for the off-site copy (do this on a machine that is not the server, so
# the private key never reaches it):
#   rclone copy name:path/hisse_analizi-<stamp>.sql.gz.age .
#   scripts/restore.sh --identity ~/backup-key.txt --target-db hisse_drill \
#     hisse_analizi-<stamp>.sql.gz.age
# The matching settings file is env-<database>-<stamp>.age:
#   age -d -i ~/backup-key.txt env-hisse_analizi-<stamp>.age > restored.env
#
# Relative paths are resolved from the repository root. POSTGRES_USER and
# POSTGRES_DB come from .env (read as text, never executed), with the same
# defaults as docker-compose.yml. POSTGRES_PASSWORD is not needed. This script
# never starts, stops, or restarts the "db" service.

set -euo pipefail

usage() {
  cat <<USAGE
Usage: $0 [-y|--yes] [--target-db NAME] [--identity FILE] <backup_file.sql.gz[.age]>

  -y, --yes          Skip the confirmation prompt (for non-interactive use).
  --target-db NAME   Create the new database NAME and restore into it. The
                     live database is not touched.
  --identity FILE    age private key, needed for .age files.

Without --target-db the backup goes into POSTGRES_DB, which must be empty.
USAGE
}

cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/lib/backup-common.sh
source scripts/lib/backup-common.sh

ASSUME_YES=0
BACKUP_FILE=""
TARGET_DB=""
IDENTITY=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    -y|--yes)
      ASSUME_YES=1
      shift
      ;;
    --target-db|--identity)
      if [[ -z "${2:-}" ]]; then
        echo "$1 needs a value." >&2
        exit 1
      fi
      if [[ "$1" == "--target-db" ]]; then TARGET_DB="$2"; else IDENTITY="$2"; fi
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      BACKUP_FILE="$1"
      shift
      ;;
  esac
done

if [[ -z "$BACKUP_FILE" ]]; then
  usage >&2
  exit 1
fi

if [[ ! -f "$BACKUP_FILE" ]]; then
  echo "Backup file not found: ${BACKUP_FILE}" >&2
  exit 1
fi

if [[ "$BACKUP_FILE" == *.age ]]; then
  if [[ -z "$IDENTITY" ]]; then
    echo "An encrypted backup needs --identity FILE (the age private key)." >&2
    exit 1
  fi
  if [[ ! -f "$IDENTITY" ]]; then
    echo "Identity file not found: ${IDENTITY}" >&2
    exit 1
  fi
  if ! command -v age >/dev/null 2>&1; then
    echo "age is not installed." >&2
    exit 1
  fi
fi

POSTGRES_USER="$(config_value POSTGRES_USER hisse)"
POSTGRES_DB="$(config_value POSTGRES_DB hisse_analizi)"

# Decrypted data is only ever piped, never written to disk.
read_dump() {
  if [[ "$BACKUP_FILE" == *.age ]]; then
    age -d -i "$IDENTITY" "$BACKUP_FILE" | gzip -dc
  else
    gzip -dc < "$BACKUP_FILE"
  fi
}

if [[ -n "$TARGET_DB" ]]; then
  if ! [[ "$TARGET_DB" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]; then
    echo "--target-db may only contain a-z, 0-9 and _, and must not start with a digit." >&2
    exit 1
  fi
  case "$TARGET_DB" in
    "$POSTGRES_DB" | postgres | template0 | template1 | hisse_verify_*)
      echo "--target-db must be a new database name, not '${TARGET_DB}'." >&2
      exit 1
      ;;
  esac
  DATABASE="$TARGET_DB"
  QUESTION="This will create database '${TARGET_DB}' and restore the backup into it. Continue? [y/N] "
else
  DATABASE="$POSTGRES_DB"
  QUESTION="This will restore the backup into database '${POSTGRES_DB}'. Continue? [y/N] "
  TABLES="$(db_query "$POSTGRES_DB" "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema')")"
  if [[ "$TABLES" != "0" ]]; then
    echo "Database '${POSTGRES_DB}' already has ${TABLES:-an unknown number of} tables; nothing was changed." >&2
    echo "Restore into a new database instead: --target-db NAME" >&2
    exit 1
  fi
fi

if [[ "$ASSUME_YES" -ne 1 ]]; then
  read -r -p "$QUESTION" CONFIRM
  case "$CONFIRM" in
    y|Y|yes|YES) ;;
    *) echo "Aborted."; exit 1 ;;
  esac
fi

# A cut-off stream ends like a normal one for psql, which would then commit
# half the data. Read the whole file once before touching the database.
echo "Checking ${BACKUP_FILE} ..."
if ! read_dump | is_complete_dump; then
  echo "The backup is damaged, incomplete, or the key does not match; nothing was changed." >&2
  exit 1
fi

if [[ -n "$TARGET_DB" ]]; then
  # The size comes from the backup itself: after a disaster there may be no live
  # database to measure. Price rows with their indexes take about 1.3 times the
  # size of their SQL text; the rest is room for the write-ahead log.
  DUMP_BYTES="$(read_dump | bytes_in)"
  require_free_space "$((DUMP_BYTES * 2))"
  if ! create_database "$TARGET_DB"; then
    echo "Could not create database '${TARGET_DB}'. If it already exists, choose another name." >&2
    exit 1
  fi
fi

echo "Restoring ${BACKUP_FILE} into database '${DATABASE}' (user '${POSTGRES_USER}') ..."

if ! read_dump | load_sql "$DATABASE"; then
  echo "Restore into '${DATABASE}' failed." >&2
  if [[ -n "$TARGET_DB" ]]; then
    # Created a moment ago by this run.
    db_exec dropdb -U "$POSTGRES_USER" --if-exists --force "$TARGET_DB" </dev/null || true
  fi
  exit 1
fi

if [[ -n "$TARGET_DB" ]]; then
  if ! check_restored_database "$TARGET_DB"; then
    echo "The restore ran, but the result looks incomplete. '${TARGET_DB}' was kept for inspection." >&2
    exit 1
  fi
  echo "Restore check passed."
  echo "To use it, set POSTGRES_DB=${TARGET_DB} in .env and recreate the containers."
  echo "To remove it: docker compose exec db dropdb -U ${POSTGRES_USER} ${TARGET_DB}"
fi

echo "Restore complete."
