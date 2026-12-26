#!/usr/bin/env bash
# backup.sh — dumps the Postgres database from the running "db" compose
# service, gzips it, checks it is complete, and prunes backups older than the
# retention window. Optionally test-restores the dump and sends an encrypted
# copy to another machine.
#
# Usage:
#   scripts/backup.sh [output_dir] [retention_days]
#
#   output_dir       Directory to write the backup into (default: ./backups)
#   retention_days   Delete backups older than this many days (default: 14;
#                     use 0 to disable pruning)
#
# Settings, read from .env (as text; .env is never executed), then from the
# environment:
#   POSTGRES_USER, POSTGRES_DB     Same defaults as docker-compose.yml.
#   BACKUP_VERIFY                  off (default) | weekly | always — restore the
#                                  dump into a temporary hisse_verify_* database,
#                                  check the core tables, drop it.
#   BACKUP_RCLONE_REMOTE           name:path of an rclone remote. Empty = no
#                                  off-site copy. When set, .env is sent too:
#                                  the VAPID and admin keys are not in the database.
#   BACKUP_AGE_RECIPIENT           age public key (age1...). Required for the
#                                  off-site copy; nothing leaves unencrypted.
#                                  Keep the matching private key OFF this server.
#   BACKUP_REMOTE_RETENTION_DAYS   Default 35; 0 disables remote pruning. The
#                                  newest 7 remote copies are always kept.
#
# Every run writes <output_dir>/status.json (read by the watchdog). failed_stage
# is one of: config, dump, check, verify, encrypt, upload, prune, remote_prune.
# A failure after the dump keeps the local backup and exits non-zero. When the
# dump itself is in doubt (it does not restore, or is less than half as big as
# the largest older one) nothing is pruned: older copies may be the last good
# ones. After any other failure old local backups are still pruned, but the
# newest 7 always stay.
#
# There is no overall time limit here; the cron line in deploy/setup-oracle.sh
# has one, so a hung run cannot hold the lock for days.
#
# POSTGRES_PASSWORD is not needed: everything runs inside the container via
# `docker compose exec`. Requires the "db" service to be running already; this
# script never starts, stops, or restarts it.

set -euo pipefail

