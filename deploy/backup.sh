#!/usr/bin/env bash
# A full, encrypted backup: the database and every evidence file.
#
#   BACKUP_DIR=/backup/traffic BACKUP_KEY_FILE=/etc/traffic/backup.key ./backup.sh
#
# Reads DATABASE_URL and EVIDENCE_DIR from the environment (as /etc/traffic/api.env sets
# them). Writes BACKUP_DIR/<UTC time>/{db.dump.enc,evidence.tar.enc,SHA256SUMS} and keeps
# the newest KEEP (default 14). The key file never goes in the same place as the
# backups: without it they cannot be read, which is the point when a disk is lost or
# copied. Restore with restore.sh. Run daily from cron or the systemd timer.
set -euo pipefail

: "${DATABASE_URL:?set DATABASE_URL}"
: "${BACKUP_DIR:?set BACKUP_DIR}"
: "${BACKUP_KEY_FILE:?set BACKUP_KEY_FILE (32+ random bytes, kept away from the backups)}"
EVIDENCE_DIR="${EVIDENCE_DIR:-var/evidence}"
KEEP="${KEEP:-14}"

[ -r "$BACKUP_KEY_FILE" ] || { echo "cannot read $BACKUP_KEY_FILE" >&2; exit 1; }
[ "$(wc -c < "$BACKUP_KEY_FILE")" -ge 32 ] || { echo "the key file is too short" >&2; exit 1; }

# postgresql+asyncpg://user:pass@host:port/db → postgresql://user:pass@host:port/db
PG_URL="${DATABASE_URL/postgresql+asyncpg:/postgresql:}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$BACKUP_DIR/$STAMP"
umask 077
mkdir -p "$OUT"

enc() { openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass "file:$BACKUP_KEY_FILE"; }

pg_dump --format=custom --no-owner "$PG_URL" | enc > "$OUT/db.dump.enc"
tar -C "$(dirname "$EVIDENCE_DIR")" -cf - "$(basename "$EVIDENCE_DIR")" | enc > "$OUT/evidence.tar.enc"
( cd "$OUT" && shasum -a 256 db.dump.enc evidence.tar.enc > SHA256SUMS 2>/dev/null \
  || sha256sum db.dump.enc evidence.tar.enc > SHA256SUMS )

# Keep the newest $KEEP backups.
ls -1d "$BACKUP_DIR"/2*/ 2>/dev/null | sort | awk -v keep="$KEEP" '{ a[NR] = $0 } END { for (i = 1; i <= NR - keep; i++) print a[i] }' \
  | while read -r old; do rm -rf "$old"; done

# For the server's health check: when the last backup finished (no secrets in it).
printf '{"at": "%s", "folder": "%s"}\n' "$(date -u +%Y-%m-%dT%H:%M:%S+00:00)" "$STAMP" > "$BACKUP_DIR/last-ok.json.part"
mv "$BACKUP_DIR/last-ok.json.part" "$BACKUP_DIR/last-ok.json"
echo "backup written: $OUT ($(du -sh "$OUT" | cut -f1))"
