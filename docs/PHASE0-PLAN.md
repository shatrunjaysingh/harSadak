# HarSadak — Phase 0 build plan (Jharkhand demo)

> **HarSadak (हर सड़क, “every road”)**: road rules followed on every road, not only near cameras. The name is provisional; trademark and domain checks are still to do.
> Plan written December 2026. Background research: `docs/TRAFFIC-ENFORCEMENT.md` in the IndicusAI repo.
> Status: plan only, nothing built. Not legal advice; the legal points below must be confirmed with Jharkhand’s legal department.

## Decisions so far

| Decision | Choice |
|---|---|
| Product shape | **A separate application** with its own UI and brand. It calls Indicus over its API in the background. |
| Who logs in where | Officers and state staff use **only HarSadak**. Nobody from the state logs into Indicus or sees its UI. |
| Officer approval | Lives **in HarSadak**, recorded under the officer’s name. Indicus run approvals time out after 300 s (`APPROVAL_TIMEOUT_SECONDS` in `backend/app/services/runner.py`) and record the API key’s user, so they cannot be the legal approval. |
| Vision | **Built by us**, as a separate service on its own GPU machine, with licences that allow selling it. |
| First state | **Jharkhand**; pilot city Ranchi or Dhanbad. |
| Code | **A new repository, `harsadak`**, not inside the Indicus repo. |
| Voice and languages | **Sarvam AI** for speech and Indian languages, through Indicus. Camera vision stays on our fine-tuned open models. |
| Citizen phone app | Citizens record a photo or video of a violation; HarSadak sends the owner a **warning, never a challan**. |

## What Phase 0 must prove

Phase 0 is a demo for Jharkhand’s Transport Commissioner and the traffic police, not a product yet. In about **4 weeks**, show this end to end on real footage from a Jharkhand road:

1. Video in → HarSadak finds two-wheelers with **no helmet (rider or pillion)**, **triple riding** and **wrong-side driving**, and reads the plate.
2. Each finding becomes a **case** with evidence frames, the plate checked against a mock VAHAN record (make, model, colour).
3. An **officer** opens the case in HarSadak, approves or rejects it with a reason.
4. HarSadak produces a **challan PDF** with the evidence, a draft **BSA Section 63 certificate**, and a **notice in Hindi, Santali (Ol Chiki) and English**.
5. A screen shows the figures a state is now judged on: detections, share approved, share rejected and why.

Faces are blurred in everything an officer or citizen sees. No real challan is issued in Phase 0, and nothing goes to NIC.

**Earlier I said 3 weeks. Building our own vision model makes it 4**, because we have to collect and label footage and train two models.

## How HarSadak is put together

```
 Video files / camera clips
          │
          ▼
 ┌────────────────────┐   detections + frames   ┌───────────────────────────┐
 │  HarSadak Vision      │ ──────────────────────▶ │  HarSadak App (backend)      │
 │  (GPU service)     │                         │  cases · evidence · audit │
 │  detect · track ·  │                         │  mock VAHAN · challan PDF │
 │  helmet · plate ·  │                         └──────┬──────────────┬─────┘
 │  face blur         │                                │              │
 └────────────────────┘                     officer UI │              │ Indicus API
                                                       ▼              ▼ (service key)
                                             ┌──────────────┐  ┌──────────────────────┐
                                             │  HarSadak web   │  │  Indicus agents      │
                                             │  (officers)  │  │  notice writer ·     │
                                             └──────────────┘  │  certificate drafter │
                                                               └──────────────────────┘
```

Four deployable parts, all in a **new repository, `harsadak`** (separate from Indicus, so a state can be given HarSadak without the Indicus code):

| Part | Stack | Why |
|---|---|---|
| `harsadak/vision` | Python, ONNX Runtime (GPU), OpenCV | Runs on the GPU machine; same model files later run on vehicle units |
| `harsadak/app` | Python, FastAPI, SQLAlchemy, Postgres | Same stack as Indicus, so the team already knows it |
| `harsadak/web` | Next.js, React, Tailwind | Same as the Indicus frontend; its own brand and layout |
| `harsadak/mobile` | React Native (Expo), TypeScript, Android first | Citizen reporting app; needs reliable camera, GPS and large uploads, which a web wrapper does poorly |

