"""Challans from citizen reports, where the state allows it (as Delhi's Traffic Prahari
and Pune's PTP app do): off until a state administrator turns it on and records the
state's notification that allows it.

What a report must have before an officer can send it for a challan (`problems`):
  * recorded inside the app, the file unchanged since (fingerprint matches), its phone
    clock checked against the server, a GPS position within 30 m at the marked moment;
    a gallery upload is never enough;
  * no signs of editing or AI generation;
  * recent (the state's limit, 7 days by default), an offence the state allows;
  * the plate found in the vehicle registry.

Then two officers: the one who sends it makes a case from it (`forward`); a different
officer decides that case in the normal review queue, with every check a camera case has
(the vehicle matches the record, time, location). The reporter is never named on the
challan and the owner is never told who reported.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.offences import OFFENCES
from app.models import Camera, Case, CitizenReport, Detection, Officer, VehicleLookup
from app.services import integrations, location

KEY = "citizen_challans"
DEFAULT: dict[str, Any] = {"on": False, "notification_ref": "", "offences": sorted(OFFENCES), "max_age_days": 7}


class CitizenChallanError(ValueError):
    pass


async def rules(db: AsyncSession) -> dict[str, Any]:
    from app.services import workflow

    return {**DEFAULT, **(await workflow.policy(db, KEY, {}) or {})}


async def set_rules(db: AsyncSession, officer: Officer, *, on: bool, notification_ref: str, offences: list[str],
                    max_age_days: int) -> dict[str, Any]:
    from app.services import workflow

    if "/" in officer.jurisdiction_path:
        raise CitizenChallanError("Only a state-level administrator can change this.")
    ref = notification_ref.strip()
    if on and len(ref) < 6:
        raise CitizenChallanError("Record the state's notification that allows challans from citizen reports "
                                  "(number and date) before turning this on.")
    bad = [o for o in offences if o not in OFFENCES]
    if bad or not offences:
        raise CitizenChallanError("Choose at least one offence.")
    if not 1 <= max_age_days <= 30:
        raise CitizenChallanError("Reports can be at most 1 to 30 days old.")
    value = {"on": on, "notification_ref": ref[:200], "offences": sorted(set(offences)), "max_age_days": max_age_days}
    await workflow.set_policy(db, officer, KEY, value)
    return value


def problems(rep: CitizenReport, r: dict[str, Any], now: datetime | None = None) -> list[str]:
    """Why this report cannot go for a challan; empty if it can."""
    now = now or datetime.now(UTC)
    if not r["on"]:
        return ["Challans from citizen reports are not turned on for this state."]
    out: list[str] = []
    cap = rep.capture or {}
    if not cap.get("in_app"):
        out.append("It was uploaded from the gallery, not recorded in the app.")
    else:
        if not cap.get("sealed"):
            out.append("The file's fingerprint does not match the one the app made when recording stopped.")
        if (cap.get("clock") or {}).get("status") not in ("ok", "corrected"):
            out.append("The phone's clock was not checked against the server.")
        spot = _spot(cap)
        if spot is None:
            out.append("No GPS position at the moment of the violation.")
        elif (spot.get("accuracy_m") or 999) > location.MAX_ACCURACY_M:
            out.append(f"The GPS position was worse than {location.MAX_ACCURACY_M:.0f} m.")
        elif (spot.get("gap_s") or 0) > location.MAX_GAP_S:
            out.append("The GPS reading is too far in time from the marked moment.")
        if cap.get("in_chosen_area") == "no":
            out.append("The GPS position is outside the area the reporter chose.")
    level = (rep.forensics or {}).get("level")
    if level in ("medium", "high"):
        out.append("The photo or video shows signs of editing.")
    if (now - rep.observed_at).days >= r["max_age_days"]:
        out.append(f"It is more than {r['max_age_days']} days old.")
    if rep.violation not in r["offences"]:
        out.append("The state does not allow challans from citizen reports for this offence.")
    if not (rep.plate and rep.vehicle):
        out.append("The plate has not been found in the vehicle registry.")
    return out


def _spot(cap: dict[str, Any]) -> dict[str, Any] | None:
    for m in cap.get("moments") or []:
        if m.get("where"):
            return {**m["where"], "at": m.get("at")}
    return None


async def _camera(db: AsyncSession, state: str, ref: str) -> Camera:
    """One "device" per state for citizen recordings: what the challan names as the source."""
    cid = f"CITIZEN-{state}"
    cam = await db.get(Camera, cid)
    if cam is None:
        cam = Camera(id=cid, name="Citizen report (recorded in the app)", place="Citizen reports",
                     jurisdiction_path=state, kind="citizen", lanes=[], enabled=False)
        db.add(cam)
    cam.device_approval_ref = ref
    return cam


async def forward(db: AsyncSession, rep: CitizenReport, officer: Officer) -> Case:
    """Makes a case from the report, for a different officer to decide. The caller commits."""
    from app.services import cases

    r = await rules(db)
    why = problems(rep, r)
    if why:
        raise CitizenChallanError(" ".join(why))
    cap = rep.capture or {}
    spot = _spot(cap) or {}
    cam = await _camera(db, rep.jurisdiction_path.split("/")[0], r["notification_ref"])
    await db.flush()
    await cases._lock_numbers(db)
    case = Case(number=await cases._next_number(db, Case, "HS"), violation=rep.violation, camera_id=cam.id,
                jurisdiction_path=rep.jurisdiction_path, observed_at=rep.observed_at, confidence=1.0,
                confidence_band="high", status="ready_for_review", plate=rep.plate, plate_source="officer",
                report_id=rep.id)
    db.add(case)
    await db.flush()
    where = {"ok": True, "lat": spot["lat"], "lon": spot["lon"], "accuracy_m": spot.get("accuracy_m"),
             "source": "phone_gps", "device": f"reporter's phone (report {rep.reference})", "gps_at": spot.get("at")}
    clock = {"source": "phone_checked", "offset_ms": (cap.get("clock") or {}).get("offset_ms", 0),
             "checked_at": rep.observed_at.isoformat(), "method": "checked against the server before recording"}
    for f in rep.frames:
        db.add(Detection(case_id=case.id, camera_id=cam.id, observed_at=rep.observed_at, violation=rep.violation,
                         confidence=1.0, track_id=f"report:{rep.reference}", boxes=[], model_versions={},
                         frame_evidence_id=f.evidence_id, extra={"citizen_report": rep.reference},
                         location=where, clock=clock))
    db.add(VehicleLookup(case_id=case.id, plate=rep.plate, found=True, vehicle=rep.vehicle,
                         owner_encrypted=rep.owner_encrypted, owner_phone_hash=rep.owner_phone_hash,
                         source=(await integrations.get(db, "vahan")).mode))
    rep.status = "sent_for_challan"
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="report.sent_for_challan",
                       record_type="report", record_id=str(rep.id),
                       detail={"report": rep.reference, "case": case.number, "officer": officer.full_name,
                               "badge": officer.badge_no, "notification": r["notification_ref"]})
    return case


async def forwarded_by(db: AsyncSession, case: Case) -> Any:
    if case.report_id is None:
        return None
    return (await db.execute(select(CitizenReport.decided_by_id).where(CitizenReport.id == case.report_id))).scalar()
