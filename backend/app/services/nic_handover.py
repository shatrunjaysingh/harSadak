"""Hands approved challans to NIC e-Challan as a file, the way NIC takes data today.

NIC's own eDetection note lists API data sharing as planned, and toll operators already
upload files. So, until NIC gives the state its API specification ("live" mode):

  1. `make_batch`: every challan waiting goes into one zip: manifest.csv (one row per
     challan or withdrawal, the state's NIC offence codes), the face-blurred evidence
     frames, SHA256SUMS and a README. No owner details: NIC takes them from VAHAN by the
     vehicle number. Demonstration challans never go.
  2. An officer downloads it and uploads it to the NIC portal (`mark_uploaded`).
  3. NIC's challan numbers are recorded against ours from NIC's export (`record_numbers`).

Every step is in the audit log, including each download.
"""

from __future__ import annotations

import csv
import hashlib
import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.offences import OFFENCES
from app.models import Case, Challan, NicBatch, Officer, OfficerDecision, OutboxMessage
from app.services import evidence_store, integrations, location

IST = timezone(timedelta(hours=5, minutes=30))
_LOCK = 7400451
COLUMNS = ["action", "our_challan_no", "case_no", "vehicle_no", "nic_offence_code", "offence", "mv_act_section",
           "fine_inr", "offence_at_ist", "latitude", "longitude", "location_accuracy_m", "place", "device_id",
           "device_kind", "device_approval", "approved_by_badge", "approved_by_name", "approved_at_ist",
           "evidence_files", "evidence_sha256"]
README = """Hand-over file for NIC e-Challan, made by {product} on {made} IST.

manifest.csv  one row per challan to issue (action "issue") or withdraw after an
              appeal (action "withdraw"). Offence codes are the state's NIC codes.
<challan>/    the evidence frames for that challan, faces blurred.
SHA256SUMS    the fingerprint of every file here: check it before and after upload.

There are no owner details in this file: NIC takes them from VAHAN by vehicle number.
Upload manifest.csv and the frames on the NIC e-Challan portal, then record the upload
in {product} (Administration -> Outbox), and later NIC's challan numbers.
"""


class HandoverError(ValueError):
    pass


