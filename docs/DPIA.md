# Data protection impact assessment

**System:** AI-assisted traffic enforcement (cameras, patrol vehicles, citizen reports, e-challans)
**Prepared:** 23 December 2026, from the system as built (repository `main`)
**For:** the state's legal department and its Data Protection Officer, to review, complete and sign
**Status:** DRAFT. Items marked **[State]** are decisions only the state can take. Items marked **[Legal]** need legal confirmation.

Under the DPDP Act 2023, an impact assessment is required only of a *Significant Data Fiduciary* (Section 10). A state department may not be notified as one. This assessment is still done because the system watches public roads at scale, links pictures to people through VAHAN, and leads to fines.

---

## 1. What the system does

Cameras (fixed poles, the control room's CCTV, patrol vehicles, body cameras) and citizens' recordings are analysed for Motor Vehicles Act violations:

- no helmet, triple riding, wrong side;
- red light, stop line, no parking;
- no seatbelt, phone while driving.

Each possible violation becomes a *case*. A police officer looks at every case. For each one, they type or confirm the vehicle number, the registration record is looked up in VAHAN, and the officer decides: challan, warning or reject. Approved challans go to NIC e-Challan, where they are paid. Owners are told by SMS or WhatsApp, and can see the evidence and appeal online. A different officer decides each appeal.

**No decision about a person is automated.** An AI model may give the officer a second opinion on a picture, and may close a *candidate* it clearly finds empty (for example, a two-wheeler where every rider wears a helmet). It never issues, approves or fines.

## 2. Purpose and legal basis

| Purpose | Data | Basis (DPDP Act) |
|---|---|---|
| Detect and prosecute traffic offences | camera pictures, plate, place, time, VAHAN record | Section 7(c), performance of a function under law (MV Act Sections 136A, 167A Rules). Also Section 17(1)(c), prevention, detection and prosecution of offences, which lifts most data-principal rights. **[Legal]** confirm which the state relies on. |
| Act on a citizen's report and tell them the outcome | the recording, its GPS and time, optional mobile | Consent (Section 6), given on the report form, plus the above for the enforcement that follows |
| Send notices and challans | owner's name and mobile | as row 1 |
| Run the system and hold officers to account | officer accounts, every action, crew GPS on duty | employment (Section 7(i)) and the state's duty to supervise **[Legal]** |
| Publish monthly figures | counts only | not personal data |
| Improve number-plate reading | plate crops with the plate an officer typed | as row 1, as part of operating the system. **[Legal]** confirm, or limit training to crops whose vehicles were challaned |

Nothing is used for any other purpose: no profiling beyond the repeat-offender list (section 6), no sale, no advertising.

## 3. Whose data

- **Vehicle owners:** name, address and mobile from VAHAN; vehicle number.
- **Drivers and riders**, including pillion riders who may be children: their picture. Faces are blurred before any person sees it.
- **Bystanders and pedestrians** in frame: faces blurred.
- **Citizen reporters:** recording, GPS, time, optional mobile.
- **Officers and patrol crews:** account, actions, phone number for alerts, the vehicle's position while on duty.

## 4. Data inventory

| Data | Where it comes from | Stored | Who sees it | Kept |
|---|---|---|---|---|
| Camera frame of a violation (faces blurred) | camera software | evidence store, by SHA-256, write-once | officers of that area | rejected 90 days · challan 3 years after appeals close |
| Vehicle number | officer, or camera read once that camera is proven | case record | officers of that area | as above |
| Camera's own plate read and crop | camera software | evidence store | officer, after typing their own | 1 year |
| Owner name, address, mobile | VAHAN | **encrypted** (Fernet), decrypted only to print the challan and to send the message | nobody on screen; printed on the challan PDF | with the case |
| Challan PDF (owner name and address) | generated | evidence store | officers of that area; the owner, with challan number **and** vehicle number | 3 years |
| Citizen recording | reporter's phone, sealed by the app | evidence store | officers of that area | 90 days unless it becomes a challan |
| Reporter's mobile | reporter (optional) | **encrypted**; also a keyed hash, so the helpline can find the reporter's own reports by phone, and to cap rewards per phone | nobody | 30 days after the decision, or until an earned reward is paid, lapses or is void |
| Reporter's UPI ID | reporter, only to claim an earned reward (if the state runs rewards) | **encrypted** | the state administrator who makes the payment list; the paying office | deleted when the reward is marked paid |
| GPS of patrol vehicles | crew phone | database | supervisors of that area | 30 days |
| Officer actions | system | hash-chained audit log | auditors and administrators of that area | not deleted |
| Monthly counts | derived | public page | anyone | not personal |

What is removed under retention: the pictures, plate crops, challan PDF, VAHAN lookup and plate. A stub stays with the offence, district, dates, outcome and every file's SHA-256, so the audit log stays true. Undecided work is never removed. Backups age out after 14 days.

## 5. Who it goes to

| Recipient | What | Why | Where |
|---|---|---|---|
| NIC e-Challan / Parivahan | challan, vehicle number, offence, evidence frames, no owner data | payment and enforcement | Government of India |
| VAHAN | vehicle number | owner lookup | Government of India |
| Indicus (messaging) | mobile number and message text | SMS/WhatsApp; the state's own WhatsApp number and DLT templates | **[State]** confirm Indicus is hosted in India for this deployment |
| Indicus (AI second look) | cropped, face-blurred picture and case number; no name, address or mobile | second opinion, clearing candidates | **[State]** see risk R6: the model behind it may be outside India |
| WhatsApp (Meta) / SMS operator | as messaging | delivery | Meta's servers may be outside India |
| Courts | the challan file and the Section 63 certificate | contested challans | |
| The state's paying office (treasury or bank) | for each earned reward: report reference, UPI ID, amount | paying citizen rewards, if the state runs them | the state's own |
| The state's map tile server | location of a case | map on the challan | the state's own server |

No other outside service is called. The system is installed on the state's own server.

## 6. Risks and what is done about them

Scored before / after the controls: likelihood × impact, each Low, Medium or High.

| # | Risk | Controls in the system | Left over |
|---|---|---|---|
| R1 | **Wrong person fined:** wrong plate read, look-alike vehicle, cloned plate | Officer confirms every plate and that the VAHAN vehicle matches the picture. Camera plate reads stay hidden and scored until that camera is proven (95% over 200 checked reads). A different officer decides appeals. Cancelled-on-appeal is shown per officer. | Medium → Low |
| R2 | **Wrong violation:** AI false positive | Seen over several frames; officer decides every case; approval rate and rejection reasons on the Results screen; the AI only clears, never confirms | Medium → Low |
| R3 | **Mass surveillance / tracking people** | Only violations are kept: footage is processed into cases and the rest discarded. No plate is searchable except by an officer deciding a case. Repeat-offender list is in the officer's area only, on request, and audited. | High → Medium. **[State]** decide whether the control room keeps raw video, and for how long |
| R4 | **Officer misuse:** curiosity lookups, leaking owner details | Owner details never on screen; area scoping on every query; opening a case or a citizen report, reading an owner's appeal, every view of an evidence picture and of the repeat list are audited in a hash chain with the officer's name and badge (one entry per officer per record each 30 minutes); case lists are not recorded; separation of duties (account admins cannot decide cases) | Medium → Low |
| R5 | **Breach of the server** | Owner and reporter details encrypted at rest; evidence write-once with hashes; backups encrypted (AES-256) with the key kept apart; nginx/HTTPS; health alerts | Medium → Medium. **[State]** CERT-In empanelled security audit before launch |
| R6 | **Pictures leave India** through the AI second look | Only a cropped, face-blurred picture with a case number, never a name or mobile; it can be switched off (officers then look at every candidate) | **[State]** choose a model hosted in India, or keep it off for seatbelt/phone candidates (windscreen pictures show the driver) |
| R7 | **Children and bystanders identified** | Faces blurred before any person sees a frame, including in citizen recordings | Low |
| R8 | **Citizen reports used to harass** someone | Officer decides every report; a challan from a report only if the state notifies it, only from in-app recordings with checked clock and GPS, decided by a second officer; reporter never named to the owner; limits per network address (today) **[State]** decide whether to add a limit per phone | Medium → Low |
| R9 | **Reporter identified** by the owner | Reporter's mobile encrypted, never shown, deleted after 30 days; the challan says only "a member of the public" | Low |
| R10 | **Crew location tracked beyond duty** | GPS only during a shift the crew starts; 30 days | Low |
| R11 | **Data kept too long** | Retention runs daily; the periods are on the public privacy notice; floors so evidence for appeals and courts is not lost | Low |
| R12 | **Evidence challenged in court** | SHA-256 of every file; clock checks; surveyed camera positions; Section 63 BSA certificate drafted | **[Legal]** review the certificate |
| R14 | **Rewards drive false or staged reports** | Off by default; earned only by a challan that stood the appeal time (or was paid), made from an in-app recording and decided by a second officer; a monthly cap per mobile; void if the challan is cancelled; UPI asked only after a reward is earned; the payment list is audited with who made it | Medium → Low. **[State]** decide the amount, the cap, and whether staff of the police and transport departments may claim |
| R13 | **Function creep:** other departments ask for the data | No interface for it; the purposes above are fixed in code | **[State]** written policy: requests only by court order or under a named law, each recorded |

## 7. People's rights

- **Notice:** public at `/privacy`. It shows the retention periods actually in force, read from the system. It is linked from the report form, the challan page and the public figures.
- **Consent:** citizen reports only, on the form.
- **Access and correction:** an owner sees their challan's evidence online (challan number and vehicle number both needed) and can appeal.
- **Grievance:** the notice names the grievance officer, set at install time. **[State]** name one.
- **Erasure on request:** for cases under enforcement, Section 17(1)(c) may apply **[Legal]**. Retention removes the data on schedule in any case.

## 8. What the state must decide or do before going live

1. **[State]** Name the Data Fiduciary and the grievance officer. Put them in `/etc/traffic/api.env` (the `PRIVACY_*` lines).
2. **[Legal]** Confirm the legal basis (section 2) and whether Section 17(1)(c) is relied on.
3. **[State]** Decide on the AI second look (risk R6): a model hosted in India, or off.
4. **[State]** Confirm Indicus is hosted in India for this deployment, and sign a data processing agreement with it.
5. **[Legal]** Confirm the retention periods (section 4) against the limitation periods for appeals and court.
6. **[State]** Turn on two-step sign-in for all officers (Administration → Rules). It is a switch, and is off until a state administrator turns it on.
7. **[State]** Commission the CERT-In empanelled security audit.
8. **[State]** Write the policy on requests from other departments (R13).
9. **[State]** Decide whether control-room raw video is kept and for how long (R3).
10. **[State]** If rewards are to run: issue the order with the amount, the cap and who may claim (R14), and name the paying office.
11. Review this assessment after the pilot's first three months, and whenever a camera type, offence or recipient is added.

## 9. Sign-off

| Role | Name | Date | Signature |
|---|---|---|---|
| Data Protection Officer | | | |
| Legal department | | | |
| Head of department (Data Fiduciary) | | | |
