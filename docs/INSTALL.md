# Installing on a state server

One server (or two: the camera manager can run in the control room, beside the cameras)
running Ubuntu 22.04 or 24.04.

| Part | Service | Listens on |
|---|---|---|
| API, background senders, camera-silence watch | `traffic-api` | 127.0.0.1:8010 |
| Web app (officers, citizens, owners) | `traffic-web` | 127.0.0.1:5174 |
| Camera manager (records and checks each camera) | `traffic-camera-manager` | — (calls the API) |
| Encrypted backup, daily 02:00 | `traffic-backup.timer` | — |

## Install

```
git clone <repository> && cd <repository>
# copy the vision models into vision/models (they are not in git)
sudo ./deploy/install.sh
```

It installs packages, makes the service users, the database and every secret
(`/etc/traffic/*.env`, readable by the service only), builds, and starts the
services. Running it again updates the code and keeps secrets and data.

Then, as it prints:

1. Set `PUBLIC_WEB_URL` / `PUBLIC_API_URL` in `/etc/traffic/api.env`.
2. TLS in front: `deploy/nginx.conf`. Only 443 open to the outside.
3. Start the camera manager where the cameras are reachable.
4. `hidepid=2` on `/proc`: a camera's stream address (with its password) is on ffmpeg's command line.
5. Copy `/etc/traffic/backup.key` somewhere safe, off the server.
6. Create the first administrator: `scripts/first_admin.py`. Everyone else is created in the app.

## Backups

`deploy/backup.sh` writes the database (`pg_dump`) and every evidence file, each
encrypted with AES-256 under `/etc/traffic/backup.key`, with checksums, and keeps
14. Copy `/backup/traffic` off the machine as well (the state's backup system, or
`rsync` to a second server): a backup on the same disk is lost with it.

`deploy/restore.sh <backup> <empty database> <empty folder>` refuses to write into
anything that is not empty, checks the checksums first, and ends by telling you to
run the audit-chain check. Tested: a full restore of the development data gave the
same row counts, the same 39 evidence files, and an intact audit chain.

**The restore drill** (`deploy/restore-drill.sh`, run by `traffic-restore-drill.timer`
on the 1st of each month at 04:00) does the practice for you. It restores the newest
backup into the scratch database `traffic_drill` and a scratch folder, then checks:
- the audit chain is unbroken;
- every evidence file is present and matches its SHA-256;
- the restored history matches the live one up to the backup.

It then wipes the copy, pass or fail. The result goes to `/backup/traffic/last-drill.json`,
and server health alerts the state administrators if a drill failed or none passed in
35 days. Run it by hand after any change to the server:
`sudo -u traffic env $(cat /etc/traffic/api.env | xargs) BACKUP_DIR=/backup/traffic BACKUP_KEY_FILE=/etc/traffic/backup.key /opt/traffic/deploy/restore-drill.sh`.
Tested on the development data, 23 Dec 2026: 225 audit entries intact, 39 of 39
evidence files matching, history identical to live, done in 2 seconds.

## Server alerts and retention

The API checks itself every 5 minutes: disk space, the last backup (`last-ok.json`,
written by `backup.sh`), messages stuck or failing, NIC files not uploaded or not
numbered, NIC's payment report, the camera manager, and the audit chain (daily). A
problem goes by WhatsApp or SMS through Indicus to every state administrator with a
mobile on record, and again each day while it lasts. Give at least two of them a
mobile. Administration → Rules shows the checks.

Personal data is removed on the periods set under Administration → Rules (DPDP Act).
Removed files stay in the backups until those age out (14 days).

## Not done by the installer

- TLS certificates, the firewall, the state's single sign-on.
- Object storage for evidence (S3 or the state data centre's equivalent): evidence
  is on the server's disk, so size it: about 1 GB a day per 100 cases with video.
- Containers. The services are plain systemd units; a Docker image can come later
  if the state data centre asks for one.
- High availability: one server. A second server restored from the nightly backup
  is the recovery plan for the pilot (up to a day of data at risk; keep the depot's
  copies of dashcam files until the next backup).