Evidence files (frames, clips, PDFs) go behind a small storage interface: local disk in Phase 0, an S3-compatible store in the state data centre later.

## The vision service

### What it detects in Phase 0

| Violation | How | Needs our own training? |
|---|---|---|
| Triple riding | Detect people and motorcycles, count riders whose box sits on each motorcycle | No: works with a general detector |
| Wrong-side driving | Track each vehicle across frames; compare its direction with the lane direction drawn once per camera | No |
| No helmet (rider, pillion) | Crop each rider’s head, classify: helmet / no helmet | **Yes** |
| Number plate | Find the plate, then read it | **Yes**: Indian plates, including two-wheeler two-line plates |
| Face blur | Detect faces and blur them in every saved image | No |

We do **not** claim to detect whether a helmet is certified or the strap is fastened; video cannot show that reliably. Phase 0 is “no helmet at all”. Speeding stays with certified radar, as the law requires.

### Models and licences

Everything we ship must allow commercial use and sale to a government.

| Job | Model | Licence |
|---|---|---|
| Detect people, motorcycles, cars, plates | **YOLOX** (Megvii) | Apache-2.0 |
| Track across frames | **ByteTrack** | MIT |
| Helmet classifier | Small image classifier (e.g. MobileNetV3 or EfficientNet-B0 from torchvision) fine-tuned on our crops | BSD-3 (torchvision) |
| Read plates | **PaddleOCR** recognition model, fine-tuned on Indian plates | Apache-2.0 |
| Find faces to blur | **YuNet** (OpenCV Model Zoo) | MIT |

**Do not use in the product:**
- **Ultralytics YOLOv5/v8/v11**: AGPL-3.0, needs a paid licence to sell. AnnotateMe uses YOLOv8 for pre-labelling; that is fine inside our labelling tool, but no Ultralytics weights go into HarSadak.
- **YOLOv7**: GPL-3.0.
- **InsightFace models** (SCRFD and others): non-commercial only.
- **Public datasets with research-only terms** (likely including IIIT Hyderabad’s IDD and many Kaggle helmet sets): fine for reading and comparison, not for training what we sell. Check each licence before use.

Each model file is stored with its version and checksum, and every detection records the model versions that produced it, so a challan can always say which model flagged it.

### Footage and labelling

Labelled footage is needed **once, to train the models**. After launch, footage comes from the state’s cameras, police-vehicle cameras and the citizen app, and every officer decision becomes a new label. Indicus does not analyse video; HarSadak Vision does.

Plan for about **8–10 hours of video** from 3–4 locations in Ranchi (day, dusk, night, rain if possible), giving roughly:
- **15,000–20,000 rider head crops** for the helmet classifier;
- **5,000+ plate crops** for plate detection and reading.

#### Where the training footage comes from

| # | Source | Strengths | Difficulties | Speed |
|---|---|---|---|---|
| 1 | **Our own field team in Ranchi** (see [FIELD-CAPTURE-GUIDE.md](FIELD-CAPTURE-GUIDE.md)) | We control angles, times and places; footage from a moving car matches the police-vehicle use | DPDP, police may stop filming at junctions, team safety, limited variety | Fast |
| 2 | **The state’s existing cameras** (Ranchi, Dhanbad, Bokaro) under a data-sharing letter | Most realistic; proves HarSadak on the state’s own cameras | Needs official permission | Slow |
| 3 | **Staged clips with paid, consenting volunteers** | No privacy issue; rare violations on demand; safe for the pitch | Not natural traffic; never the only source | Fast |
| 4 | **Synthetic data**: generated Indian plates (fonts, dirt, blur, angle, two-line plates); rendered scenes | Cheap, unlimited, no privacy issue; strong for the plate reader | Limited help for helmets | Fast |
| 5 | **Open datasets with a commercial-use licence** | Free head start | Many Indian sets are research-only; check every licence | Fast |
| 6 | **Jharkhand institute partner**: IIT (ISM) Dhanbad or BIT Mesra | Local credibility; collection under research ethics | Commercial-use rights in writing; slower | Medium |
| 7 | **Fleet dashcams** (buses, delivery, trucking) | Real roads statewide, moving-vehicle view | A contract per fleet; clean out private data | Medium |
| 8 | **Data-collection vendor** | They handle collection, consent and labelling | Cost; uneven quality | Medium |
| 9 | **Live cases after launch**: officer decisions, citizen reports (consent in app terms) | Best data over time, free | Only after launch | Later |

