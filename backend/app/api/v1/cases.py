"""Cases, as officers see them. Every query is limited to the officer's area
(core/scope.py), and owner details never appear in a response."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import CurrentOfficer, DbSession, require
from app.core import scope
from app.core.offences import OFFENCES
from app.core.rbac import Permission
from app.models import AuditEntry, Case, CitizenReport
from app.services import cases, challan_map, frame_clock, location, plate_reading

router = APIRouter(prefix="/cases", tags=["cases"], dependencies=[Depends(require(Permission.CASE_READ))])

# Audit fields an officer may see in a case's history. Anything else in an entry's
# detail stays out of the response.
HISTORY_FIELDS = ("case", "violation", "confidence", "plate", "found", "reason", "challan", "officer", "badge", "outcome")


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
    from app.core import audit

    if await audit.record_view(db, officer, action="case.opened", record_type="case", record_id=str(c.id),
                               detail={"case": c.number}):
        await db.commit()
        c = await case_or_404(db, officer, case_id)
    lk = c.lookups[-1] if c.lookups else None
    history = (await db.execute(
        select(AuditEntry).where(AuditEntry.record_type == "case", AuditEntry.record_id == str(c.id))
        .order_by(AuditEntry.seq))).scalars()
    o = OFFENCES[c.violation]
    return {
        **summary(c),
        "vehicle_history": await vehicle_history(db, c),
        "flags": document_flags(lk.vehicle if lk and lk.found else None, c.observed_at.date().isoformat()),
        "camera": {"id": c.camera.id, "name": c.camera.name, "place": c.camera.place, "kind": c.camera.kind,
                   "device_approval_ref": c.camera.device_approval_ref},
        "recorded_on_duty": await _on_duty(db, c),
        "offence": {"label": o.label, "label_hi": o.label_hi, "section": o.section, "fine_inr": o.fine_inr},
        "evidence_hashes": cases.evidence_hashes(c),
        "ai_check": c.ai_check,
        "location": location.of_case(c),
        "time_source": frame_clock.of_case(c),
        "detections": [
            {"id": str(d.id), "observed_at": d.observed_at.isoformat(), "confidence": round(d.confidence, 3),
             "track_id": d.track_id, "boxes": d.boxes, "model_versions": d.model_versions,
             "frame": {"id": str(d.frame.id), "sha256": d.frame.sha256}, "frame_index": d.frame_index,
             "extra": d.extra, "location": d.location}
            for d in c.detections
        ],
        # The camera's read: hidden while its camera is still being measured, until the officer has typed.
        "plate_read": plate_reading.shown(c), "plate_source": c.plate_source,
        "purged_at": c.purged_at.isoformat() if c.purged_at else None,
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


async def _on_duty(db: DbSession, c: Case) -> dict[str, Any] | None:
    """Who wore the body camera, or crewed the vehicle, when this was recorded."""
    from app.models import Officer, Shift

    if c.shift_id is None:
        return None
    s = await db.get(Shift, c.shift_id)
    o = await db.get(Officer, s.officer_id) if s else None
    if s is None or o is None:
        return None
    return {"officer": o.full_name, "designation": o.designation, "badge_no": o.badge_no,
            "vehicle_id": s.vehicle_id, "bodycam_id": s.bodycam_id, "started_at": s.started_at.isoformat(),
            "ended_at": s.ended_at.isoformat() if s.ended_at else None}


async def vehicle_history(db: DbSession, c: Case) -> dict[str, int] | None:
    """Counts only, across the whole state: a repeat offender matters wherever the
    earlier cases were, but the details of cases outside the officer's area stay hidden."""
    if not c.plate:
        return None
    rows = (await db.execute(select(Case.status, func.count()).where(Case.plate == c.plate, Case.id != c.id)
                             .group_by(Case.status))).all()
    by = dict(rows)
    warnings = (await db.execute(select(func.count()).select_from(CitizenReport).where(
        CitizenReport.plate == c.plate, CitizenReport.status == "warning_prepared"))).scalar_one()
    return {"earlier_cases": sum(by.values()), "challans": by.get("challan_issued", 0), "warnings": warnings}


def document_flags(vehicle: dict[str, Any] | None, on: str) -> list[str]:
    """Insurance and pollution certificates that had run out on the day. Shown to the
    officer; they are separate offences and are never added to a challan automatically."""
    if not vehicle:
        return []
    out = []
    if vehicle.get("insurance_valid_upto") and vehicle["insurance_valid_upto"] < on:
        out.append("insurance_expired")
    if vehicle.get("puc_valid_upto") and vehicle["puc_valid_upto"] < on:
        out.append("puc_expired")
    return out


class PlateIn(BaseModel):
    plate: str


@router.post("/{case_id}/plate")
async def set_plate(case_id: uuid.UUID, body: PlateIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await case_or_404(db, officer, case_id)
    lk = await cases.set_plate(db, c, body.plate, officer)
    return {"plate": lk.plate, "found": lk.found, "vehicle": lk.vehicle, "status": c.status}


@router.post("/{case_id}/reopen")
async def reopen(case_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await case_or_404(db, officer, case_id)
    try:
        await cases.reopen(db, c, officer)
    except cases.CaseError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    return {"status": c.status}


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


@router.get("/{case_id}/map.png")
async def case_map(case_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> Response:
    """The place on the state's own map, as the challan will show it. Not cached by the browser."""
    c = await case_or_404(db, officer, case_id)
    where = location.of_case(c)
    if where["status"] != "ok":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No certain location for this case.")
    png, note = await challan_map.for_case(db, where)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store", "X-Map-Note": note[:200].encode("ascii", "replace").decode()})


@router.get("/{case_id}/notice")
async def notice(case_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    """The message to the owner for an issued challan, with the name and number left as
    placeholders. Worded by Indicus when connected, otherwise from the template."""
    from datetime import timedelta, timezone

    from app.services import notices

    c = await case_or_404(db, officer, case_id)
    if c.challan is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No challan has been issued for this case.")
    o = OFFENCES[c.violation]
    text, source = await notices.draft(
        db, "challan", number=c.challan.number, offence_hi=o.label_hi, offence_en=o.label.lower(), place=c.camera.place,
        when=c.observed_at.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y %H:%M"),
        fine=f"{o.fine_inr:,}")
    return {"text": text, "source": source, "delivery": "not_sent"}