def _ist(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S")


async def waiting(db: AsyncSession) -> list[OutboxMessage]:
    return list((await db.execute(select(OutboxMessage).where(
        OutboxMessage.kind == "echallan", OutboxMessage.status.in_(("queued", "held")),
        OutboxMessage.nic_batch_id.is_(None)).order_by(OutboxMessage.created_at).limit(2000))).scalars())


async def make_batch(db: AsyncSession, officer: Officer) -> NicBatch:
    from app.config import settings

    conn = await integrations.get(db, "echallan")
    if conn.mode != "file":
        raise HandoverError("Set the e-Challan (NIC) connection to File first.")
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
    msgs = await waiting(db)
    rows: list[dict[str, Any]] = []
    files: dict[str, bytes] = {}
    used: list[OutboxMessage] = []
    missing_codes: set[str] = set()
    for m in msgs:
        ch = await db.get(Challan, uuid.UUID(m.target_id))
        if ch is None:
            continue
        if ch.demo:
            m.status, m.status_note = "failed", "A demonstration challan: never sent to NIC."
            continue
        case = await db.get(Case, ch.case_id)
        code = conn.config.get(f"code_{case.violation}", "").strip()
        if not code:
            missing_codes.add(OFFENCES[case.violation].label)
            continue
        handed_before = (await db.execute(select(OutboxMessage.id).where(
            OutboxMessage.kind == "echallan", OutboxMessage.target_id == m.target_id,
            OutboxMessage.nic_batch_id.is_not(None)).limit(1))).first() is not None
        withdraw = ch.status == "cancelled" and handed_before
        if ch.status == "cancelled" and not withdraw:
            # Cancelled before it ever reached NIC: nothing to withdraw, nothing to send.
            m.status, m.status_note = "sent", "Cancelled before it was handed to NIC: not sent."
            continue
        dec = (await db.execute(select(OfficerDecision).where(OfficerDecision.case_id == case.id,
                                                              OfficerDecision.decision == "approve")
                                .order_by(OfficerDecision.decided_at.desc()))).scalars().first()
        approver = await db.get(Officer, dec.officer_id) if dec else None
        names, hashes = [], []
        if not withdraw:
            for i, d in enumerate(sorted(case.detections, key=lambda x: x.observed_at), 1):
                name = f"{ch.number}/frame-{i}.jpg"
                files[name] = evidence_store.read(d.frame)
                names.append(name)
                hashes.append(d.frame.sha256)
        where = location.of_case(case)
        cam = case.camera
        rows.append({
            "action": "withdraw" if withdraw else "issue", "our_challan_no": ch.number, "case_no": case.number,
            "vehicle_no": case.plate, "nic_offence_code": code, "offence": ch.offence,
            "mv_act_section": ch.mv_act_section, "fine_inr": ch.fine_inr, "offence_at_ist": _ist(case.observed_at),
            "latitude": where.get("lat", ""), "longitude": where.get("lon", ""),
            "location_accuracy_m": where.get("accuracy_m", ""), "place": cam.place, "device_id": cam.id,
            "device_kind": cam.kind, "device_approval": cam.device_approval_ref or "",
            "approved_by_badge": approver.badge_no if approver else "",
            "approved_by_name": approver.full_name if approver else "",
            "approved_at_ist": _ist(dec.decided_at) if dec else "",
            "evidence_files": ";".join(names), "evidence_sha256": ";".join(hashes)})
        used.append(m)
    if missing_codes:
        raise HandoverError("Add the state's NIC offence code for: " + ", ".join(sorted(missing_codes))
                            + " (e-Challan connection).")
    if not rows:
        await db.commit()
        raise HandoverError("Nothing is waiting to go to NIC.")

    n = (await db.execute(select(func.count()).select_from(NicBatch))).scalar_one() + 1
    now = datetime.now(UTC)
    number = f"NIC-{now.astimezone(IST):%Y%m%d}-{n:04d}"
    manifest = io.StringIO()
    w = csv.DictWriter(manifest, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    files = {"manifest.csv": manifest.getvalue().encode(),
             "README.txt": README.format(product=settings.product_name, made=_ist(now)).encode(), **files}
    sums = "".join(f"{hashlib.sha256(b).hexdigest()}  {name}\n" for name, b in sorted(files.items()))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, b in sorted(files.items()):
            z.writestr(f"{number}/{name}", b)
        z.writestr(f"{number}/SHA256SUMS", sums)
    ev = await evidence_store.store(db, buf.getvalue(), kind="nic_batch", mime="application/zip")
    batch = NicBatch(number=number, rows=len(rows), sha256=ev.sha256, file_evidence_id=ev.id, made_by_id=officer.id)
    db.add(batch)
    await db.flush()
    for m in used:
        m.nic_batch_id, m.status = batch.id, "in_file"
        m.status_note = f"In hand-over file {number}: upload it to the NIC e-Challan portal."
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="nic.batch_made",
                       record_type="nic_batch", record_id=str(batch.id),
                       detail={"batch": number, "rows": len(rows), "sha256": ev.sha256, "officer": officer.full_name})
    await db.commit()
    return batch


async def downloaded(db: AsyncSession, batch: NicBatch, officer: Officer) -> bytes:
    from app.models import EvidenceFile

    data = evidence_store.read(await db.get(EvidenceFile, batch.file_evidence_id))
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="nic.batch_downloaded",
                       record_type="nic_batch", record_id=str(batch.id),
                       detail={"batch": batch.number, "officer": officer.full_name, "badge": officer.badge_no})
    await db.commit()
    return data


async def mark_uploaded(db: AsyncSession, batch: NicBatch, officer: Officer) -> NicBatch:
    if batch.status != "ready":
        raise HandoverError("This file is already recorded as uploaded.")
    batch.status, batch.uploaded_by_id, batch.uploaded_at = "uploaded", officer.id, datetime.now(UTC)
    for m in (await db.execute(select(OutboxMessage).where(OutboxMessage.nic_batch_id == batch.id))).scalars():
        m.status, m.status_note = "sent", f"Uploaded to NIC in {batch.number} by {officer.full_name}."
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="nic.batch_uploaded",
                       record_type="nic_batch", record_id=str(batch.id),
                       detail={"batch": batch.number, "officer": officer.full_name, "badge": officer.badge_no})
    await db.commit()
    return batch


