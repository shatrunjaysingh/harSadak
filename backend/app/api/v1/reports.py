"""Citizen reports. The public side needs no account and returns almost nothing; the
officer side is limited to the officer's area like everything else."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from datetime import datetime
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app.api.deps import CurrentOfficer, DbSession, require
from app.config import settings
from app.core import scope
from app.core.offences import OFFENCES
from app.core.rbac import Permission
from app.models import Case, CitizenReport, Jurisdiction
from app.services import face_blur, integrations, photo_forensics, reports

public = APIRouter(prefix="/public", tags=["public"])
router = APIRouter(prefix="/reports", tags=["reports"], dependencies=[Depends(require(Permission.REPORT_READ))])

MAX_PHOTO, MAX_VIDEO = 15 * 1024 * 1024, 60 * 1024 * 1024
PHOTO_TYPES = {"image/jpeg", "image/png", "image/heic", "image/webp"}
VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/3gpp", "video/webm"}
_recent: dict[str, deque[float]] = defaultdict(deque)

STATUS_FOR_REPORTER = {
    "submitted": "Received. An officer will look at it.",
    "warning_prepared": "An officer reviewed it and a warning is being sent to the vehicle owner. Thank you.",
    "not_actionable": "An officer reviewed it but could not act on it this time. Thank you for reporting.",
    "sent_for_challan": "An officer reviewed it and sent it to another officer to decide on a challan. Thank you.",
}


def _rate_limit(request: Request) -> None:
    ip = request.client.host if request.client else "?"
    q, now = _recent[ip], time.monotonic()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= settings.report_limit_per_hour:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many reports from here. Try again later.")
    q.append(now)


def reset_for_tests() -> None:
    _recent.clear()


@public.get("/areas")
async def areas(db: DbSession) -> list[dict[str, Any]]:
    """Districts and zones a report can be filed against, with where they are, so the
    phone can pick one from its own location without sending that location here."""
    q = select(Jurisdiction).where(Jurisdiction.level != "state").order_by(Jurisdiction.path)
    return [{"path": j.path, "name": j.name, "level": j.level, "geo": j.geo} for j in (await db.execute(q)).scalars()]


@public.get("/time")
async def server_time() -> dict[str, int]:
    """For the phone's clock check: the app measures its offset against this, allowing
    for the round trip. This server keeps time with the national time servers (NTP)."""
    return {"ms": int(time.time() * 1000)}


@public.get("/violations")
async def violations() -> dict[str, Any]:
    return {k: {"label": o.label, "label_hi": o.label_hi} for k, o in OFFENCES.items()}


class ReportMeta(BaseModel):
    violation: str
    area: str
    observed_at: datetime
    place: str | None = Field(None, max_length=160)
    plate: str | None = Field(None, max_length=16)
    contact: str | None = Field(None, max_length=80)
    #: Only from the in-app recorder: times, clock check, GPS, marks, fingerprint.
    capture: dict[str, Any] | None = None


@public.post("/reports", status_code=201)
async def submit(request: Request, db: DbSession, background: BackgroundTasks, meta: Annotated[str, Form()],
                 files: Annotated[list[UploadFile], File()]) -> dict[str, Any]:
    if not await integrations.feature_on(db, "citizen_reports"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Citizen reports are not open in this state.")
    _rate_limit(request)
    try:
        m = ReportMeta.model_validate_json(meta)
    except ValidationError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, e.errors(include_url=False))
    got: list[tuple[bytes, str]] = []
    for f in files[:4]:
        mime = (f.content_type or "").lower().split(";")[0].strip()
        if mime not in PHOTO_TYPES | VIDEO_TYPES:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Send photos (JPEG/PNG) or a video (MP4).")
        limit = MAX_VIDEO if mime in VIDEO_TYPES else MAX_PHOTO
        data = await f.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "That file is too large.")
        got.append((data, mime))
    try:
        rep, key = await reports.submit(db, reports.ReportIn(
            violation=m.violation, jurisdiction_path=m.area, observed_at=m.observed_at, place=m.place,
            plate=m.plate, contact=m.contact, capture=m.capture), got)
    except face_blur.BlurUnavailable as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
    # The originals go to Forensic AI from memory after this response, and are not kept.
    background.add_task(photo_forensics.check_in_background, rep.id, got)
    return {"reference": rep.reference, "key": key,
            "message": "Thank you. Keep the reference and key to check what happened."}


class StatusIn(BaseModel):
    reference: str = Field(max_length=16)
    key: str = Field(max_length=64)


@public.post("/reports/status")
async def report_status(body: StatusIn, request: Request, db: DbSession) -> dict[str, Any]:
    _rate_limit(request)  # guessing keys costs the same as sending reports
    rep = await reports.report_for_reporter(db, body.reference, body.key)
    if rep is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No report with that reference and key.")
    from app.services import rewards

    return {"status": rep.status, "message": STATUS_FOR_REPORTER.get(rep.status, "An officer is working on it."),
            "reward": await rewards.for_report(db, rep)}


class ClaimIn(StatusIn):
    upi: str = Field(max_length=100)


@public.post("/reports/reward")
async def claim_reward(body: ClaimIn, request: Request, db: DbSession) -> dict[str, Any]:
    """The reporter gives a UPI ID for an earned reward, with the reference and key."""
    _rate_limit(request)
    rep = await reports.report_for_reporter(db, body.reference, body.key)
    if rep is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No report with that reference and key.")
    from app.services import rewards

    try:
        return {"reward": await rewards.claim(db, rep, body.upi)}
    except rewards.RewardError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))


def _summary(r: CitizenReport) -> dict[str, Any]:
    return {"id": str(r.id), "reference": r.reference, "violation": r.violation, "place": r.place,
            "jurisdiction_path": r.jurisdiction_path, "observed_at": r.observed_at.isoformat(),
            "created_at": r.created_at.isoformat(), "status": r.status, "media_kind": r.media_kind,
            "plate": r.plate, "frames": len(r.frames)}


@router.get("")
async def list_reports(db: DbSession, officer: CurrentOfficer, status_: str | None = Query(None, alias="status"),
                       area: str | None = None) -> list[dict[str, Any]]:
    q = (select(CitizenReport).where(scope.visible(CitizenReport.jurisdiction_path, officer.jurisdiction_path, area))
         .order_by(CitizenReport.created_at.desc()).limit(200))
    if status_:
        q = q.where(CitizenReport.status.in_(status_.split(",")))
    return [_summary(r) for r in (await db.execute(q)).scalars()]


async def _report_or_404(db: DbSession, officer: CurrentOfficer, report_id: uuid.UUID) -> CitizenReport:
    r = await reports.get_for(db, officer, report_id)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    return r


@router.get("/{report_id}")
async def report_detail(report_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    r = await _report_or_404(db, officer, report_id)
    from app.core import audit

    if await audit.record_view(db, officer, action="report.opened", record_type="report", record_id=str(r.id),
                               detail={"report": r.reference}):
        await db.commit()
        r = await _report_or_404(db, officer, report_id)
    o = OFFENCES[r.violation]
    from app.services import citizen_challans

    rules = await citizen_challans.rules(db)
    case = (await db.execute(select(Case.id, Case.number).where(Case.report_id == r.id))).first()
    # Never sent: the reporter's contact and the owner's details.
    return {**_summary(r), "offence": {"label": o.label, "label_hi": o.label_hi},
            "frames": [{"id": str(f.evidence.id), "sha256": f.evidence.sha256, "faces_blurred": f.faces_blurred}
                       for f in r.frames],
            "original_sha256": r.original_sha256, "vehicle": r.vehicle, "reason_code": r.reason_code,
            "forensics": r.forensics, "capture": r.capture,
            "decided_by": r.decided_by.full_name if r.decided_by else None,
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            "warning": None if r.warning is None else {"number": r.warning.number, "text": r.warning.text,
                                                       "delivery": r.warning.delivery},
            "reasons": reports.NOT_ACTIONABLE,
            "challan": {"turned_on": rules["on"], "problems": citizen_challans.problems(r, rules) if rules["on"] else [],
                        "case": None if case is None else {"id": str(case.id), "number": case.number}}}


class PlateIn(BaseModel):
    plate: str


@router.post("/{report_id}/plate")
async def report_plate(report_id: uuid.UUID, body: PlateIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    r = await _report_or_404(db, officer, report_id)
    try:
        await reports.set_plate(db, r, body.plate, officer)
    except reports.ReportError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    return {"plate": r.plate, "found": r.vehicle is not None, "vehicle": r.vehicle}


class DecisionIn(BaseModel):
    decision: str
    reason_code: str | None = None


@router.post("/{report_id}/decision")
async def report_decision(report_id: uuid.UUID, body: DecisionIn, db: DbSession,
                          officer: CurrentOfficer) -> dict[str, Any]:
    r = await _report_or_404(db, officer, report_id)
    try:
        r = await reports.decide(db, r, officer, decision=body.decision, reason_code=body.reason_code)
    except reports.ReportError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    return {"status": r.status, "warning": r.warning.number if r.warning else None}


@router.get("/{report_id}/frames/{evidence_id}")
async def report_frame(report_id: uuid.UUID, evidence_id: uuid.UUID, db: DbSession,
                       officer: CurrentOfficer):
    from fastapi import Response

    from app.core import audit
    from app.services import evidence_store

    r = await _report_or_404(db, officer, report_id)
    frame = next((f for f in r.frames if f.evidence.id == evidence_id), None)
    if frame is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Frame not found.")
    try:
        data = evidence_store.read(frame.evidence)
    except evidence_store.EvidenceIntegrityError:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "This file failed its integrity check.")
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="evidence.viewed",
                       record_type="report", record_id=str(r.id),
                       detail={"report": r.reference, "sha256": frame.evidence.sha256, **audit.who(officer)})
    await db.commit()
    return Response(data, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store", "X-Content-SHA256": frame.evidence.sha256})


_dash_hits: dict[str, deque] = defaultdict(deque)


@public.get("/dashboard")
async def dashboard(request: Request, db: DbSession) -> dict[str, Any]:
    """Monthly counts for the public: no login, counts only (see services/public_stats)."""
    from app.services import public_stats

    ip = request.client.host if request.client else "?"
    q, now = _dash_hits[ip], time.monotonic()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= 300:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests from here. Try again later.")
    q.append(now)
    return await public_stats.public(db)


@public.get("/privacy")
async def privacy(db: DbSession) -> dict[str, Any]:
    """What the privacy notice needs that changes per state: who is responsible, who to
    complain to, and the retention periods actually in force."""
    from app.services import integrations, retention, rewards

    rw = await rewards.rules(db)
    return {"rewards": {"on": rw["on"], "amount_inr": rw["amount_inr"]} if rw["on"] else {"on": False},
            "two_step_sign_in": await integrations.feature_on(db, "two_step_sign_in"), "fiduciary": settings.privacy_fiduciary, "grievance": {
                "officer": settings.privacy_grievance_officer, "email": settings.privacy_grievance_email,
                "phone": settings.privacy_grievance_phone},
            "updated": settings.privacy_notice_updated, "retention_days": await retention.rules(db),
            "gps_keep_days": settings.gps_keep_days, "product": settings.product_name}
