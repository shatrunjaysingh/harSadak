"""What the Indicus Chat & Messaging bot may look up, for owners and citizens who write in.

Indicus applies its "Traffic department" template with this address
(…/api/v1/helpline) and the key made under Settings → Connections → Helpline bot.
It calls these with the X-Api-Key header:

    GET /helpline/notices?phone=          warnings and challans of vehicles registered to
                                          this mobile (Indicus has verified the mobile with
                                          a WhatsApp code; we decide whose they are)
    GET /helpline/notices/{number}?vehicle=   one notice: both numbers must match
    GET /helpline/reports?phone=          reports sent from this mobile
    GET /helpline/reports/{reference}?key=    one report, as on "Check a report"

Nothing personal goes back: no owner's name, address or mobile, no reporter's
details, no officer's name. A lookup is written to the audit log without the mobile.
"""

from __future__ import annotations

import hmac
import secrets
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import DbSession
from app.config import settings
from app.core import audit, crypto
from app.core.offences import OFFENCES
from app.models import Appeal, Case, Challan, CitizenReport, VehicleLookup, Warning
from app.services import integrations, reports, vehicle_registry

IST = ZoneInfo("Asia/Kolkata")

REPORT_STATUS = {
    "submitted": "Received; an officer will check it.",
    "warning_prepared": "Checked: a warning is being sent to the vehicle owner.",
    "not_actionable": "Checked: it could not be acted on.",
}
APPEAL = {"open": "Being decided by another officer", "upheld": "Decided: the challan stands",
          "cancelled": "Decided: the challan was cancelled"}