**Plan:** week 1, sources 4 and 5 to get first models running; weeks 1–2, the field team (1) and staged clips (3); in parallel, ask Jharkhand for camera footage (2) and approach IIT (ISM) or BIT Mesra (6); after launch, source 9 takes over.

#### Privacy rules for all footage we collect

Faces and plates are personal data under the DPDP Act. Until a lawyer confirms our position:
- **No audio.** It does not help detect violations and records conversations.
- Faces blurred when footage is taken in; raw video only on an encrypted disk, deleted once training is done (target: 90 days).
- A written note of the purpose, kept with the data.
- Staged clips only in the pitch, so no member of the public appears in it.

#### Labelling

**Label in AnnotateMe**, our own annotation platform. The model draws boxes first; people only correct them. Three label sets: plate box and plate text, head box with helmet / no helmet, motorcycle box. Two labellers on a 10% sample to measure agreement. Rough effort: **1–2 weeks for one or two labellers**, to be re-estimated after the first day.

### Quality gates (internal, not promises to the state)

Measured on held-out footage from a location the models never trained on:

| Check | Phase 0 gate |
|---|---|
| “No helmet” flags that an officer would agree with (precision) | ≥ 90% |
| Plates read exactly right on clear frames | ≥ 80% (VIOLA reports about 81%) |
| Faces left unblurred in saved images | 0 in a 500-image audit |
| Wrong owner after the VAHAN make/colour check | 0 in the demo set |

Low-confidence cases are never dropped silently: they go to the officer marked “low confidence”, and a missed plate goes to manual entry.

### Hardware

- **Phase 0:** one workstation or cloud machine with an NVIDIA GPU (e.g. an L4 or RTX 4090), processing recorded video, not live feeds.
- **Later (Phase 3, vehicle cameras):** NVIDIA Jetson Orin units on police vehicles, running the same ONNX models through TensorRT.

## Image sources: what can catch a violation and what cannot

Every source posts to the same ingest endpoint with a camera record (its `kind`, its area and,
for challans, its Rule 167A approval). Only sources that see a number plate and a rider's head
can start a challan case.

| Source | Sees plate and helmet? | Use | Status |
|---|---|---|---|
| Fixed pole cameras, Smart City / ITMS CCTV (Ranchi Smart City ICCC) | Yes | Challan cases | Phase 0 (recorded footage), live feeds after |
| Police-vehicle and bus dashcams | Yes | Challan cases away from fixed poles | Phase 0 test footage |
| Body-worn cameras | Yes | Challan cases at checkpoints | After Phase 0 |
| Toll plaza cameras (NHAI) | Yes, cars and trucks | Wrong side, seat belt later | Needs NHAI data sharing |
| Drones | At low altitude, sometimes | Wrong side and crowding at junctions; plate reads unreliable | After Phase 0, needs state notification and DGCA rules |
| Citizen phone reports | Yes | **Warnings only**, never a challan | Weeks 5–6 |
| Satellite imagery | **No** | Planning only (below) | Optional, after Phase 0 |
| Street-level imagery (Mapillary, open licence) | Sometimes | Training data and road context, never enforcement | Check licence per use |

### Why satellites cannot catch violations

- Most high-resolution commercial satellites resolve about 30 cm per pixel; a few newer ones aim
  for about 10 cm. A helmet is about 25 cm across, so it is one to three pixels seen from directly
  above, and a plate's characters (about 5 cm, on a vertical surface) are not visible at all.
- A satellite passes over a spot once or twice a day, for a moment. Violations last seconds.
- Satellite images are not a CMVR Rule 167A approved device, so they could never support a challan.

### What satellites are good for here

- **Where to put cameras.** Combine satellite road maps with IRAD crash locations to rank stretches
  with many deaths and no camera. This is the "every road" argument in numbers.
- **Road context for each camera.** Lane geometry, junctions, schools and markets near a site.
- **Changes over time.** New bypasses and widened roads that need lanes redrawn.

