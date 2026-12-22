# HarSadak field capture guide

For the team filming road footage in Ranchi to train HarSadak’s models. Print this and keep it in the car.

**What we need:** clear video of two-wheelers and their riders (helmet or not, how many on the bike), their number plates, and vehicles going the wrong way, at different times of day and from the heights our cameras will use.

**What we never do:** record sound, follow or target anyone, film while driving, or share footage outside the project.

---

## 1. Before you go

- [ ] **Letter** from Ranchi traffic police (no-objection) and a copy of this guide. Without the letter, film only from the car (setup C), not at junctions.
- [ ] Team of **two**: one drives, one runs the cameras. Both carry ID.
- [ ] Today’s locations agreed with the team lead and written on the location sheet (section 7).
- [ ] Cameras charged, memory cards empty, **clock set to IST**, **GPS on**, **sound off**.
- [ ] Weather noted. Rain and dusk footage is valuable: go out in it if it is safe.

## 2. Kit

| Item | Notes |
|---|---|
| 2 action cameras or dashcams | 4K at 30 fps preferred, 1080p at 60 fps minimum |
| High-endurance memory cards, 128 GB | 2 per camera |
| Tripod (to 1.5 m) and a clamp mount | For roadside and footbridge |
| Suction mounts | Front windscreen and rear window |
| Power banks and cables | One per camera |
| Reflective vests | Wear them at the roadside |
| Phone with a GPS logger app | Backup for location and time |
| Encrypted laptop or drive | For copying at the end of the day |

## 3. Camera settings

- **Sound: OFF.** Check it every morning.
- Resolution 4K 30 fps (or 1080p 60 fps). No digital zoom. No filters or “beauty” modes.
- Stabilisation **on** when moving, **off** on a tripod.
- Clips in **10-minute files** (most cameras do this on their own). Don’t keep stopping and starting.
- Date, time and GPS stamp **on**.
- **Size test for helmets.** A rider's head must be at least **24 pixels tall** in the video (a rider about **100 pixels** tall), or nobody, person or software, can tell a helmet from hair. In our test on a wide, high city camera (Cuttack) the biggest head was 16 pixels and most were 10: fine for counting traffic, useless for helmets. So frame **two lanes, not the whole junction**, and keep the camera within about 25 m of where riders pass. Check one clip on a laptop on day one.
- Patrol vehicle and phone setups: turn on a **GPS logger app** that saves a CSV or GPX file, and start it before filming. Without it, footage from moving cameras cannot become a challan.

## 4. The three setups

| Setup | Where | Height | Angle | Gives us |
|---|---|---|---|---|
| **A. High** | Footbridge or building edge, with permission | 5–6 m | Looking down the road, traffic going away and coming towards you | Pole-camera view: helmets from above, plates, wrong-side driving |
| **B. Roadside** | Footpath, behind a barrier, well off the road | About 1.3 m on a tripod | One camera **side-on** (helmets, number of riders), one **from behind** at 30–45° (plates) | Clear helmet and plate crops |
| **C. Moving car** | Front windscreen and rear window | Dashboard height | Straight ahead and straight back | Police-vehicle view on roads with no fixed camera |

In setup C **nobody holds a camera**: both are mounted before you drive off. Drive normally; never follow or chase a vehicle.

## 5. Shot list

Aim to cover every row at least once in the week. **30–45 minutes per setup per time slot** is enough at one place.

| Time slot | A. High | B. Roadside | C. Moving |
|---|---|---|---|
| Morning rush (8–10 am) | ☐ | ☐ | ☐ |
| Midday, bright sun (12–2 pm) | ☐ | ☐ | ☐ |
| Evening rush and dusk (5–7 pm) | ☐ | ☐ | ☐ |
| Night, street lights (7–9 pm) | ☐ | ☐ | ☐ |
| Rain (any time, if safe) | ☐ | ☐ | ☐ |

Places to **scout first** with the team lead (busy two-wheeler traffic, a safe spot to stand): Albert Ekka (Firayalal) Chowk area, Kantatoli Chowk, Ratu Road, Kanke Road, Booty More, the Ring Road. Include at least one place outside the city centre.

Avoid filming near police stations, army or other security sites, protests, religious gatherings, and school or hospital gates.

## 6. At the location

- Wear vests. Stay **off the carriageway**. Never stand where a vehicle could hit you or the tripod.
- Point cameras at the **road**, not at shops, homes or people on the footpath.
- **Never zoom in on a face.** We need the helmet area and the plate, not who the person is.
- Don’t stop, warn or argue with anyone breaking the rules. We only film.
- **If someone asks what you are doing:** be polite, say it is a road-safety study, show the letter. **If they ask not to be filmed:** stop, and delete the clip with them watching if they ask.
- **If police ask you to stop:** stop, show the letter, note the time and the officer’s name, call the team lead.

## 7. Location sheet (one row per setup per session)

| Date | Team | Place (and GPS) | Setup A/B/C | Camera | Start | End | Weather / light | Notes |
|---|---|---|---|---|---|---|---|---|
| | | | | | | | | |

## 8. End of the day

1. Copy every card to the **encrypted** drive. Name files `YYYYMMDD_PLACE_SETUP_CAM_NNN.mp4`, for example `20270108_KANTATOLI_B_CAM2_004.mp4`.
2. Play the start of a few clips from each camera to check they recorded.
3. Make a **second copy** on the team’s secure storage. Only then wipe the cards.
4. Send the location sheet to the team lead.
5. For trial clips: one person watches each clip and writes down every violation they see in `<clip name>.truth.csv` (start, end, violation, note), **before** seeing what the software found. This is how we measure catches and false alarms (see `vision/pipeline/trial.py`).
6. **Never** copy footage to a phone gallery, WhatsApp, Google Drive or any personal account.

## 9. Staged clips with volunteers

Some violations (no helmet, three on a bike, wrong side) are filmed **on purpose** with our own volunteers, so the demo shows no member of the public.

- Every volunteer signs a **consent form** first (what we film, how we use it, how long we keep it).
- Only on **private ground or a stretch closed with permission**, never on an open public road: riding without a helmet or the wrong way is itself an offence.
- Walking pace to low speed only. A spotter at each end. Helmets go back on between takes.
- Same camera setups (A, B, C) as above, so staged and real footage look alike.

## 10. Who to call

| Role | Name | Phone |
|---|---|---|
| Team lead | [name] | [number] |
| Traffic police contact | [name] | [number] |
| Emergency | 112 | 112 |
