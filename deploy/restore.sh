#!/usr/bin/env bash
# Restores a backup made by backup.sh into an EMPTY database and evidence folder.
#
#   BACKUP_KEY_FILE=/etc/traffic/backup.key ./restore.sh /backup/traffic/20261222T020000Z \
#       postgresql://localhost/traffic_restored /srv/traffic/evidence-restored
#
# It refuses to write into a database that has tables or a folder that has files, so a
# restore can never overwrite live data by mistake. Practise it every month.
set -euo pipefail

SRC="${1:?backup folder}"; DB="${2:?empty database URL}"; DEST="${3:?empty evidence folder}"
: "${BACKUP_KEY_FILE:?set BACKUP_KEY_FILE}"
DB="${DB/postgresql+asyncpg:/postgresql:}"

( cd "$SRC" && (shasum -a 256 -c SHA256SUMS 2>/dev/null || sha256sum -c SHA256SUMS) ) \
  || { echo "the backup files do not match their checksums: not restoring" >&2; exit 1; }
tables="$(psql "$DB" -Atc "select count(*) from information_schema.tables where table_schema='public'")"
[ "$tables" = "0" ] || { echo "$DB is not empty ($tables tables): not restoring" >&2; exit 1; }
mkdir -p "$DEST"
[ -z "$(ls -A "$DEST")" ] || { echo "$DEST is not empty: not restoring" >&2; exit 1; }

dec() { openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$BACKUP_KEY_FILE"; }

dec < "$SRC/db.dump.enc" | pg_restore --no-owner --dbname "$DB"
dec < "$SRC/evidence.tar.enc" | tar -C "$DEST" --strip-components 1 -xf -
echo "restored into $DB and $DEST"
echo "next: point EVIDENCE_DIR at $DEST, start the API, and run GET /api/v1/audit/verify (the audit chain must be intact)"
