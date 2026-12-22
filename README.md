# HarSadak

Road safety enforcement for Indian state governments: cameras find helmetless riding, triple
riding and wrong-side driving anywhere the state has video, the system prepares the case, and an
officer decides. First state: Jharkhand. Agentic work (notices, summaries, voice) runs on the
Indicus platform over its API; officers use only this application.

| Folder | What |
|---|---|
| `backend/` | FastAPI + Postgres: cases, evidence, officer decisions, challans, audit log |
| `frontend/` | Next.js officer app and public page, in the Indicus design |
| `vision/` | Detection pipeline (YOLOX, YuNet face blur, tracking, violation rules) |
| `mobile/` | Citizen reporting app (warnings only) |
| `docs/` | Phase 0 plan, field capture guide |

## Data security

- Every officer has one area (state, district or zone). Every query is limited to it; a case
  outside it answers "not found".
- Owner name, address and phone are encrypted at rest, never sent to the browser, never logged,
  never sent to an AI model. They are decrypted only to print an approved challan.
- Evidence is stored under its SHA-256 and checked on every read. Every view and decision is in a
  hash-chained audit log that the database refuses to update or delete.
- Only an officer approves, and only after checking the plate, confirming the vehicle, and
  seeing the current evidence. No PHI is stored. Crash injury data, if added, must be treated as PHI.
- Two-step sign-in (authenticator app) can be required for every officer. Idle sessions end after
  15 minutes. Live GPS from patrol vehicles is deleted after 30 days, and stream passwords are never
  sent to the server. See docs/RUNNING-LIVE.md.

## Run it locally

```bash
createdb traffic && createdb traffic_test
cd backend && uv sync && uv run alembic upgrade head
uv run python -m scripts.seed          # areas, demo cameras, officers; passwords in backend/.dev-credentials
uv run uvicorn app.main:app --port 8010
uv run python -m scripts.demo_cases    # synthetic sample cases
uv run pytest -q

cd ../frontend && npm install && npm run dev   # http://localhost:5174
```

Outside development the backend refuses to start without `PII_ENCRYPTION_KEY`, a strong
`SESSION_SECRET` and `INGEST_TOKEN`, and `COOKIE_SECURE=true`. See `backend/.env.example`.

## Who sees what

| Role | Can |
|---|---|
| Reviewer | Decide camera cases, citizen reports and appeals in their zone |
| Supervisor | Same, plus the patrol plan and the officer list for their district |
| Administrator | Create and manage officers in their area. Does not decide cases |
| State administrator | Also government connections, modules, warning period, pilot/control areas |
| Auditor | Read everything in their area, including the audit log. Changes nothing |

Public pages: `/report` (citizen report → warning), `/report/status`, `/challan` (see, pay or appeal).
