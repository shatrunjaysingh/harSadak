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

## How much it carries (load test)

`backend/scripts/load_test.py` drives a running API with many cameras sending
detections and officers reviewing (sign in, list, open a case, look at its frame). It
refuses any database whose name lacks "load". Run it against a scratch database before
sizing a server, and again on the state's server before go-live.

**Measured 23 Dec 2026.** Everything ran on one development laptop: a 4-core Intel Mac,
one API process, Postgres, and the load generator.

| Cameras (6 detections a minute each) | Stored per second | Officers: open a case, median / 95% | Problems |
|---|---|---|---|
| 60, with 10 officers | 5.5 (all) | 23 / 119 ms | none |
| 200, with 30 officers | 17 | 48 / 729 ms | 40 camera sends told "busy" and sent again |
| 400, with 30 officers | 23 (the most this laptop stores) | 126 / 908 ms | 647 told "busy"; officers unaffected |

Six detections a minute from every camera is far above a real junction's rate (a few an
hour to a few a minute). One such machine therefore carries a few hundred cameras with
room to spare. Above what it can store, cameras are told "busy, send again in 10 s" at
once (`INGEST_CONCURRENCY`, default 8), and the camera software sends again for about 2
minutes. This keeps database connections free for officers' screens.

Storage was about 190 KB per detection for a 1280 x 720 frame, mostly the picture. A
camera sending one detection a minute needs about 0.27 GB a day, or about 100 GB a year
before the retention rules remove rejected cases.

What the first run found and fixed:
- A single lock held every camera upload in one queue, including writing the frame to
  disk. There is now one lock per vehicle track, and case numbers come from a sequence.
  Challan numbers are still gapless.
- An overload once held every database connection for 30 s, so officers' screens
  failed. Uploads are now gated, and the pool is set with `DB_POOL_SIZE` and
  `DB_MAX_OVERFLOW`.
- Password checks blocked the whole server. They now run off the main loop.

Signing in is slow on purpose (scrypt): about 1 s on this laptop, and 4–9 s when 30
officers sign in in the same second at full load.

The background jobs (message sending, silent-camera alerts, server health, retention and
rewards) run in their own service, `traffic-worker`. The API runs none of them
(`RUN_BACKGROUND_JOBS=false` in both units), so a slow job never takes CPU from officers
or cameras, and restarting the API does not stop messages going out. Exactly one worker
may run. The API itself stays one process for now: its sign-in, report and dashboard
rate limits are kept in memory, so with more processes each would allow its own share.
Those limits must move into the database before adding API processes.

## Not done by the installer

- TLS certificates, the firewall, the state's single sign-on.
- Object storage for evidence (S3 or the state data centre's equivalent): evidence
  is on the server's disk, so size it: about 1 GB a day per 100 cases with video.
- Containers. The services are plain systemd units; a Docker image can come later
  if the state data centre asks for one.
- High availability: one server. A second server restored from the nightly backup
  is the recovery plan for the pilot (up to a day of data at risk; keep the depot's
  copies of dashcam files until the next backup).