usage() {
  cat <<USAGE
Usage: $0 [output_dir] [retention_days]

  output_dir       Directory to write the backup into (default: ./backups)
  retention_days   Delete backups older than this many days (default: 14;
                    use 0 to disable pruning)

Off-site copy and restore check are set in .env; see the top of this file.
USAGE
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/lib/backup-common.sh
source scripts/lib/backup-common.sh

OUTPUT_DIR="${1:-./backups}"
RETENTION_DAYS="${2:-14}"

if ! [[ "$RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
  echo "retention_days must be a non-negative integer, got: ${RETENTION_DAYS}" >&2
  exit 1
fi
RETENTION_DAYS=$((10#$RETENTION_DAYS))

POSTGRES_USER="$(config_value POSTGRES_USER hisse)"
POSTGRES_DB="$(config_value POSTGRES_DB hisse_analizi)"
# Becomes part of file names, remote paths and status.json.
if ! [[ "$POSTGRES_DB" =~ ^[A-Za-z0-9_.-]+$ ]]; then
  echo "POSTGRES_DB contains characters this script does not support." >&2
  exit 1
fi
VERIFY_MODE="$(config_value BACKUP_VERIFY off)"
AGE_RECIPIENT="$(config_value BACKUP_AGE_RECIPIENT)"
RCLONE_REMOTE="$(config_value BACKUP_RCLONE_REMOTE)"
REMOTE_RETENTION_DAYS="$(config_value BACKUP_REMOTE_RETENTION_DAYS 35)"
VERIFY_MODE_VALID=1
case "$VERIFY_MODE" in
  off | weekly | always) ;;
  *) VERIFY_MODE="off"; VERIFY_MODE_VALID=0 ;;
esac
REMOTE_NAME_PATTERN='^[A-Za-z0-9_][A-Za-z0-9_.+@ -]*:'
REMOTE_KEEP_NEWEST=7
# Local copies kept whatever their age while runs end with errors.
LOCAL_KEEP_NEWEST=7
# Half a day short of a week: a nightly run that starts a few minutes earlier
# than last week's finished must not push the check to the eighth day.
VERIFY_INTERVAL_SECONDS=561600

# Backups hold user data, and the off-site step handles .env.
umask 077
mkdir -p "$OUTPUT_DIR"

# macOS has no flock; overlapping runs only matter for the nightly job on Linux.
LOCKED=0
if command -v flock >/dev/null 2>&1; then
  exec 9>"${OUTPUT_DIR}/.backup.lock"
  if ! flock -n 9; then
    echo "Another backup is already running for ${OUTPUT_DIR}." >&2
    exit 1
  fi
  LOCKED=1
fi

STATUS_FILE="${OUTPUT_DIR}/status.json"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
DUMP_NAME="${POSTGRES_DB}-${TIMESTAMP}.sql.gz"
BACKUP_FILE="${OUTPUT_DIR}/${DUMP_NAME}"

# previous_success KEY — carries a last_* time over from the previous run.
previous_success() {
  [[ -f "$STATUS_FILE" ]] || return 0
  sed -nE "s/.*\"$1\": *\"(${ISO_PATTERN})\".*/\1/p" "$STATUS_FILE" | head -n 1
}

STAGE="config"
FAILED_STAGE=""
STATUS_NAME=""
STATUS_BYTES=""
STATUS_SHA256=""
LAST_LOCAL="$(previous_success last_local_success)"
LAST_OFFSITE="$(previous_success last_offsite_success)"
LAST_VERIFY="$(previous_success last_verify_success)"
OFFSITE_CONFIGURED=false
[[ -z "$RCLONE_REMOTE" ]] || OFFSITE_CONFIGURED=true
WORK_DIR=""
VERIFY_DB=""
# 1 = this dump may be bad, so older ones must stay.
DUMP_IN_DOUBT=0
OFFSITE_SENT=0

# fail STAGE MESSAGE — records the first failure and lets the run continue.
fail() {
  echo "ERROR (${1}): ${2}" >&2
  [[ -n "$FAILED_STAGE" ]] || FAILED_STAGE="$1"
}

# json_string VALUE — empty becomes null. Values never contain characters that
# need escaping: stage names, times, hashes and the checked file name.
json_string() {
  if [[ -z "$1" ]]; then printf 'null'; else printf '"%s"' "$1"; fi
}

write_status() {
  local tmp ok=true
  [[ -z "$FAILED_STAGE" ]] || ok=false
  tmp="$(mktemp "${OUTPUT_DIR}/.status.XXXXXX")" || return 1
  if ! cat > "$tmp" <<JSON
{
  "version": 1,
  "finished_at": "$(utc_now)",
  "ok": ${ok},
  "failed_stage": $(json_string "$FAILED_STAGE"),
  "file": $(json_string "$STATUS_NAME"),
  "bytes": ${STATUS_BYTES:-null},
  "sha256": $(json_string "$STATUS_SHA256"),
  "last_local_success": $(json_string "$LAST_LOCAL"),
  "last_offsite_success": $(json_string "$LAST_OFFSITE"),
  "last_verify_success": $(json_string "$LAST_VERIFY"),
  "offsite_configured": ${OFFSITE_CONFIGURED},
  "verify_mode": "${VERIFY_MODE}"
}
JSON
  then
    rm -f "$tmp"
    return 1
  fi
  mv -f "$tmp" "$STATUS_FILE"
}

finish() {
  local rc=$?
  trap - EXIT
  trap '' INT TERM HUP
  set +e
  if [[ "$rc" -ne 0 && -z "$FAILED_STAGE" ]]; then
    FAILED_STAGE="$STAGE"
  fi
  if [[ -n "$VERIFY_DB" ]]; then
    drop_verify_database "$VERIFY_DB" || echo "Could not drop '${VERIFY_DB}'; drop it by hand." >&2
  fi
  [[ -z "$WORK_DIR" ]] || rm -rf "$WORK_DIR"
  if ! write_status; then
    echo "Could not write ${STATUS_FILE}." >&2
    rc=1
  fi
  if [[ -n "$FAILED_STAGE" ]]; then
    echo "Backup finished with errors (first failed stage: ${FAILED_STAGE})." >&2
    [[ "$rc" -ne 0 ]] || rc=1
  elif [[ "$rc" -eq 0 ]]; then
    echo "Done."
  fi
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

verify_due() {
  local last now
  case "$VERIFY_MODE" in
    always) return 0 ;;
    weekly) ;;
    *) return 1 ;;
  esac
  [[ -n "$LAST_VERIFY" ]] || return 0
  last="$(iso_to_epoch "$LAST_VERIFY")" || return 0
  now="$(date +%s)"
  (( now < last || now - last >= VERIFY_INTERVAL_SECONDS ))
}

# remove_leftovers — a run that was killed outright leaves its work directory
# and, during a restore check, a full copy of the live data behind.
remove_leftovers() {
  local names name
  if [[ "$LOCKED" -eq 0 ]]; then
    # Another run may be active: only take what is certainly old.
    find "$OUTPUT_DIR" -maxdepth 1 -type d -name '.backup-work.*' -mtime +1 -exec rm -rf {} +
    return
  fi
  find "$OUTPUT_DIR" -maxdepth 1 -type d -name '.backup-work.*' -exec rm -rf {} + || return 1
  # The lock is per output directory; a database in use belongs to a run elsewhere.
  names="$(db_query postgres "
    SELECT datname FROM pg_database d WHERE datname LIKE 'hisse\_verify\_%' AND NOT EXISTS (
      SELECT 1 FROM pg_stat_activity a WHERE a.datname = d.datname AND a.backend_type = 'client backend')")" || return 1
  while IFS= read -r name; do
    [[ "$name" =~ $VERIFY_DB_PATTERN ]] || continue
    echo "Dropping '${name}', left behind by an interrupted restore check."
    drop_verify_database "$name" || return 1
  done <<< "$names"
}

# largest_backup_bytes — size of the biggest backup kept so far, 0 without one.
largest_backup_bytes() {
  local file bytes largest=0
  for file in "${OUTPUT_DIR}/${POSTGRES_DB}-"*.sql.gz; do
    [[ -f "$file" ]] || continue
    bytes="$(bytes_of "$file")"
    (( bytes <= largest )) || largest="$bytes"
  done
  printf '%s' "$largest"
}

restore_check() {
  local db_bytes
  # Not having room to try says nothing about the dump.
  db_bytes="$(database_bytes "$POSTGRES_DB")" || return 1
  [[ "$db_bytes" =~ ^[0-9]+$ ]] || return 1
  require_free_space "$((db_bytes * 2))" || return 1
  # Set before createdb so an interrupted run still drops it on exit.
  VERIFY_DB="hisse_verify_${TIMESTAMP/-/_}_$$"
  create_database "$VERIFY_DB" || return 1
  DUMP_IN_DOUBT=1
  gzip -dc < "$BACKUP_FILE" | load_sql "$VERIFY_DB" || return 1
  check_restored_database "$VERIFY_DB" || return 1
  DUMP_IN_DOUBT="$SHRUNK"
}

# offsite_config_error — prints what is wrong, or nothing. Never prints values:
# a private key pasted into the wrong setting must not end up in the log.
offsite_config_error() {
  if ! [[ "$RCLONE_REMOTE" =~ $REMOTE_NAME_PATTERN ]]; then
    echo "BACKUP_RCLONE_REMOTE must look like name:path"
  elif [[ -z "$AGE_RECIPIENT" ]]; then
    echo "BACKUP_AGE_RECIPIENT is empty; refusing to upload an unencrypted backup"
  elif ! [[ "$AGE_RECIPIENT" =~ ^age1[0-9a-z]+$ ]]; then
    echo "BACKUP_AGE_RECIPIENT must be an age public key (age1...)"
  elif ! [[ "$REMOTE_RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
    echo "BACKUP_REMOTE_RETENTION_DAYS must be a non-negative integer"
  elif ! command -v age >/dev/null 2>&1; then
    echo "age is not installed"
  elif ! command -v rclone >/dev/null 2>&1; then
    echo "rclone is not installed"
  fi
}

remote_path() {
  case "$RCLONE_REMOTE" in
    *: | */) printf '%s%s' "$RCLONE_REMOTE" "$1" ;;
    *) printf '%s/%s' "$RCLONE_REMOTE" "$1" ;;
  esac
}

encrypt_file() {
  age -r "$AGE_RECIPIENT" -o "$2" "$1" </dev/null || return 1
  # Last guard before the file leaves this machine.
  [[ "$(head -c 21 "$2" | tr -d '\0')" == "age-encryption.org/v1" ]]
}

# upload_file FILE REMOTE_NAME — copies, then reads back what the remote holds.
upload_file() {
  local target remote_bytes remote_sha
  target="$(remote_path "$2")"
  rclone copyto "$1" "$target" </dev/null || return 1
  remote_bytes="$(rclone lsf --format s "$target" </dev/null)" || return 1
  # Not every backend offers SHA-256; the size check stands on its own then.
  remote_sha="$(rclone hashsum sha256 "$target" </dev/null 2>/dev/null | cut -d' ' -f1)" || remote_sha=""
  if [[ "$remote_bytes" != "$(bytes_of "$1")" ]] ||
    { [[ "$remote_sha" =~ ^[0-9a-f]{64}$ ]] && [[ "$remote_sha" != "$(sha256_of "$1")" ]]; }; then
    echo "The remote copy of $2 differs from the local file; removing it." >&2
    # Left in place it would count as one of the newest copies to keep.
    rclone deletefile "$target" </dev/null || true
    return 1
  fi
  echo "Uploaded ${2} (${remote_bytes} bytes)."
}

send_offsite() {
  encrypt_file "$BACKUP_FILE" "${WORK_DIR}/dump.age" || { fail encrypt "could not encrypt the dump"; return 1; }
  upload_file "${WORK_DIR}/dump.age" "${DUMP_NAME}.age" || { fail upload "could not upload the dump; the local copy is kept"; return 1; }
  if [[ -f .env ]]; then
    encrypt_file .env "${WORK_DIR}/env.age" || { fail encrypt "could not encrypt .env"; return 1; }
    upload_file "${WORK_DIR}/env.age" "env-${POSTGRES_DB}-${TIMESTAMP}.age" || { fail upload "could not upload .env"; return 1; }
  fi
}

# prune_local KEEP — deletes expired local backups except the newest KEEP.
prune_local() {
  local name path seen=0
  [[ "$RETENTION_DAYS" -gt 0 ]] || return 0
  echo "Pruning backups older than ${RETENTION_DAYS} day(s) in ${OUTPUT_DIR} ..."
  while IFS= read -r name; do
    seen=$((seen + 1))
    (( seen > $1 )) || continue
    path="${OUTPUT_DIR}/${name}"
    [[ -n "$(find "$path" -maxdepth 0 -type f -mtime "+${RETENTION_DAYS}")" ]] || continue
    echo "$path"
    rm -f -- "$path" || return 1
  done < <(cd "$OUTPUT_DIR" && ls -1t -- "${POSTGRES_DB}-"*.sql.gz)
}

# prune_remote_set PREFIX SUFFIX LISTING CUTOFF — only exact PREFIX<stamp>SUFFIX
# names are considered, whatever else is stored in the same folder.
prune_remote_set() {
  local name stamp stamps=""
  while IFS= read -r name; do
    [[ "$name" == "$1"*"$2" ]] || continue
    stamp="${name#"$1"}"
    stamp="${stamp%"$2"}"
    [[ "$stamp" =~ ^[0-9]{8}-[0-9]{6}$ ]] || continue
    stamps+="${stamp}"$'\n'
  done <<< "$3"
  stamps="$(printf '%s' "$stamps" | sort -r | tail -n "+$((REMOTE_KEEP_NEWEST + 1))")"
  while IFS= read -r stamp; do
    [[ -n "$stamp" && "$stamp" < "$4" ]] || continue
    echo "Removing old remote copy ${1}${stamp}${2}"
    rclone deletefile "$(remote_path "${1}${stamp}${2}")" </dev/null || return 1
  done <<< "$stamps"
}

prune_remote() {
  local days=$((10#$REMOTE_RETENTION_DAYS)) listing cutoff
  [[ "$days" -gt 0 ]] || return 0
  cutoff="$(stamp_days_ago "$days")" || return 1
  [[ "$cutoff" =~ ^[0-9]{8}-[0-9]{6}$ ]] || return 1
  listing="$(rclone lsf --files-only "$RCLONE_REMOTE" </dev/null)" || return 1
  prune_remote_set "${POSTGRES_DB}-" ".sql.gz.age" "$listing" "$cutoff" || return 1
  prune_remote_set "env-${POSTGRES_DB}-" ".age" "$listing" "$cutoff"
}

# Before the dump, so the space is free again when it is needed most.
remove_leftovers || echo "Could not remove everything an interrupted run left behind." >&2

# --- Dump -------------------------------------------------------------------
# Partial files stay in a work directory, so a broken dump never carries the
# name of a real backup.
STAGE="dump"
WORK_DIR="$(mktemp -d "${OUTPUT_DIR}/.backup-work.XXXXXX")"
echo "Backing up database '${POSTGRES_DB}' (user '${POSTGRES_USER}') to ${BACKUP_FILE} ..."
db_exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges \
  --lock-wait-timeout=10min </dev/null \
  | gzip > "${WORK_DIR}/dump.sql.gz"

STAGE="check"
if ! gzip -dc < "${WORK_DIR}/dump.sql.gz" | is_complete_dump; then
  echo "The dump is damaged or incomplete; it was not kept." >&2
  exit 1
fi
STATUS_BYTES="$(bytes_of "${WORK_DIR}/dump.sql.gz")"
STATUS_SHA256="$(sha256_of "${WORK_DIR}/dump.sql.gz")"
# A stack that came up with a fresh, empty database dumps without any error.
# Compared with the largest backup, not the last: that one may be empty as well.
SHRUNK=0
LARGEST_BYTES="$(largest_backup_bytes)"
if (( STATUS_BYTES * 2 < LARGEST_BYTES )); then
  SHRUNK=1
fi
mv "${WORK_DIR}/dump.sql.gz" "$BACKUP_FILE"
STATUS_NAME="$DUMP_NAME"
echo "Backup written: ${BACKUP_FILE} ($(du -h "$BACKUP_FILE" | cut -f1))"
if [[ "$SHRUNK" -eq 1 ]]; then
  DUMP_IN_DOUBT=1
  fail check "the backup has ${STATUS_BYTES} bytes, an older one ${LARGEST_BYTES}; is data missing? If the database really shrank, move the older backups away"
else
  LAST_LOCAL="$(utc_now)"
fi

# --- Restore check ----------------------------------------------------------
# Before encryption, because this server cannot decrypt its own off-site copies.
STAGE="verify"
if [[ "$VERIFY_MODE_VALID" -eq 0 ]]; then
  fail config "BACKUP_VERIFY must be off, weekly or always"
fi
if verify_due; then
  echo "Restoring the backup into a temporary database to check it ..."
  VERIFIED=1
  restore_check || VERIFIED=0
  if [[ -n "$VERIFY_DB" ]]; then
    if drop_verify_database "$VERIFY_DB"; then
      VERIFY_DB=""
    else
      VERIFIED=0
    fi
  fi
  if [[ "$VERIFIED" -eq 1 ]]; then
    LAST_VERIFY="$(utc_now)"
    echo "Restore check passed."
  else
    fail verify "the restore check did not pass"
  fi
fi

# --- Off-site copy ----------------------------------------------------------
# Runs even after a failed restore check: a doubtful copy beats none.
STAGE="upload"
if [[ "$OFFSITE_CONFIGURED" == true ]]; then
  CONFIG_ERROR="$(offsite_config_error)"
  if [[ -n "$CONFIG_ERROR" ]]; then
    fail config "$CONFIG_ERROR"
  elif send_offsite; then
    OFFSITE_SENT=1
    LAST_OFFSITE="$(utc_now)"
  fi
elif [[ -n "$AGE_RECIPIENT" ]]; then
  echo "BACKUP_AGE_RECIPIENT is set but BACKUP_RCLONE_REMOTE is empty; no off-site copy was made." >&2
fi

# --- Pruning ----------------------------------------------------------------
if [[ "$DUMP_IN_DOUBT" -eq 1 ]]; then
  echo "Skipping pruning: this backup may be bad and an older one the last good one." >&2
  exit 1
fi

STAGE="prune"
if [[ -z "$FAILED_STAGE" ]]; then
  prune_local 0
else
  prune_local "$LOCAL_KEEP_NEWEST"
fi

STAGE="remote_prune"
if [[ "$OFFSITE_SENT" -eq 1 ]]; then
  prune_remote || fail remote_prune "could not remove old remote copies"
fi