async def _key_ok(db: DbSession, x_api_key: str = Header(default="", alias="X-Api-Key")) -> None:
    row = await integrations.get(db, "helpline")
    if row.mode != "live" or not row.secret_encrypted:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The helpline is switched off.")
    if not x_api_key or not hmac.compare_digest(x_api_key, integrations.secret(row)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong helpline key.")


router = APIRouter(prefix="/helpline", tags=["helpline"], dependencies=[Depends(_key_ok)])


def new_key() -> str:
    return "hl_" + secrets.token_urlsafe(32)


def _when(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%d %b %Y, %H:%M")


def _owner_link() -> str:
    return f"{settings.public_web_url.rstrip('/')}/challan"


async def _challan_row(db: DbSession, ch: Challan, case: Case) -> dict[str, Any]:
    appeal = (await db.execute(select(Appeal).where(Appeal.challan_id == ch.id))).scalar_one_or_none()
    if ch.demo:
        state = "Demonstration only: not a real challan, nothing to pay"
    elif ch.status == "cancelled":
        state = "Cancelled"
    else:
        state = "Issued: fine to be paid"
    return {"number": ch.number, "kind": "Challan", "vehicle": case.plate or "", "offence": ch.offence,
            "place": case.camera.place, "seen_at": _when(case.observed_at), "status": state,
            "fine_inr": ch.fine_inr, "appeal": APPEAL.get(appeal.status, "") if appeal else "None",
            "link": _owner_link()}


def _warning_row(w: Warning, plate: str, offence: str, place: str, observed_at: datetime) -> dict[str, Any]:
    sent = {"not_sent": "Prepared", "sent": "Sent", "delivered": "Delivered", "read": "Read"}.get(w.delivery, "Prepared")
    return {"number": w.number, "kind": "Warning (no fine)", "vehicle": plate, "offence": offence, "place": place,
            "seen_at": _when(observed_at), "status": f"{sent}. A warning only: nothing to pay.", "fine_inr": 0,
            "appeal": "Not needed", "link": ""}


async def _warning(db: DbSession, w: Warning) -> dict[str, Any] | None:
    if w.case_id:
        case = await db.get(Case, w.case_id)
        if case is None:
            return None
        return _warning_row(w, case.plate or "", OFFENCES[case.violation].label, case.camera.place, case.observed_at)
    rep = await db.get(CitizenReport, w.report_id)
    if rep is None:
        return None
    return _warning_row(w, rep.plate or "", OFFENCES[rep.violation].label, rep.place, rep.observed_at)


async def _note(db: DbSession, what: str, found: int) -> None:
    await audit.record(db, actor_type="service", actor_id="indicus-helpline", action="helpline.lookup",
                       record_type="helpline", record_id=what, detail={"what": what, "found": found})
    await db.commit()


@router.get("/notices")
async def notices_for_mobile(db: DbSession, phone: str = Query(min_length=10, max_length=20)) -> dict[str, Any]:
    h = crypto.phone_hash(phone)
    out: list[dict[str, Any]] = []
    if h:
        case_ids = {r for (r,) in (await db.execute(select(VehicleLookup.case_id)
                                                    .where(VehicleLookup.owner_phone_hash == h))).all()}
        for case_id in case_ids:
            case = await db.get(Case, case_id)
            # Only if the latest lookup for the case is still this mobile's vehicle.
            latest = (await db.execute(select(VehicleLookup).where(VehicleLookup.case_id == case_id)
                                       .order_by(VehicleLookup.looked_up_at.desc()).limit(1))).scalar_one()
            if case is None or latest.owner_phone_hash != h:
                continue
            ch = (await db.execute(select(Challan).where(Challan.case_id == case_id))).scalar_one_or_none()
            if ch is not None:
                out.append((case.observed_at, await _challan_row(db, ch, case)))
            w = (await db.execute(select(Warning).where(Warning.case_id == case_id))).scalar_one_or_none()
            if w is not None:
                out.append((case.observed_at, await _warning(db, w)))
        for rep in (await db.execute(select(CitizenReport).where(CitizenReport.owner_phone_hash == h))).scalars():
            w = (await db.execute(select(Warning).where(Warning.report_id == rep.id))).scalar_one_or_none()
            if w is not None:
                out.append((rep.observed_at, await _warning(db, w)))
    rows = [r for _, r in sorted([x for x in out if x[1]], key=lambda x: x[0], reverse=True)][:20]
    await _note(db, "notices_for_mobile", len(rows))
    return {"notices": rows}


@router.get("/notices/{number}")
async def one_notice(number: str, db: DbSession, vehicle: str = Query(min_length=4, max_length=16)) -> dict[str, Any]:
    number, plate = number.strip().upper(), vehicle_registry.normalise(vehicle)
    row = None
    ch = (await db.execute(select(Challan).where(Challan.number == number))).scalar_one_or_none()
    if ch is not None:
        case = await db.get(Case, ch.case_id)
        if case is not None and case.plate == plate:
            row = await _challan_row(db, ch, case)
    else:
        w = (await db.execute(select(Warning).where(Warning.number == number))).scalar_one_or_none()
        if w is not None:
            got = await _warning(db, w)
            if got and got["vehicle"] == plate:
                row = got
    await _note(db, "one_notice", 1 if row else 0)
    if row is None:
        # The same answer whether the number does not exist or the vehicle is wrong.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No warning or challan matches that number and vehicle number.")
    return row


def _report_row(rep: CitizenReport) -> dict[str, Any]:
    return {"reference": rep.reference, "violation": OFFENCES[rep.violation].label, "sent_at": _when(rep.created_at),
            "status": REPORT_STATUS.get(rep.status, rep.status)}


@router.get("/reports")
async def reports_for_mobile(db: DbSession, phone: str = Query(min_length=10, max_length=20)) -> dict[str, Any]:
    h = crypto.phone_hash(phone)
    rows = [] if not h else [_report_row(r) for r in (await db.execute(
        select(CitizenReport).where(CitizenReport.reporter_phone_hash == h)
        .order_by(CitizenReport.created_at.desc()).limit(10))).scalars()]
    await _note(db, "reports_for_mobile", len(rows))
    return {"reports": rows}


@router.get("/reports/{reference}")
async def one_report(reference: str, db: DbSession, key: str = Query(min_length=6, max_length=64)) -> dict[str, Any]:
    found = await reports.status_for_reporter(db, reference, key)
    await _note(db, "one_report", 1 if found else 0)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No report with that reference and key.")
    rep = (await db.execute(select(CitizenReport).where(CitizenReport.reference == reference.strip().upper()))).scalar_one()
    return _report_row(rep)