Sources: ISRO Bhuvan (free, Indian, fits a government buyer), Sentinel-2 (free, 10 m, only for
large features), Google/Esri basemaps (licence limits on analysis; check before use), and paid
high-resolution imagery (Maxar, Planet, NRSC via ISRO) only if a state asks for it.

## The HarSadak app

### Case life cycle

```
detected → plate_checked → ready_for_review → approved ──→ challan_issued → notified → paid / appealed → closed
                                     │
                                     └──→ rejected (reason recorded)
```

Phase 0 stops at `notified` (a generated notice, not sent).

### Main records

| Record | Key fields |
|---|---|
| `Camera` | id, place, GPS, lane direction drawn on a sample frame, owner (state / police vehicle) |
| `Detection` | camera, time, violation type, boxes, confidence, model versions, evidence file ids |
| `EvidenceFile` | kind (frame, clip, plate crop, PDF), storage path, **SHA-256**, created at |
| `VehicleLookup` | plate, result from (mock) VAHAN: make, model, colour, owner name, address, match / mismatch |
| `Case` | detections, plate, status, priority, confidence band |
| `OfficerDecision` | case, **officer id and name**, approve / reject, reason, time, the evidence hashes the officer saw |
| `Challan` | case, offence and MV Act section, fine, PDF evidence id, certificate evidence id |
| `Notice` | challan, language, text, PDF id |
| `AuditEntry` | actor, action, record, time, **hash of the previous entry** (append-only chain) |

### Rules that are fixed in code, not left to AI

- **Only an officer can approve a case.** No API, schedule or batch path can approve. There is no “approve all”.
- **The audit write is part of the same transaction** as the action. If the audit entry cannot be written, the action fails.
- **Evidence is never deleted while a case or appeal is open.** Footage with no violation is deleted after a set period (7 days proposed).
- Officers log in to HarSadak with their own accounts and roles (reviewing officer, supervisor, administrator). In the pilot this can link to the state’s login system.

### Officer review screen

One case at a time: best frame and short clip, plate crop with the plate as read (editable), the VAHAN record beside it with any mismatch in red **and** in words, violation type, confidence. Buttons: **Approve**, **Reject** (with a fixed list of reasons plus free text), **Need more evidence**. Keyboard shortcuts, so an officer can clear a case in under 30 seconds.

## Citizen reporting app (warnings only)

Citizens see violations everywhere cameras don’t. The app lets them report one; HarSadak checks it and sends the vehicle owner a **warning**, not a fine.

### Why warnings, not challans

- A phone is **not an approved device** under CMVR Rule 167A, and courts and MoRTH (May 2026) have refused challans based on phone footage. A warning carries no penalty, so it needs no approved device.
- It still does what the research says matters: the rider learns they **can be seen anywhere**.
- Repeat warnings for the same vehicle, and clusters of reports at one place, tell the police **where to send patrols and interceptors**, which can then issue lawful challans (Layer 2).

### How a report flows

```
capture in app → upload → HarSadak Vision checks it → plate checked against VAHAN → reviewer check → warning by SMS / WhatsApp
                                                                                      └→ repeat vehicle or hotspot → flagged for patrol
```

### Rules

| Rule | Why |
|---|---|
| **Capture only inside the app**, never from the gallery | Time, GPS and a SHA-256 hash are taken at the moment of capture, so footage cannot be edited or reused. Indicus Forensic AI checks can be run on doubtful uploads. |
| **No recording while driving** | The app warns and blocks capture above walking speed unless the reporter confirms they are a passenger. A safety app must not cause crashes. |
| **The reporter stays anonymous** to the vehicle owner | The warning never names or shows the reporter. |
| **Faces blurred**, plates kept | Same as every other HarSadak image. |
| **A person checks before any warning goes out** in Phase 0–1 | Low volume at first; later, AI-checked reports with random sampling. |
| **No cash rewards** | Delhi’s Traffic Prahari pays up to ₹50,000 a month; paying per report invites people to film for money. We use thanks and badges instead. |
| **Abuse limits** | Phone-number login with OTP, a daily report limit, and reporters whose reports are often rejected lose priority. |
| **Warning text** | Hindi, Santali and English templates: what was seen, where and when, the risk, and that a repeat may lead to enforcement. |

