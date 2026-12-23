"""Citizen reports: accepted from anyone, blurred before storage, reviewed by an officer,
and turned into a warning; or, where the state has turned it on, sent for a challan
that a second officer decides (services/citizen_challans.py)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import audit, crypto, rbac, scope
from app.core.offences import OFFENCES
from app.models import CitizenReport, Jurisdiction, Officer, ReportFrame, Warning
from app.services import capture, evidence_store, face_blur, integrations, notices, vehicle_registry

_NUMBER_LOCK = 7400213
IST = timezone(timedelta(hours=5, minutes=30))
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: read out over the phone

NOT_ACTIONABLE = {
    "not_a_violation": "No violation visible",
    "plate_unreadable": "Number plate cannot be read",
    "too_old": "Too long ago to act on",
    "duplicate": "Already reported",
    "poor_evidence": "Photo or video too unclear",
    "looks_edited": "Photo looks edited or AI-made",
    "other": "Other",
}


class ReportError(ValueError):
    pass


@dataclass
class ReportIn:
    violation: str
    jurisdiction_path: str
    observed_at: datetime
    place: str
    plate: str | None = None
    contact: str | None = None
    #: From the in-app recorder (services/capture.py); None for gallery uploads.
    capture: dict | None = None


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


async def submit(db: AsyncSession, r: ReportIn, files: list[tuple[bytes, str]]) -> tuple[CitizenReport, str]:
    """files: (bytes, mime). Returns the report and the reporter's secret key."""
    if r.violation not in OFFENCES:
        raise ReportError("Unknown violation.")
    area = await db.get(Jurisdiction, r.jurisdiction_path)
    if area is None or area.level == "state":
        raise ReportError("Choose the district or zone where it happened.")
    checked = None
    if r.capture is not None:
        if len(files) != 1 or not files[0][1].startswith("video/"):
            raise ReportError("An in-app recording is one video.")
        try:
            checked = capture.check(r.capture, files[0][0], area.geo)
        except capture.CaptureError as e:
            raise ReportError(str(e))
        r.observed_at = checked["observed_at"]
        spot = next((m["where"] for m in checked["summary"]["moments"] if m["where"]), None)
        if not (r.place or "").strip() and spot:
            r.place = f"GPS {spot['lat']:.5f}, {spot['lon']:.5f} (±{spot['accuracy_m'] or '?'} m)"
    if len((r.place or "").strip()) < 3:
        raise ReportError("Say where it happened.")
    if r.observed_at > datetime.now(UTC) + timedelta(minutes=5):
        raise ReportError("The time is in the future.")
    if r.observed_at < datetime.now(UTC) - timedelta(days=7):
        raise ReportError("Reports must be sent within 7 days.")
    if not files:
        raise ReportError("Add a photo or a video.")
    kinds = {m.split("/")[0] for _, m in files}
    if len(kinds) > 1 or kinds - {"image", "video"}:
        raise ReportError("Send up to 3 photos, or one video.")
    kind = "video" if "video" in kinds else "photo"
    if (kind == "video" and len(files) > 1) or len(files) > 3:
        raise ReportError("Send up to 3 photos, or one video.")

    frames: list[tuple[bytes, int]] = []
    for data, _ in files:
        frames += (face_blur.video_frames(data, at=checked["mark_seconds"] if checked else None)
                   if kind == "video" else [face_blur.photo(data)])

    key = secrets.token_urlsafe(18)
    rep = CitizenReport(
        reference="R" + "".join(secrets.choice(ALPHABET) for _ in range(9)),
        key_hash=_hash_key(key), violation=r.violation, jurisdiction_path=area.path,
        observed_at=r.observed_at, place=r.place.strip()[:160], media_kind=kind,
        original_sha256=[hashlib.sha256(d).hexdigest() for d, _ in files],
        plate=vehicle_registry.normalise(r.plate) if r.plate and vehicle_registry.looks_valid(r.plate) else None,
        reporter_contact_encrypted=crypto.encrypt_json({"contact": r.contact.strip()}) if r.contact else None,
        reporter_phone_hash=crypto.phone_hash(r.contact),
        capture=checked["summary"] if checked else None,
    )
    db.add(rep)
    await db.flush()
    for i, (jpg, n) in enumerate(frames):
        ev = await evidence_store.store(db, jpg, kind="citizen_frame", mime="image/jpeg")
        db.add(ReportFrame(report_id=rep.id, position=i, evidence_id=ev.id, faces_blurred=n))
    await audit.record(db, actor_type="public", actor_id="reporter", action="report.submitted",
                       record_type="report", record_id=str(rep.id),
                       detail={"report": rep.reference, "violation": rep.violation, "media": kind,
                               "frames": len(frames), "area": area.path, "in_app": checked is not None,
                               "sealed": checked["summary"]["sealed"] if checked else None})
    await db.commit()
    return rep, key


async def report_for_reporter(db: AsyncSession, reference: str, key: str) -> CitizenReport | None:
    rep = (await db.execute(select(CitizenReport).where(CitizenReport.reference == reference.strip().upper())
                            )).scalar_one_or_none()
    if rep is None or not hmac.compare_digest(rep.key_hash, _hash_key(key)):
        return None
    return rep


