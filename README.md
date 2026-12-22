# HarSadak (हर सड़क)

**HarSadak (हर सड़क)** means “every road”: road rules followed on every road, not only near cameras.

HarSadak helps state traffic police enforce road safety beyond fixed cameras: it finds
helmetless riding, triple riding and wrong-side driving in video, builds an evidence
case, and lets an authorised officer approve or reject every challan. A citizen app
lets people report violations; those reports lead to **warnings only, never challans**.

First state: Jharkhand. Status: planning; nothing built yet. See [docs/PHASE0-PLAN.md](docs/PHASE0-PLAN.md) and, for the team filming training footage, [docs/FIELD-CAPTURE-GUIDE.md](docs/FIELD-CAPTURE-GUIDE.md).

## Parts

| Folder | What | Stack |
|---|---|---|
| `vision/` | Detection, tracking, helmet, plate reading, face blur (GPU service) | Python, ONNX Runtime, OpenCV |
| `app/` | Cases, evidence, officer decisions, audit chain, challans | Python, FastAPI, SQLAlchemy, Postgres |
| `web/` | Officer and supervisor screens | Next.js, React, Tailwind |
| `mobile/` | Citizen reporting app (warnings only) | React Native (Expo), Android first |

HarSadak calls Indicus-AI over its API (notices, certificates, citizen helpline).
Officers and state staff use only HarSadak; nobody logs into Indicus.

## Rules that never change

- Only an authorised officer can approve a challan. No API, schedule or batch path approves.
- Every action writes its audit entry in the same transaction, or fails.
- Number plates only: no face recognition, faces blurred in everything saved.
- Phone reports never become challans.
- Only models and data whose licences allow selling to a government. No Ultralytics, YOLOv7 or InsightFace weights.
