# Demo script: one hour, five people

For the first meeting with the Transport Department and traffic police. 35 minutes
shown, 25 for questions and the ask. Everything runs on one laptop; only the sign-in
screens need the local backend and frontend running. No message is sent to anyone
(the live-message moment is left out for now, and every challan is a demonstration).

## Two days before: footage

What to film is in `FIELD-CAPTURE-GUIDE.md`. For the demo:
- **Main clip:** one busy Ranchi junction from height (footbridge or building edge,
  about 5–6 m, with permission), 20–30 minutes of daylight, 1080p 60 fps or better, no
  zoom or filters.
- **Patrol clip:** 10 minutes from a car's dashboard, facing forward.
- A note per clip: place, time, camera height. Public places or with permission only;
  no staged offences on open roads.

## One day before: process the footage

1. Copy the clips to the laptop (never to a shared drive: they show faces and plates).
2. Make a camera file for the junction: copy `vision/cameras/demo-rnc-z1-01.json` and
   redraw the lanes and their directions for this view (the demo file's lanes are only
   halves of the frame).
3. Run it and look at the result:

       cd vision
       uv run python -m pipeline.run <clip>.mp4 --camera cameras/<junction>.json --tiles 640

   This writes `out/<clip>-annotated.mp4` (faces blurred, boxes drawn) and
   `out/<clip>-violations.json`. For a clip from height, `--tiles 640` finds riders
   that are small in the frame.
4. Check a sample by eye: of 30 riders the system found, how many helmet calls were
   right; how many wrong-side calls were real; the share of plates read. Write the
   numbers down. They are the honest figures to quote.
5. Send the good detections to the backend as cases (`--post`, with the backend
   running), so the review screens show their own road. If the clip yields too few, top
   up with `backend/scripts/demo_cases.py` (drawn frames that say so).
6. Cut a 2-minute highlight from the annotated video: the fallback if anything is slow.

## Accounts (you make them; keep passwords off the screen)

- a reviewer in the Ranchi zone (decides cases);
- a field-staff account (On duty only);
- a district administrator (to show that others' districts are invisible);
- sign each in once beforehand, so no forced password change appears in the room.

## Rehearsal checklist (the evening before)

- [ ] Laptop charged, sleep and notifications off, screen mirrored at 1920 x 1080.
- [ ] Backend and frontend start from cold; the sign-in page opens.
- [ ] The annotated clip plays; the highlight clip is on the desktop.
- [ ] At least 6 cases waiting in To review: 3 clear, 1 to reject (a wrong call), 1 with
      an unreadable plate, 1 wrong-side.
- [ ] One citizen report recorded on the phone beforehand, in case the room has no signal.
- [ ] The phone signed in as field staff, On duty open.
- [ ] Server health all green except what you can explain.
- [ ] Language set back to English after trying Hindi.
- [ ] The guides printed: one reviewer guide per person, to leave behind.
- [ ] A 5-minute screen recording of the whole run, in case the laptop fails.
- [ ] MFA on for the Indicus owner account.

## The hour

| Time | What | Show | Say |
|---|---|---|---|
| 0–5 | Introductions, the problem | One slide | People slow down at the camera and speed up after it. Enforcement that moves (patrol vehicles on a random daily plan, citizens' reports) changes behaviour everywhere. |
| 5–10 | **Their own road** | The annotated Ranchi clip | Riders without helmets, triple riding, wrong side; faces blurred before anyone sees a frame. Quote the numbers you checked, misses included. |
| 10–16 | An officer decides | Sign in as the reviewer → Camera cases → To review → a case | Frames, place and time checks, the AI's second look as advice. The officer types the plate without seeing the system's reading, then checks the vehicle record. Approve one; reject the wrong call with a reason. Nothing is issued without an officer. |
| 16–20 | The challan | The approved case's challan PDF | Evidence, the draft BSA Section 63 certificate, and the owner's notice in Hindi and English: what happened, the fine, how to pay, how to see the evidence and appeal. Marked as a demonstration. Santali is ready to add once a Santali speaker has written the text. The reviewer never sees the owner. |
| 20–24 | Citizens | Phone: the report page, then the status page | Record, submit; an officer issues a warning; the status page answers in Hindi. Citizens' reports give warnings, not challans, unless the state decides otherwise. |
| 24–27 | Patrol crew | Phone: On duty | Start a shift, the day's random posting, Mark. Location only during the shift. |
| 27–32 | Control and privacy | Switch to हिन्दी; sign in as the district admin; Administration → audit log; Server health | Each officer sees only their area. Every case opened is recorded, and the record cannot be changed unnoticed. Personal details are encrypted. Backups are tested by a restore every month. |
| 32–35 | Results | Results | Detections, share approved, why rejected; pilot areas against control areas, so the state can show lives saved, not just fines. |
| 35–55 | Questions | | See below. |
| 55–60 | The ask | | A 3-month pilot in 1–2 Ranchi zones; footage from 2–3 existing cameras; one named contact for VAHAN and NIC access and the Rule 167A approval. |

Say about plate reading: it is not yet trained on Jharkhand plates; the officer types
every plate anyway, and the plates officers check in the pilot are what train it.

## Questions to be ready for

- **Is it legal?** Section 136A MV Act and Rule 167A CMVR allow electronic enforcement
  with approved devices; the state's notification and device approval come first.
  Evidence goes with a BSA Section 63 certificate.
- **Where does the data live?** On the state's own server. Personal details are
  encrypted; see `DPIA.md` for the full assessment and what the state must decide.
- **Will it fine the wrong person?** No challan without an officer. The plate is typed
  by the officer and checked against make, model and colour.
- **How many cameras can it handle?** Measured: one ordinary machine stores 17–23
  detections a second, a few hundred cameras at realistic rates (`INSTALL.md`).
- **What does the state need to do?** The decisions listed in `DPIA.md`, a server,
  VAHAN and NIC access, the device approval, and officers for review.
- **Cost:** have your figures ready; they are not in this repository.

## If something fails

- Video will not play → the highlight clip, or the screen recording.
- Backend will not start → the screen recording; offer a second session.
- A detection is wrong in front of them → reject it on screen. That is the point: an
  officer decides.

## After the meeting

- Send the reviewer guide and a one-page summary within a day.
- Delete the footage from the laptop if no pilot follows, or move it to the state's
  server if one does (retention rules then apply).
