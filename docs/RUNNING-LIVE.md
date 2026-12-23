# Running live

How to run cameras all day, what each piece checks, and what the state's IT team must
set up before real officers use it. For recording trial footage, see FIELD-CAPTURE-GUIDE.md.

## 1. A camera feed

One program per camera, on the computer that receives its video (in the control room or
a small computer in the vehicle):

```
cd vision
export INGEST_URL=https://<server>   INGEST_TOKEN=<from the server's .env>
export CAMERA_STREAM='rtsp://user:password@10.0.0.5:554/stream1'   # not on the command line
uv run python -m pipeline.live --camera cameras/jsr-z1-01.json --stream
```

- The stream is recorded in 10-minute pieces. Each frame is stamped with the moment it
  arrived. A piece is checked as soon as it is complete, so a case appears 10 to 15
  minutes after the event. That is near real time, enough for challans. It cannot stop a
  vehicle at the next junction.
- If the stream drops, it reconnects: after 2 s, then 4, 8, and so on, up to every minute.
  A camera that vanishes is noticed within 10 s.
- Pieces that produced a case are kept 30 days for court (`KEEP_DAYS`). The rest are
  deleted once checked.
- Memory cards, NVR exports and bodycam docks use `--watch FOLDER` instead of `--stream`.
  A file is taken once it has stopped growing for 30 s. Done files are remembered in
  `FOLDER/.processed.json`, so a restart does not send a file twice.
- Run it as a service that restarts on failure (systemd on Linux, launchd on a Mac). It
  stops cleanly on SIGTERM and tells the server it was stopped.

Speed (measured 23 Dec 2026 on a 2018 4-core Intel laptop, no GPU):

| | Every 2nd frame | Every 4th (about 6 checks a second: the default) | Every 5th |
|---|---|---|---|
| Cases found (3 known) | 3 | 3, same moments | 2, plus 1 extra |
| Time for 41 s of video | 78 s | 40 s | 31 s |

- About 6 checks a second (`--per-second 6`, the default; every 4th frame of a 25 fps camera) keeps up with one
  camera on that laptop. A busy 1080p junction (the Hyderabad clip) ran about 2 times slower than real time. A current data-centre server
  with 16 or more cores should handle several cameras; measure it with one real clip
  before buying anything.
- **Zooming in (`--tiles`) costs 4 to 8 times more.** At 1920x1080 it managed under one
  frame a second. Frame cameras close (two lanes, within about 25 m) so it is not needed.
- **OpenVINO** (`uv sync --extra fast`) runs the same model with identical results. On
  this laptop it was no faster than current OpenCV, which the system already uses. Try
  it on the state's server and keep it only if it measures faster. Make sure its usage
  telemetry stays off (opt-in only).
- A GPU is needed only for many cameras per computer, or for cases within minutes.

## 2. The time on each frame

The challan and the Section 63 certificate state where each time came from, and how far
that clock was from standard time.

