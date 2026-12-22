"""Cases, as officers see them. Every query is limited to the officer's area
(core/scope.py), and owner details never appear in a response."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentOfficer, DbSession
from app.core import scope
from app.core.offences import OFFENCES
from app.models import AuditEntry, Case
from app.services import cases

router = APIRouter(prefix="/cases", tags=["cases"])

# Audit fields an officer may see in a case's history. Anything else in an entry's
# detail stays out of the response.
HISTORY_FIELDS = ("case", "violation", "confidence", "plate", "found", "reason", "challan", "officer", "badge")


def summary(c: Case) -> dict[str, Any]:
    return {"id": str(c.id), "number": c.number, "violation": c.violation, "camera_id": c.camera_id,
            "place": c.camera.place, "jurisdiction_path": c.jurisdiction_path,
            "observed_at": c.observed_at.isoformat(), "status": c.status, "confidence": round(c.confidence, 3),
            "confidence_band": c.confidence_band, "plate": c.plate, "detections": len(c.detections)}


async def case_or_404(db: DbSession, officer: CurrentOfficer, case_id: uuid.UUID) -> Case:
    c = await cases.get_case_for(db, officer, case_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found.")
    return c


@router.get("")
async def list_cases(db: DbSession, officer: CurrentOfficer, status_: str | None = Query(None, alias="status"),
                     area: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    q = (select(Case).where(scope.visible(Case.jurisdiction_path, officer.jurisdiction_path, area))
         .order_by(Case.observed_at.desc()).limit(max(1, min(limit, 500))))
    if status_:
        q = q.where(Case.status.in_(status_.split(",")))
    return [summary(c) for c in (await db.execute(q)).scalars()]


@router.get("/{case_id}")
async def case_detail(case_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await case_or_404(db, officer, case_id)
    lk = c.lookups[-1] if c.lookups else None
    history = (await db.execute(
        select(AuditEntry).where(AuditEntry.record_type == "case", AuditEntry.record_id == str(c.id))
        .order_by(AuditEntry.seq))).scalars()
    o = OFFENCES[c.violation]
    return {
        **summary(c),
        "camera": {"id": c.camera.id, "name": c.camera.name, "place": c.camera.place, "kind": c.camera.kind,
                   "device_approval_ref": c.camera.device_approval_ref},
        "offence": {"label": o.label, "label_hi": o.label_hi, "section": o.section, "fine_inr": o.fine_inr},
        "evidence_hashes": cases.evidence_hashes(c),
        "detections": [
            {"id": str(d.id), "observed_at": d.observed_at.isoformat(), "confidence": round(d.confidence, 3),
             "track_id": d.track_id, "boxes": d.boxes, "model_versions": d.model_versions,
             "frame": {"id": str(d.frame.id), "sha256": d.frame.sha256}, "frame_index": d.frame_index,
             "extra": d.extra}
            for d in c.detections
        ],
        # The vehicle only. Owner name, address and phone are never sent to the browser.
        "lookup": None if lk is None else {"plate": lk.plate, "found": lk.found, "vehicle": lk.vehicle,
                                           "source": lk.source, "looked_up_at": lk.looked_up_at.isoformat()},
        "decisions": [
            {"decision": d.decision, "reason_code": d.reason_code, "reason_text": d.reason_text,
             "officer": d.officer.full_name, "badge_no": d.officer.badge_no, "decided_at": d.decided_at.isoformat()}
            for d in c.decisions
        ],
        "challan": None if c.challan is None else {
            "id": str(c.challan.id), "number": c.challan.number, "demo": c.challan.demo,
            "pdf_sha256": c.challan.pdf.sha256, "issued_at": c.challan.issued_at.isoformat()},
        "history": [{"seq": e.seq, "at": e.at.isoformat(), "action": e.action, "actor_type": e.actor_type,
                     "detail": {k: e.detail[k] for k in HISTORY_FIELDS if k in e.detail}} for e in history],
    }


class PlateIn(BaseModel):
    plate: str


@router.post("/{case_id}/plate")
async def set_plate(case_id: uuid.UUID, body: PlateIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await case_or_404(db, officer, case_id)
    lk = await cases.set_plate(db, c, body.plate, officer)
    return {"plate": lk.plate, "found": lk.found, "vehicle": lk.vehicle, "status": c.status}


class DecisionIn(BaseModel):
    decision: str
    reason_code: str | None = None
    reason_text: str | None = None
    vehicle_match_confirmed: bool = False
    evidence_seen: list[str]


@router.post("/{case_id}/decision")
async def decide(case_id: uuid.UUID, body: DecisionIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await case_or_404(db, officer, case_id)
    c = await cases.decide(db, c, officer, **body.model_dump())
    return {"status": c.status,
            "challan": None if c.challan is None else {"id": str(c.challan.id), "number": c.challan.number}}
