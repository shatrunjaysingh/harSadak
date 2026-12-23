"""Proving plate reading camera by camera before anyone relies on it.

The plate models are not trained on Indian plates (their published results cover 66
other regions), and a camera's angle, distance and lighting matter as much as the model.
So every camera starts in shadow:

  * shadow: the camera's read is stored but not shown; the officer types the plate
    without seeing it, and the two are compared. Officers' typing is the answer key.
  * trusted: once a camera has at least TRUST_MIN blind checks and at least TRUST_SHARE
    exactly right, its confident reads are filled in and looked up in the registry. A
    random BLIND_SHARE of its cases stay blind, and every filled-in read an officer has
    to correct counts as wrong, so the measure keeps running; if it falls below the
    line, the camera goes back to shadow by itself.

The officer still confirms that the vehicle in the picture matches the registration
record before any approval. Checked plates and their crops also make the training set
for an Indian plate model (`dataset`).
"""

from __future__ import annotations

import csv
import io
import random
import zipfile
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Case, EvidenceFile
from app.services import evidence_store, vehicle_registry

TRUST_MIN = 200
TRUST_SHARE = 0.95
BLIND_SHARE = 0.10
MIN_CONFIDENCE = 0.9
WINDOW = 1000  # the latest blind checks that count


async def camera_score(db: AsyncSession, camera_id: str) -> dict[str, Any]:
    rows = (await db.execute(select(Case.plate_read).where(Case.camera_id == camera_id, Case.plate_read.is_not(None))
                             .order_by(Case.created_at.desc()).limit(WINDOW * 3))).scalars().all()
    # Blind reads count both ways; a filled-in read counts only when the officer had to correct it.
    checked = [r for r in rows if "match" in r][:WINDOW]
    right = sum(1 for r in checked if r["match"])
    share = right / len(checked) if checked else None
    trusted = len(checked) >= TRUST_MIN and share is not None and share >= TRUST_SHARE
    return {"camera_id": camera_id, "reads": len(rows), "checked": len(checked), "right": right,
            "share": round(share, 3) if share is not None else None, "trusted": trusted,
            "needed": max(0, TRUST_MIN - len(checked))}


async def record(db: AsyncSession, case: Case, *, text: str, confidence: float, reads: int, raw: str | None,
                 model: str | None, crop: bytes | None) -> bool:
    """Keeps the camera's read. Returns True if it should be filled in (a trusted camera,
    a confident read, and this case not picked to stay blind)."""
    crop_ev = await evidence_store.store(db, crop, kind="plate_crop", mime="image/jpeg") if crop else None
    plate = vehicle_registry.normalise(text)
    score = await camera_score(db, case.camera_id)
    use = (score["trusted"] and confidence >= MIN_CONFIDENCE and vehicle_registry.looks_valid(plate)
           and random.random() >= BLIND_SHARE)
    case.plate_read = {"text": plate, "confidence": round(confidence, 3), "reads": reads, "raw": raw, "model": model,
                       "crop_evidence_id": str(crop_ev.id) if crop_ev else None, "blind": not use}
    return use


def officer_checked(case: Case, plate: str) -> None:
    """The officer's plate is the answer for a blind read (only the first one counts)."""
    r = case.plate_read
    if not r or "officer" in r:
        return
    p = vehicle_registry.normalise(plate)
    if r.get("blind"):
        case.plate_read = {**r, "officer": p, "match": r["text"] == p}
    elif r["text"] != p:
        case.plate_read = {**r, "officer": p, "match": False}  # the officer had to correct a filled-in read
    else:
        case.plate_read = {**r, "officer": p}  # retyped the same: not an independent check


def shown(case: Case) -> dict[str, Any] | None:
    """What the review screen may show: a blind read only after the officer has typed."""
    r = case.plate_read
    if not r or (r.get("blind") and "officer" not in r):
        return None
    return {k: r.get(k) for k in ("text", "confidence", "crop_evidence_id", "officer", "match", "blind")}


async def dataset(db: AsyncSession, limit: int = 20000) -> tuple[bytes, int]:
    """Plate crops with the plate an officer typed: for training an Indian plate model."""
    rows = (await db.execute(select(Case.plate_read, Case.camera_id).where(Case.plate_read.is_not(None))
                             .order_by(Case.created_at.desc()).limit(limit))).all()
    buf, out = io.BytesIO(), io.StringIO()
    w = csv.writer(out)
    w.writerow(["image_path", "plate_text", "camera_id", "model_read", "match"])
    n = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r, cam in rows:
            if not r.get("officer") or not r.get("crop_evidence_id"):
                continue
            ev = await db.get(EvidenceFile, r["crop_evidence_id"])
            if ev is None or ev.erased_at is not None:  # removed under the retention rules
                continue
            name = f"crops/{ev.sha256[:16]}.jpg"
            z.writestr(name, evidence_store.read(ev))
            w.writerow([name, r["officer"], cam, r.get("text"), r.get("match", "")])
            n += 1
        z.writestr("labels.csv", out.getvalue())
    return buf.getvalue(), n