### What the reporter sees

Record → choose violation (no helmet, triple riding, wrong side, other) → send. Later: “checked, warning sent” or “could not confirm”, with the reason.

### When

The app adds about **2 weeks** to Phase 0 (weeks 5–6, after the camera pipeline works, because it reuses the same vision, plate check and review screen). It makes a strong demo moment: a phone in the commissioner’s hand, a report, and a warning arriving on a test number.

## What Indicus does in Phase 0

HarSadak calls Indicus with a service key, using the existing API:
- `POST /api/v1/agents/{agent_id}/runs` to start a run, with the case details as input;
- `GET /api/v1/runs/{run_id}/events` to stream the result.

Two agents, set up by our team in a HarSadak workspace:

| Agent | Input | Output | Human check |
|---|---|---|---|
| **Notice writer** | Approved challan fields | Notice text in Hindi, Santali (Ol Chiki) and English | Notices are built from **fixed templates translated by a human translator**; the agent fills in the case details and checks the result, it does not write free text. Santali especially needs a native speaker’s sign-off on every template. |
| **Certificate drafter** | Evidence list with hashes, camera, officer | Draft BSA Section 63 certificate | The officer signs it; the draft is never final on its own. |

Neither agent has tools that act on anything, so the auto-approve behaviour for API runs (`backend/app/services/runner.py:904`) does not affect Phase 0. **It must be fixed before Phase 1**, when the citizen helpline agent can send messages.

## Sarvam AI: voice and Indian languages

Sarvam’s models are language, speech and document models. They are **not** used for the cameras: finding and tracking riders, helmets and plates in video at 25 frames a second, with exact boxes as evidence, needs small detection models (YOLOX, PaddleOCR) fine-tuned on Jharkhand footage. “Our own model” means fine-tuning those open models, not building from scratch.

Where Sarvam is used, connected through Indicus (which runs the helpline and messaging):

| HarSadak need | Sarvam model | Notes |
|---|---|---|
| Citizen voice helpline: understand callers | **Saaras** (speech to text) | Sarvam’s docs list **Santali (`sat-IN`)** among supported languages, with Hindi and English. Khortha and Nagpuri are not separate codes; test how Hindi handles them. |
| Helpline: speak replies | **Bulbul** (text to speech) | Reported to cover 11 Indian languages; **Santali voice not confirmed**. Fallback: pre-recorded Santali prompts. |
| Notices and warnings in Hindi and Santali | Sarvam language / translation models | Only to fill and check **human-translated templates**; a native Santali speaker signs off every template. |
| Second opinion on doubtful camera cases | Vision-language model on 2–3 key frames of a flagged case | Sarvam Vision is built for documents; **test it** against a general vision-language model before choosing. Never every frame, never in place of the officer. |

**Cost (hosted API, published rates, December 2026, excluding GST; confirm before quoting):** speech to text about **₹0.49–0.50 per minute**; Sarvam voice agents **₹3.00–3.50 per minute**. Maharashtra’s 2-year Sarvam rollout across departments was approved at ₹11.26 crore, with a ₹3-per-minute usage fee in the pilot.

**Data:** Maharashtra’s order says Sarvam runs on infrastructure entirely within India. That is hosted in India, not inside the state’s own data centre. Before the pilot, ask Sarvam for: an on-premise or state-data-centre option and its price, whether audio is kept or used for training (it must not be), and a data-processing agreement under DPDP.

**Phase 0:** not needed for the camera demo. Add it in Phase 1 with the helpline. A short Santali test (10–20 recorded phrases from native speakers) is worth doing early, because Santali support is the strongest reason to choose Sarvam.