- The receiving computer checks its clock every 30 minutes against `samay1.nic.in` or
  `samay2.nic.in` (NIC, following NPL's national time). Set `NTP_SERVERS` to the state data
  centre's own server if it has one. Check by hand: `uv run python -m pipeline.clock`.
- **The computer must keep automatic time (NTP) on.** The check measures the clock; it
  does not set it.
- **Live streams** are timed by the receiving computer, the clock that is checked. This
  is the strongest form.
- **Memory cards** carry the camera's own time, which we cannot check from here. Those
  cases say "Not checked", and the challan says so. To make them strong, set the camera to
  NTP where it can be set. Otherwise, each time the card is collected, photograph the
  camera's clock beside a phone showing standard time, and keep that photograph with the
  card log.
- A frame more than 30 s off cannot become a challan. 2 s to 30 s off is shown as
  "Slightly off" on the case.

## 3. GPS from a patrol vehicle

Two ways, depending on what the vehicle has:

- **The phone page.** An officer in the vehicle opens **Vehicle GPS** on a phone, chooses
  the vehicle's camera and taps Start. The phone sends its position every second, in a
  batch every 10 s. If the network drops it holds the readings (in memory, not on the
  phone) and sends them later. Keep the screen on, the phone on charge, and the phone on
  the dashboard. The page needs the site on https.
- **A tracker or the camera's own log.** A device can post to `/api/v1/ingest/gps` with the
  ingest token. A GPX or CSV log copied with the footage goes in through `--gps-dir`.

A frame is placed by the reading nearest its time, within 3 s and accurate to 30 m.
Otherwise the case cannot become a challan. Raw readings are deleted after 30 days
(`GPS_KEEP_DAYS`). Each case keeps the position of its own frames.

## 4. Camera health

Supervisors and administrators see **Camera health**: each camera's last report, last
frame, video waiting, clock offset and, for vehicles, the last GPS. A camera silent for
5 minutes shows a red strip on every screen. It is recorded once in the audit log
(`camera.silent`), and its return is recorded too (`camera.back`).

| Status | Means | Do |
|---|---|---|
| Silent | no report for 5 min, stream down, or the software was stopped | send someone; check power and network |
| Falling behind | more than 15 min of video waiting | GPU, `--every 3`, or fewer tiles |
| Clock | not checked, or more than 2 s off | turn on automatic time on that computer |
| No GPS | vehicle camera with no position for 5 min | start Vehicle GPS on the phone |

## 5. Sign-in

- Sessions end after **15 minutes without use** (`IDLE_MINUTES`). A warning appears one
  minute before. Cookies end after `SESSION_HOURS` in any case.
- **Two-step sign-in.** Each officer can switch it on under *Password* (their account
  page). They scan a QR code with any authenticator app and get 8 one-time recovery
  codes. The state administrator then turns on *Two-step sign-in for every officer* in
  Administration → Rules. From then on, officers without it can only set it up. An
  administrator must set up their own first; the switch refuses otherwise.
- For a lost phone, the officer uses a recovery code, or an administrator in their area
  presses **Reset 2-step** on the Officers list. Every step is in the audit log.

## Before real officers use it

1. The server on https with `COOKIE_SECURE=true`, strong `SESSION_SECRET` and
   `INGEST_TOKEN`, and the `PII_ENCRYPTION_KEY` held by the state. The server refuses to start
   otherwise.
2. Two-step sign-in required for every officer.
3. Automatic time on every receiving computer. Camera health shows no "Clock" warnings.
4. Every fixed camera surveyed (Administration → Cameras and locations). Every vehicle
   has a phone or tracker sending GPS.
5. A week with Camera health all green before the first challan.


## Many cameras: the camera manager

Connect cameras in **Vehicles and cameras** (stream address, encrypted; or "copied at the
depot" for vehicles and body cameras) and switch them on. Then, on a server inside the
control room or depot network:

    INGEST_URL=https://... INGEST_TOKEN=... uv run python -m pipeline.manager --depot /data/depot

It asks the server every minute what to run, runs one camera program per camera, restarts
any that stop and stops any switched off. Depot cameras are read from `/data/depot/<camera id>/`.

The recorder copies the camera's stream as it arrives (no re-compression, sound dropped):
about 30 MB a minute per 4 Mbit/s camera, against about 190 MB before, and very little
processor time. It needs ffmpeg; without it the old recorder is used.

Note: ffmpeg is given the stream address, password included, on its command line, which
other users of that computer could see. Run it on a server only its administrators sign in to.

## Patrol vehicles and field staff

- A vehicle has a home area, the state's authorisation order and its expiry; its cameras each
  have a Rule 167A certificate and expiry. Footage recorded after either runs out cannot be
  approved as a challan (the case screen says why).
- Crew sign in with a **Field staff** account (sees no cases, owners or plates) on the phone that
  rides in the vehicle, open **On duty**, choose the vehicle and start the shift. They see only
  their vehicle's posting from today's random plan. The phone sends the vehicle's GPS, which all
  its cameras share, and the crew tap **Mark** when they see a violation; supervisors see shifts
  and marks in Vehicles and cameras.
- Citizens can record inside the app: no sound, a clock check, GPS at the marked moment, a
  fingerprint made when recording stops. Officers see these checks on the report. Still a
  warning only, never a challan.

## Messages and the helpline bot (Indicus Chat & Messaging)

Everything that goes to a person — a warning or challan notice to the vehicle owner, an update to someone who reported, a camera alert to a supervisor — waits in the outbox and is sent through Indicus every minute. Indicus sends it on the department's own WhatsApp number, falling back to SMS, and keeps opt-outs, the message log and delivery receipts. Each message carries the reference `harsadak:<id>`, so a retry never sends twice.

What is never sent:
- a demonstration challan;
- anything to a number that is not a real mobile (the sample registry's numbers are not), which is marked "cannot be sent" once and not retried.

Owner names and mobile numbers are decrypted only at the moment of sending, and go only to Indicus. The outbox screen shows the notice number, its state and delivery, never who it went to or what it said.

**Set up in Indicus** (needs an Indicus version with `POST /channels/send` and the Traffic department template; branch `harsadak-messaging` of the Indicus repository):
1. Connect → Channels: connect WhatsApp (Meta or a vendor) and SMS. For India, the SMS sender ID and templates must be registered on DLT in the department's name, and WhatsApp messages sent first by the department need templates approved by Meta.
2. API keys: make a key with the **Campaign operator** role (it holds `message:send`). The key used for agents and the document engine does not have it, on purpose.
3. Chat & Messaging → Connect a system → **Traffic department**: the address and key from step 2 below.

**Set up here** (Administration → Connections):
1. *Messages: WhatsApp and SMS* → Live, paste the Campaign operator key, the channel order (`whatsapp,sms`), and the WhatsApp template names and DLT template IDs. Test sends nothing; it only checks the key.
2. *Helpline bot* → Make a key. It shows the helpline address and the key once; put both in Indicus (step 3 above). The bot can then tell an owner about the warnings and challans on their verified mobile, or one notice when they give its number and the vehicle number together, and tell a citizen what happened to their report. It never gets owner names, addresses or numbers.
3. Administration → Officers → Camera alerts: add a mobile for each supervisor who should hear when a camera in their area stops sending video. Fixed cameras always alert; a vehicle's camera only while it is streamed.

Set `PUBLIC_WEB_URL` (owner portal links) and `PUBLIC_API_URL` (the address Indicus reaches this API at, https) in production.