async def record_numbers(db: AsyncSession, batch: NicBatch, officer: Officer, data: str) -> dict[str, Any]:
    """NIC's export: a CSV with our challan number and NIC's, in any two columns named
    like our_challan_no / nic_challan_no (or the first two columns)."""
    if batch.status == "ready":
        raise HandoverError("Record the upload first.")
    ids = [uuid.UUID(t) for t in (await db.execute(
        select(OutboxMessage.target_id).where(OutboxMessage.nic_batch_id == batch.id))).scalars()]
    ours = {ch.number: ch for ch in (await db.execute(select(Challan).where(Challan.id.in_(ids)))).scalars()}
    reader = csv.reader(io.StringIO(data.strip()))
    lines = [r for r in reader if r and any(c.strip() for c in r)]
    if not lines:
        raise HandoverError("The file is empty.")
    head = [c.strip().lower() for c in lines[0]]
    a = next((i for i, c in enumerate(head) if "our" in c or c in ("challan_no", "reference")), None)
    b = next((i for i, c in enumerate(head) if "nic" in c), None)
    body = lines[1:] if a is not None and b is not None else lines
    a, b = (a, b) if a is not None and b is not None else (0, 1)
    done, unknown = 0, []
    for r in body:
        if len(r) <= max(a, b):
            continue
        mine, theirs = r[a].strip().upper(), r[b].strip()
        ch = ours.get(mine)
        if ch is None or not theirs:
            unknown.append(mine)
            continue
        ch.nic_number = theirs[:40]
        done += 1
    batch.numbered = sum(1 for ch in ours.values() if ch.nic_number)
    if batch.numbered and batch.numbered >= sum(1 for ch in ours.values() if ch.status != "cancelled"):
        batch.status = "numbered"
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="nic.numbers_recorded",
                       record_type="nic_batch", record_id=str(batch.id),
                       detail={"batch": batch.number, "recorded": done, "not_in_file": len(unknown),
                               "officer": officer.full_name})
    await db.commit()
    return {"recorded": done, "not_in_this_file": unknown[:20]}


async def record_payments(db: AsyncSession, officer: Officer, data: str) -> dict[str, Any]:
    """NIC's payment report: a CSV naming each challan (ours or NIC's number), the day it
    was paid and the amount. Collection happens in NIC; we only record what it reports,
    for the public dashboard and the results."""
    from datetime import date

    reader = csv.reader(io.StringIO(data.strip()))
    lines = [r for r in reader if r and any(c.strip() for c in r)]
    if len(lines) < 2:
        raise HandoverError("The file needs a header row and at least one payment.")
    head = [c.strip().lower() for c in lines[0]]

    def col(*names: str) -> int | None:
        return next((i for i, c in enumerate(head) if any(n in c for n in names)), None)

    num, paid, amount = col("challan", "reference", "number"), col("paid_on", "paid on", "date", "paid_at"), col("amount", "paid_inr")
    if num is None or paid is None or amount is None:
        raise HandoverError("The header must name the challan number, the day paid and the amount.")
    recorded, unknown, bad = 0, [], 0
    for r in lines[1:]:
        if len(r) <= max(num, paid, amount):
            bad += 1
            continue
        ref = r[num].strip()
        ch = (await db.execute(select(Challan).where(
            (Challan.number == ref.upper()) | (Challan.nic_number == ref)))).scalars().first()
        if ch is None:
            unknown.append(ref[:40])
            continue
        try:
            day = date.fromisoformat(r[paid].strip()[:10])
            inr = int(float(r[amount].strip().replace(",", "")))
        except ValueError:
            bad += 1
            continue
        if inr <= 0 or inr > 100_000:
            bad += 1
            continue
        ch.paid_at = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
        ch.paid_inr = inr
        recorded += 1
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="nic.payments_recorded",
                       record_type="integration", record_id="echallan",
                       detail={"recorded": recorded, "unknown": len(unknown), "unreadable": bad,
                               "officer": officer.full_name})
    await db.commit()
    return {"recorded": recorded, "not_found": unknown[:20], "unreadable_rows": bad}
