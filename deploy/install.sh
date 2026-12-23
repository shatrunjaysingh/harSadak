#!/usr/bin/env bash
# One-command install on a state server (Ubuntu 22.04 or 24.04), run as root from the
# repository:   sudo ./deploy/install.sh
#
# Installs the API, the web app, the camera manager and the daily encrypted backup as
# systemd services. Safe to run again to update: secrets and data are kept.
# What it does NOT do: TLS (put nginx or the state's gateway in front: deploy/nginx.conf),
# the firewall, or copying the backup key off this machine. Those are yours.
#
# Needs: uv (https://docs.astral.sh/uv/ — install it from the state's package mirror),
# and internet or a package mirror for apt, PyPI and npm while installing.
set -euo pipefail

[ "$(id -u)" = 0 ] || { echo "run as root: sudo $0" >&2; exit 1; }
. /etc/os-release
case "${ID}:${VERSION_ID}" in ubuntu:22.04|ubuntu:24.04) ;; *) echo "tested on Ubuntu 22.04/24.04 only (this is ${PRETTY_NAME})" >&2; exit 1;; esac
command -v uv >/dev/null || { echo "install uv first (it builds the Python environments from uv.lock)" >&2; exit 1; }

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/traffic DATA=/srv/traffic ETC=/etc/traffic

echo "== packages"
apt-get update -q
apt-get install -y -q postgresql ffmpeg nodejs npm openssl rsync fonts-noto-core  # fonts: the challan's Hindi and Santali notice

echo "== users and folders"
id traffic >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin traffic
id traffic-cam >/dev/null 2>&1 || useradd --system --home "$DATA/cameras" --shell /usr/sbin/nologin traffic-cam
install -d -o traffic -g traffic -m 750 "$DATA" "$DATA/evidence" "$DATA/snapshots"
install -d -o traffic-cam -g traffic-cam -m 750 "$DATA/cameras" "$DATA/depot"
install -d -o root -g traffic -m 750 "$ETC"
install -d -o traffic -g traffic -m 700 /backup/traffic

echo "== code"
rsync -a --delete --exclude .git --exclude node_modules --exclude .venv --exclude '.next' \
  --exclude 'backend/var' --exclude 'vision/managed' --exclude 'vision/spool' --exclude 'vision/out' "$REPO/" "$APP/"
chown -R root:root "$APP"

echo "== database"
if ! su postgres -c "psql -Atc \"select 1 from pg_roles where rolname='traffic'\"" | grep -q 1; then
  DBPASS="$(openssl rand -hex 24)"
  su postgres -c "psql -c \"create role traffic login password '$DBPASS'\""
  su postgres -c "createdb -O traffic traffic"
else
  DBPASS=""
fi
# An empty scratch database for the monthly restore drill (deploy/restore-drill.sh).
su postgres -c "psql -Atc \"select 1 from pg_database where datname='traffic_drill'\"" | grep -q 1 \
  || su postgres -c "createdb -O traffic traffic_drill"

echo "== secrets (kept if already there)"
if [ ! -f "$ETC/api.env" ]; then
  [ -n "$DBPASS" ] || { echo "the database role exists but $ETC/api.env does not: set DATABASE_URL by hand" >&2; exit 1; }
  INGEST="$(openssl rand -hex 32)"
  umask 077
  cat > "$ETC/api.env" <<ENV
ENVIRONMENT=production
DATABASE_URL=postgresql+asyncpg://traffic:${DBPASS}@127.0.0.1:5432/traffic
PII_ENCRYPTION_KEY=$(openssl rand -hex 32)
SESSION_SECRET=$(openssl rand -hex 32)
INGEST_TOKEN=${INGEST}
COOKIE_SECURE=true
EVIDENCE_DIR=${DATA}/evidence
BACKUP_DIR=/backup/traffic
SNAPSHOT_DIR=${DATA}/snapshots
# The addresses people and Indicus reach this server at (https).
PUBLIC_WEB_URL=https://CHANGE-ME.example.gov.in
# The privacy notice (/privacy): the responsible department and its grievance officer.
PRIVACY_FIDUCIARY="CHANGE-ME: e.g. Transport Department, Government of Jharkhand"
PRIVACY_GRIEVANCE_OFFICER="CHANGE-ME: name and designation"
PRIVACY_GRIEVANCE_EMAIL=CHANGE-ME@example.gov.in
PRIVACY_GRIEVANCE_PHONE=CHANGE-ME
PUBLIC_API_URL=https://CHANGE-ME.example.gov.in
# Challans stay demonstrations until the state has signed off NIC e-Challan and the Rule 167A approvals.
DEMO_MODE=true
ENV
  cat > "$ETC/camera-manager.env" <<ENV
INGEST_URL=http://127.0.0.1:8010
INGEST_TOKEN=${INGEST}
ENV
  umask 022
  echo "   wrote $ETC/api.env and $ETC/camera-manager.env"
fi
[ -f "$ETC/backup.key" ] || { openssl rand -out "$ETC/backup.key" 48; echo "   made $ETC/backup.key: COPY IT somewhere safe, off this machine. Backups cannot be read without it."; }
chown root:traffic "$ETC/api.env" "$ETC/backup.key"; chmod 640 "$ETC/api.env" "$ETC/backup.key"
chown root:traffic-cam "$ETC/camera-manager.env"; chmod 640 "$ETC/camera-manager.env"

echo "== build"
( cd "$APP/backend" && UV_PROJECT_ENVIRONMENT=.venv uv sync --frozen --no-dev )
( cd "$APP/vision" && UV_PROJECT_ENVIRONMENT=.venv uv sync --frozen --no-dev )
( cd "$APP/frontend" && npm ci --no-audit --no-fund && npm run build \
  && cp -r .next/static .next/standalone/.next/static && { [ -d public ] && cp -r public .next/standalone/public || true; } )
chmod -R a+rX "$APP"

echo "== services"
install -m 644 "$APP"/deploy/systemd/*.service "$APP"/deploy/systemd/*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now traffic-api.service traffic-worker.service traffic-web.service traffic-backup.timer traffic-restore-drill.timer
# The camera manager only where cameras are reached (the control room or the depot).
systemctl enable traffic-camera-manager.service
systemctl restart traffic-api.service traffic-worker.service traffic-web.service

echo
echo "Installed. Next:"
echo " 1. Set PUBLIC_WEB_URL, PUBLIC_API_URL and the PRIVACY_* lines in $ETC/api.env, then: systemctl restart traffic-api"
echo " 2. Put TLS in front (deploy/nginx.conf), and open only 443 to the outside."
echo " 3. On the camera server: systemctl start traffic-camera-manager"
echo " 4. Hide other users' processes (the camera stream password is on ffmpeg's command line):"
echo "    add 'proc /proc proc defaults,hidepid=2 0 0' to /etc/fstab and run: mount -o remount /proc"
echo " 5. Copy $ETC/backup.key off this machine. A restore drill runs on the 1st of each month (deploy/restore-drill.sh); Administration shows if it fails."
echo " 6. Create the first state administrator (asks for the password twice):"
echo "    cd $APP/backend && sudo -u traffic sh -c 'set -a; . /etc/traffic/api.env; .venv/bin/python -m scripts.first_admin --help'"
