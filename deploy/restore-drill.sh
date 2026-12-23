#!/usr/bin/env bash
# The monthly restore drill: proves last night's backup can be read and is whole.
#
#   BACKUP_DIR=/backup/traffic BACKUP_KEY_FILE=/etc/traffic/backup.key ./restore-drill.sh [backup folder]
#
# Restores the newest backup (or the one given) with restore.sh into a scratch database
# (DRILL_DATABASE_URL, default the live server's "traffic_drill") and a scratch folder,
# then checks it (backend scripts/verify_restore.py): the audit chain unbroken, every
# evidence file present and matching its SHA-256, and the restored history the same as
# the live one up to the backup. The scratch copy is wiped afterwards, pass or fail: it
# holds the same personal data as the live system.
#
# Writes BACKUP_DIR/last-drill.json, which the server's health check reads: a drill
# that failed, or none for 35 days, is alerted to the state administrators.
set -euo pipefail

: "${DATABASE_URL:?set DATABASE_URL (the live database: compared, never written)}"
: "${BACKUP_DIR:?set BACKUP_DIR}"
: "${BACKUP_KEY_FILE:?set BACKUP_KEY_FILE}"
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="${APP:-$(dirname "$HERE")}"
LIVE="${DATABASE_URL/postgresql+asyncpg:/postgresql:}"
DRILL="${DRILL_DATABASE_URL:-${LIVE%/*}/traffic_drill}"
DRILL="${DRILL/postgresql+asyncpg:/postgresql:}"
[ "${DRILL%%\?*}" != "${LIVE%%\?*}" ] || { echo "the drill database must not be the live one" >&2; exit 1; }

SRC="${1:-$(ls -1d "$BACKUP_DIR"/2*/ 2>/dev/null | sort | tail -1)}"
SRC="${SRC%/}"
[ -n "$SRC" ] && [ -d "$SRC" ] || { echo "no backup found in $BACKUP_DIR" >&2; exit 1; }
SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/restore-drill.XXXXXX")"
chmod 700 "$SCRATCH"

wipe_db() { psql "$DRILL" -q -c "drop schema if exists public cascade; create schema public;" >/dev/null 2>&1 || true; }
wipe() { wipe_db; rm -rf "$SCRATCH"; }
trap wipe EXIT

report() {  # ok detail
  printf '{"at": "%s", "folder": "%s", "ok": %s, "detail": %s}\n' "$(date -u +%Y-%m-%dT%H:%M:%S+00:00)" \
    "$(basename "$SRC")" "$1" "$2" > "$BACKUP_DIR/last-drill.json.part"
  mv "$BACKUP_DIR/last-drill.json.part" "$BACKUP_DIR/last-drill.json"
}

wipe_db  # an earlier drill that was stopped half-way
start=$(date +%s)
if ! "$HERE/restore.sh" "$SRC" "$DRILL" "$SCRATCH/evidence" > "$SCRATCH/restore.log" 2>&1; then
  report false "\"restore failed: $(tail -1 "$SCRATCH/restore.log" | tr -d '"\\' | cut -c1-200)\""
  echo "restore drill FAILED: $(tail -1 "$SCRATCH/restore.log")" >&2
  exit 1
fi
if result="$(cd "$APP/backend" && .venv/bin/python -m scripts.verify_restore "$DRILL" "$SCRATCH/evidence" "$LIVE")"; then
  report true "$result"
  echo "restore drill passed in $(( $(date +%s) - start )) s: $result"
else
  report false "${result:-\"the check could not run\"}"
  echo "restore drill FAILED: $result" >&2
  exit 1
fi
