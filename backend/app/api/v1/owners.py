"""Step 6 on the slide: the vehicle owner sees the evidence, pays, or appeals. No
account: the challan number and the vehicle number together open it."""

from __future__ import annotations

import base64
import time
import uuid
from collections import defaultdict, deque
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentOfficer, DbSession, require
from app.core import audit, crypto
from app.core.rbac import Permission
from app.models import Appeal, Case
from app.services import evidence_store, workflow

public = APIRouter(prefix="/public/challans", tags=["public"])
router = APIRouter(prefix="/appeals", tags=["appeals"], dependencies=[Depends(require(Permission.CASE_READ))])

_tries: dict[str, deque[float]] = defaultdict(deque)


def _limit(request: Request, per_hour: int = 20) -> None:
    ip = request.client.host if request.client else "?"
    q, now = _tries[ip], time.monotonic()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= per_hour:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many tries. Try again later.")
    q.append(now)


def reset_for_tests() -> None:
    _tries.clear()


class LookupIn(BaseModel):
    number: str = Field(max_length=32)
    plate: str = Field(max_length=16)


@public.post("/lookup")
async def lookup(body: LookupIn, request: Request, db: DbSession) -> dict[str, Any]:
    _limit(request)
    ch = await workflow.find_challan(db, body.number, body.plate)
    if ch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No challan matches that challan number and vehicle number.")
    case = await db.get(Case, ch.case_id)
    best = max(case.detections, key=lambda d: d.confidence)
    frame = base64.b64encode(evidence_store.read(best.frame)).decode()  # faces already blurred
    appeal = (await db.execute(select(Appeal).where(Appeal.challan_id == ch.id))).scalar_one_or_none()
    return {
        "number": ch.number, "status": ch.status, "demo": ch.demo, "offence": ch.offence, "section": ch.mv_act_section,
        "fine_inr": ch.fine_inr, "place": case.camera.place, "observed_at": case.observed_at.isoformat(),
        "issued_at": ch.issued_at.isoformat(), "approved_by": {"designation": ch.officer.designation,
                                                               "badge_no": ch.officer.badge_no},
        "evidence": {"jpeg_base64": frame, "boxes": best.boxes, "sha256": best.frame.sha256},
        "pay_url": workflow.PAY_URL,
        "appeal": None if appeal is None else {"status": appeal.status, "note": appeal.decision_note},
        "appeal_reasons": workflow.APPEAL_REASONS,
    }


class AppealIn(LookupIn):
    reason_code: str
    statement: str = Field("", max_length=2000)


@public.post("/appeal", status_code=201)
async def appeal(body: AppealIn, request: Request, db: DbSession) -> dict[str, str]:
    _limit(request, per_hour=5)
    ch = await workflow.find_challan(db, body.number, body.plate)
    if ch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No challan matches that challan number and vehicle number.")
    try:
        await workflow.submit_appeal(db, ch, body.reason_code, body.statement)
    except workflow.WorkflowError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    return {"status": "open", "message": "Your appeal is with an officer who did not issue the challan."}


@router.get("")
async def list_appeals(db: DbSession, officer: CurrentOfficer, status_: str | None = None) -> list[dict[str, Any]]:
    out = []
    for a, ch, case in await workflow.appeals_for(db, officer, status_):
        out.append({"id": str(a.id), "status": a.status, "reason_code": a.reason_code,
                    "reason": workflow.APPEAL_REASONS.get(a.reason_code, a.reason_code),
                    # The owner's own words: shown to the officer deciding, as they explain the appeal.
                    "statement": crypto.decrypt_json(a.statement_encrypted)["text"] if a.statement_encrypted else "",
                    "created_at": a.created_at.isoformat(), "challan": ch.number, "case_id": str(case.id),
                    "case": case.number, "issued_by_me": ch.issued_by == officer.id,
                    "decided_by": a.decided_by.full_name if a.decided_by else None, "note": a.decision_note})
        if a.statement_encrypted:
            # The owner's statement is personal data: who read it is recorded against the case.
            await audit.record_view(db, officer, action="appeal.statement_read", record_type="case",
                                    record_id=str(case.id), detail={"case": case.number, "challan": ch.number})
    await db.commit()
    return out


class AppealDecisionIn(BaseModel):
    decision: str
    note: str = Field(max_length=300)


@router.post("/{appeal_id}/decision")
async def decide(appeal_id: uuid.UUID, body: AppealDecisionIn, db: DbSession, officer: CurrentOfficer) -> dict[str, str]:
    try:
        a = await workflow.decide_appeal(db, officer, appeal_id, body.decision, body.note)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appeal not found.")
    except workflow.WorkflowError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    return {"status": a.status}