async def status_for_reporter(db: AsyncSession, reference: str, key: str) -> str | None:
    rep = await report_for_reporter(db, reference, key)
    return rep.status if rep else None


async def get_for(db: AsyncSession, officer: Officer, report_id: uuid.UUID) -> CitizenReport | None:
    q = select(CitizenReport).where(CitizenReport.id == report_id,
                                    scope.visible(CitizenReport.jurisdiction_path, officer.jurisdiction_path, None))
    return (await db.execute(q)).scalar_one_or_none()


async def set_plate(db: AsyncSession, rep: CitizenReport, plate: str, officer: Officer) -> None:
    if not rbac.can(officer.role, rbac.Permission.REPORT_DECIDE):
        raise ReportError("Your role cannot work on reports.")
    if rep.status != "submitted":
        raise ReportError("This report is already decided.")
    if not vehicle_registry.looks_valid(plate):
        raise ReportError("That does not look like an Indian registration number (for example JH01AB1234).")
    reg = await vehicle_registry.lookup(plate, (await integrations.get(db, "vahan")).mode)
    rep.plate = vehicle_registry.normalise(plate)
    rep.vehicle = reg.vehicle
    rep.owner_encrypted = crypto.encrypt_json(reg.owner) if reg.owner else None
    rep.owner_phone_hash = crypto.phone_hash((reg.owner or {}).get("mobile"))
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="report.plate_checked",
                       record_type="report", record_id=str(rep.id),
                       detail={"report": rep.reference, "plate": rep.plate, "found": reg.found,
                               "officer": officer.full_name, "badge": officer.badge_no})
    await db.commit()


async def decide(db: AsyncSession, rep: CitizenReport, officer: Officer, *, decision: str,
                 reason_code: str | None) -> CitizenReport:
    if not rbac.can(officer.role, rbac.Permission.REPORT_DECIDE):
        raise ReportError("Your role cannot decide reports.")
    if rep.status != "submitted":
        raise ReportError("This report is already decided.")
    now = datetime.now(UTC)
    if decision == "warn":
        if not (rep.plate and rep.vehicle):
            raise ReportError("Check the plate against the registry first.")
        o = OFFENCES[rep.violation]
        # Worded before taking the number lock: an Indicus call can take a while.
        body, source = await notices.draft(
            db, "warning", number="[NUMBER]", offence_hi=o.label_hi, offence_en=o.label.lower(),
            place=rep.place, when=rep.observed_at.astimezone(IST).strftime("%d %b %Y %H:%M"))
        await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _NUMBER_LOCK})
        n = (await db.execute(select(func.count()).select_from(Warning))).scalar_one() + 1
        number = f"W-{now.year}-{n:06d}"
        from app.services import workflow
        w = Warning(number=number, report_id=rep.id, text=body.replace("[NUMBER]", number), issued_by_id=officer.id)
        db.add(w)
        rep.status = "warning_prepared"
        await db.flush()
        workflow.queue(db, "sms", "warning", str(w.id), w.text,
                       facts={"number": number, "offence": o.label, "place": rep.place,
                              "when": rep.observed_at.astimezone(IST).strftime("%d %b %Y %H:%M")})
        detail = {"warning": w.number, "wording": source}
    elif decision == "challan":
        from app.services import citizen_challans

        try:
            case = await citizen_challans.forward(db, rep, officer)
        except citizen_challans.CitizenChallanError as e:
            raise ReportError(str(e))
        detail = {"case": case.number}
    elif decision == "not_actionable":
        if reason_code not in NOT_ACTIONABLE:
            raise ReportError("Choose a reason.")
        rep.status, rep.reason_code = "not_actionable", reason_code
        detail = {"reason": reason_code}
    else:
        raise ReportError("Unknown decision.")
    rep.decided_by_id, rep.decided_at = officer.id, now
    if rep.reporter_contact_encrypted:
        # The person who reported asked for updates: tell them what happened, never who the owner is.
        from app.services import workflow as wf

        outcome = {"warn": "a warning is being sent to the vehicle owner",
                   "challan": "it has been sent to an officer to decide on a challan"}.get(decision,
                                                                                         "it could not be acted on")
        outcome_hi = {"warn": "vahan malik ko chetavani bheji ja rahi hai",
                      "challan": "challan ke nirnay ke liye adhikari ko bheji gayi hai"}.get(decision,
                                                                                         "is par karyavahi nahi ho saki")
        wf.queue(db, "sms", "report", str(rep.id),
                 f"Aapki report {rep.reference} dekhi gayi: {outcome_hi}. / Your report {rep.reference} was checked: "
                 f"{outcome}. Thank you. - {settings.product_name}",
                 facts={"reference": rep.reference, "outcome": outcome})
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action=f"report.{decision}",
                       record_type="report", record_id=str(rep.id),
                       detail={"report": rep.reference, "officer": officer.full_name, "badge": officer.badge_no,
                               **detail})
    await db.commit()
    await db.refresh(rep)
    return rep