Sources: [Sarvam speech-to-text docs](https://docs.sarvam.ai/api/getting-started/models/saaras), [Sarvam voice-agent pricing](https://docs.sarvam.ai/voice-agents/pricing), [YourStory on Maharashtra](https://yourstory.com/ai-story/maharashtra-approves-rs-11-26-crore-sarvam-ai-rollout), [AI Tech Connect on Sarvam’s models](https://aitechconnect.in/news/sarvam-multilingual-stack-vision-bulbul-asr).

### Indicus work needed (shared with the election apps)

| Item | Needed by |
|---|---|
| Runs started through the API must not auto-approve tool calls | Phase 1 |
| Webhook to tell an outside app when a run finishes | Phase 1 (Phase 0 uses the events stream) |
| Small Python client for outside apps (HarSadak, election apps) | Phase 0, nice to have |
| An install that runs entirely in an Indian state data centre | Pilot |

## Schedule (camera pipeline in 4 weeks, citizen app in 2 more)

| Week | Vision | App and web |
|---|---|---|
| **1** | Pipeline on general detector + tracker: triple riding and wrong-side working on sample video. Start footage collection. | New `harsadak` repo. Case model, evidence store with hashes, audit chain, mock VAHAN with sample records. Officer login. |
| **2** | Label in AnnotateMe: heads and plates. Face blur in place. | Officer review screen. Detections → cases. Reject reasons. |
| **3** | Train helmet classifier and plate reader. Measure against the gates. | Challan PDF and draft certificate. Indicus notice writer and certificate drafter connected. Templates sent for translation. |
| **4** | Run the full demo set end to end; fix the worst errors. | Results screen (detections, approved, rejected and why). Demo script and a 5-minute recorded walkthrough. |
| **5** | Check uploaded phone clips (shaky, vertical, close up) | Citizen app: capture with time, GPS and hash; upload; OTP login. |
| **6** | Tune for phone footage | Warning flow by SMS / WhatsApp through Indicus; reporter status screen; repeat-vehicle and hotspot list. |

## What we need from Jharkhand (or before we ask)

- A contact in the Transport Department or traffic police for the demo.
- If possible, a letter allowing us to use footage from 2–3 existing cameras in Ranchi or Dhanbad for the demo.
- Later (pilot): NIC e-Challan and VAHAN access through the state, reviewing officers, IRAD crash data.

## Risks

| Risk | What we do |
|---|---|
| Helmet or plate accuracy too low on night footage | Demo on day and dusk footage; show night as “in progress” honestly; low-confidence cases go to officers, never dropped. |
| Collecting road footage without a state letter | Blur faces at intake, keep raw video encrypted and short-lived, use staged clips for the pitch. |
| Santali notice quality | Human-translated templates only; native-speaker sign-off. |
| Jharkhand figures in the pitch | News reports say 4,114 deaths in 2024 and 3,550 in January–September 2026; check against state data before the pitch. |
| Building vision ourselves takes longer than planned | The vision service has one interface; a partner’s detections can be fed in instead without changing the app. |

## After Phase 0

- **Phase 1:** take in detections from one existing camera vendor in Jharkhand; real officer review; export to NIC e-Challan (by file, then by API once the state grants access); citizen helpline on WhatsApp and voice through Indicus.
- **Phase 2:** random patrol planner using IRAD crash data.
- **Phase 3:** HarSadak Vision on 20–50 police vehicles.

## The workflow, as built (Dec 2026)

The six steps from the government deck, and what each does today.

| Step | What happens | Live once |
|---|---|---|
| 1 Detect | The vision service (YOLOX + tracker + rules) posts a case with blurred evidence frames | Fine-tuned Indian models; camera feeds via ICCC |
| 2 Check plate | The officer types the plate; it is checked against VAHAN make and colour | VAHAN API access (sample records until then) |
| 3 Officer decides | Approve or reject, by name, after viewing every frame | Now |
| 4 e-Challan | Queued in the outbox for NIC with the evidence hash. **During the warning period a warning is sent instead** | NIC onboarding as an e-Challan source |
| 5 Notice | Hindi + English SMS queued. Indicus may word it, but never sees a name or plate | DLT-registered SMS sender |
| 6 Pay or appeal | `/challan`: number **and** plate open it, blurred evidence, pay link, appeal. An officer who did not approve decides | Now (payment stays on Parivahan) |

Nothing is ever sent until its connection is switched to live in Administration → Government connections. Until then the message waits in the outbox; none are dropped.

## Accounts and permissions (the Indicus pattern)

- One installation per state, with **no workspaces**. Areas (state → district → zone) do the isolation: every query is limited to the officer's area, and anything outside it returns "not found".
- Roles: viewer, reviewer, supervisor, administrator, state administrator, auditor. Pages and endpoints check permissions, never role names.
- Nobody can give a role above their own, work outside their area, or edit their own account. Administrators do not decide cases (separation of duties).
- Temporary passwords are shown once, and the officer must choose their own at first sign-in. A reset, role change or deactivation ends every open session.
- Secrets for connections are encrypted and never returned.

## Measuring results

Administrators mark areas as pilot or control, with a start date, and load monthly IRAD crash counts (CSV). Results shows how deaths changed in pilot areas against control areas, and how many challans were cancelled on appeal.

## Random patrol and buses

The patrol plan is a daily random draw of sites, weighted by deaths (Queensland Random Road Watch). It cannot be predicted from earlier days. Bus-mounted cameras (Hayden AI) use the same ingest path. Each bus is a "camera" whose area is the depot's district. This is planned and not yet built.

## Rollout order and the AI second look (decided 22 Dec 2026)

- **First: Ranchi city and Jamshedpur** (East Singhbhum: Zone 1 Bistupur–Sakchi, Zone 2 Mango–Jugsalai). **Then Dhanbad.** Until its own rollout, Dhanbad is a fair *control* area for measuring the first two.
- **No training needed to start; no GPUs of our own.** The free detector runs on ordinary computers and only picks *candidates*. For each candidate, one cropped, face-blurred frame goes to Indicus's **Document Extraction Engine**, the same one its invoice bot reads with. It uses a document type called `traffic_frame`, which HarSadak sets up when you press Test. The engine returns riders, helmets, wrong way and plate, each with a confidence. Anything below 0.6 (0.8 for a plate) counts as "could not see".
  - It is advice to the officer. A plate it reads is only a suggestion, checked against VAHAN like any other.
  - It can close a *helmet candidate* it clearly finds fine (`ai_cleared`). Those never reach the queue, and officers can reopen them for spot checks.
  - It never approves, fines or warns.
  - Cost is capped at the camera: `--helmet-candidates N` sends at most N two-wheelers a minute.
- **Training later**, from officers' approve/reject decisions. It takes a few hours on rented cloud GPUs, paid by the hour, and only lowers the per-case model cost.
- **No Indicus change needed.** In the Indicus workspace's document engine settings: choose the model, set a daily limit (the cost cap), and switch **keep files off** so frames are not stored in Indicus. Today the engine sends images only to Claude models; a Sarvam or other OpenAI-style model would need image support added to Indicus's model adapters.

## Forensic check of citizen photos (22 Dec 2026)

Each citizen photo goes to **Indicus Forensic AI** (`/forensics/check`). It runs plain detectors (metadata, AI generator marks, content credentials, re-compression) with no AI model, so it costs no model budget. The officer sees a verdict (clear, low, medium or high) and what was found, as a sign to weigh. There is a closing reason "Photo looks edited or AI-made".

- The check needs the **original** upload, because editing traces are in the metadata that face blurring removes. The original goes to Indicus from memory after the report is saved and is never stored by HarSadak.
- Only the verdict is kept. The file's own metadata (camera, software, GPS, times) is never stored, because it can identify the reporter.
- **In the Indicus workspace:** turn Forensic AI on, and set retention so content is not kept. Otherwise Indicus stores the original, faces and location included.
- Videos are not checked yet.

## Location evidence for court (22 Dec 2026)

Every evidence frame carries its own location, **frozen when it arrives**. Re-surveying a camera later never moves an old case.

| Device | Where the location comes from | Usable when |
|---|---|---|
| Pole camera, city CCTV, toll | The camera's **surveyed position**, taken by an officer standing at it (Administration → Cameras and locations, "Use this phone's GPS"), with the officer's name, the time and the accuracy | Surveyed to 15 m or better |
| Patrol vehicle, bus, body camera, drone | The **device's GPS for that frame**, from the GPS log recorded with the video (`--gps log.csv` or `.gpx` in the camera software) | Within 3 s of the frame and accurate to 30 m |

- **No certain location, no challan.** Such a case shows "Location uncertain" and can only be rejected or sent back for more evidence.
- **The challan states** the coordinates (WGS 84, 6 decimals), the accuracy, how it was located (survey or GPS, with the time), the road, and the camera's facing or the vehicle's speed and heading.
- **The draft Section 63 BSA certificate** states the same location for the records.
- **The map** on the challan and the case page is drawn by our server from the state's own map (Administration → Government connections → Map server: a tile address or an `.mbtiles` file on the server). Google, openstreetmap.org and other public services are refused, so no case location leaves the state. With no map server a plain 100 m grid is drawn, with the accuracy circle, the camera's facing or the vehicle's heading, a scale and north. The challan says the map is for orientation and the coordinates are the record.
- **Still to do:**
  - Get the map: an `.mbtiles` file of Jharkhand made from OpenStreetMap data (credit "© OpenStreetMap contributors"), or tiles from the state's GIS / Bhuvan.
  - Recording how each device keeps its clock right (GPS or NTP time), for the certificate.

## Proving it on real roads (tools ready, 23 Dec 2026)

| Question | Tool | What it needs |
|---|---|---|
| How many real violations does it catch, and how many false alarms? | `vision/pipeline/trial.py`: compares the software's output with a person's `<clip>.truth.csv`; HTML report with catches, misses, false alarms per hour, a confidence cut-off table, and a zoomed, face-blurred picture of every miss and false alarm | Real clips + one person watching each clip first |
| Is it right once live? | Results → "Is the system right?": from officers' decisions, per violation and per camera, plus AI second look against the officer and AI clearings reopened by spot checks | Decided cases |
| Can it judge helmets? | `vision/pipeline/heads.py`: `export` cuts rider heads from video, `label.html` labels them offline (H/B/U), `train` fits a small model on a laptop CPU and picks the cut-off for 95% right "bare head" calls on held-back pictures, then deletes the head pictures | 400+ labelled heads, from cameras where heads are 24 px or bigger |
| Does Indicus answer well? | `backend/scripts/indicus_trial.py`: shows the plan and sends nothing without `--yes`; at most 20 second looks (model calls); compares with officer decisions; Forensic AI on given photos | Indicus connection and your go-ahead |

**Finding from the Cuttack sample:** on a wide, high junction camera the largest rider head is 16 px (median 10). Helmets cannot be judged from such footage by anyone. Helmet enforcement needs cameras framing two lanes within about 25 m; the field guide now says so.

## Running live (built 23 Dec 2026)

Built for the real-road trial: see RUNNING-LIVE.md.
- `vision/pipeline/live.py` runs one camera all day, from a stream (10-minute pieces,
  reconnects) or a folder of files. Each frame's time comes from an NTP-checked clock
  (NIC samay1/2).
- Each case carries its time source. It is shown on the case and printed on the challan
  and the Section 63 certificate. A clock more than 30 s off blocks the challan.
- Patrol-vehicle GPS streams from a phone page (Vehicle GPS) or a tracker. A frame takes
  the nearest reading within 3 s. Raw readings are deleted after 30 days.
- Camera health page, with a red strip on every screen when a camera goes silent, and
  audit entries.
- Two-step sign-in (authenticator app, recovery codes, administrator reset; can be made
  required) and sign-out after 15 minutes without use.

Not done: a GPU, which the speed needs; a camera-side clock check for memory-card
cameras (procedure only); SMS or WhatsApp alerts for silent cameras (screen only for now).

## False triple-riding cases (measured 23 Dec 2026)

Real dense traffic (Hyderabad, 56 s, phone in a car at a signal; truth: no triple riding,
2 pillion riders without helmets) gave 19 false triple-riding cases with the first rule.
- Each person counted on one bike only, crowded frames skipped: 19 to 9.
- Riders counted by their heads, which must sit over the bike and be the same size as
  the other riders (someone smaller is further back): 9 to 0.
- Riders must also keep their place on the bike over time: no further change on this
  clip, kept as a guard for moving traffic.
- Wrong-side cases on the demo clips: unchanged (3 of 3).

Not yet measured: whether real triple riding is still caught. Our clips have none; the
unit test with a clean three-on-a-bike passes. Field footage from Jamshedpur and Ranchi
must include real triple riding and riders without helmets, marked in truth files
(FIELD-CAPTURE-GUIDE), before the rule is trusted. Autorickshaws read as motorcycles are
still possible; teaching the detector Indian vehicles is the root fix.
