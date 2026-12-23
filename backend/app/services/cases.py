"""Case rules. Fixed in code, not left to AI:

* Only a logged-in officer can approve a case. No ingest, schedule or batch path
  approves, and there is no "approve all".
* Approval needs a valid plate, a registration record found for it, the officer's
  confirmation that the vehicle in the evidence matches that record, and proof that the
  officer saw the current evidence (the hashes they were shown equal the case's).
* Every change writes its audit entry in the same transaction; if that fails, nothing
  changes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import audit, crypto, rbac, scope
from app.core.offences import OFFENCES, REJECT_REASONS
from app.models import (
    Camera,
    Case,
    Challan,
    CitizenReport,
    Detection,
    Officer,
    OfficerDecision,
    VehicleLookup,
)
from app.models.case import CASE_NUMBERS
from app.services import (
    challan_map,
    challan_pdf,
    evidence_store,
    frame_clock,
    integrations,
    location,
    notice,
    vehicle_registry,
)

CLOSED = {"approved", "rejected", "challan_issued", "warning_issued", "ai_pending", "ai_cleared"}
_NUMBER_LOCK = 7_400_212


class CaseError(ValueError):
    """A rule was not met. The message is shown to the officer as it is."""


def band(conf: float) -> str:
    return "high" if conf >= 0.8 else "medium" if conf >= 0.5 else "low"


def evidence_hashes(case: Case) -> list[str]:
    return sorted({d.frame.sha256 for d in case.detections})


async def get_case(db: AsyncSession, case_id: uuid.UUID) -> Case | None:
    """Unscoped: for services only. Routes use `get_case_for`."""
    return (await db.execute(
        select(Case).where(Case.id == case_id).execution_options(populate_existing=True)
    )).scalar_one_or_none()


async def get_case_for(db: AsyncSession, officer: Officer, case_id: uuid.UUID) -> Case | None:
    """The case if it lies in the officer's area; otherwise None, as if it did not exist."""
    return (await db.execute(
        select(Case).where(Case.id == case_id, scope.visible(Case.jurisdiction_path, officer.jurisdiction_path))
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()


async def _lock_numbers(db: AsyncSession) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _NUMBER_LOCK})


async def _next_number(db: AsyncSession, model: Any, prefix: str) -> str:
    if model is Case:
        n = (await db.execute(select(CASE_NUMBERS.next_value()))).scalar_one()
    else:  # challans: gapless, under _lock_numbers
        n = (await db.execute(select(func.count()).select_from(model))).scalar_one() + 1
    return f"{prefix}-{datetime.now(UTC).year}-{n:06d}"


@dataclass
class DetectionIn:
    camera_id: str
    observed_at: datetime
    violation: str
    confidence: float
    track_id: str
    boxes: list[dict[str, Any]]
    model_versions: dict[str, str]
    source_video: str | None = None
    frame_index: int | None = None
    plate: str | None = None
    plate_confidence: float | None = None
    plate_reads: int | None = None
    plate_raw: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    gps: dict[str, Any] | None = None
    clock: dict[str, Any] | None = None


async def ingest(db: AsyncSession, d: DetectionIn, frame_jpeg: bytes,
                 plate_crop: bytes | None = None) -> tuple[Case, bool]:
    """Store one detection from the vision service. Returns (case, created)."""
    if d.violation not in OFFENCES:
        raise CaseError(f"Unknown violation type: {d.violation}")
    camera = await db.get(Camera, d.camera_id)
    if camera is None:
        raise CaseError(f"Unknown camera: {d.camera_id}")
    # The file first, outside any lock. Then one lock per vehicle track only, so two
    # detections of the same vehicle never make two cases, and cameras never wait on each other.
    frame = await evidence_store.store(db, frame_jpeg, kind="frame", mime="image/jpeg")
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
                     {"k": f"{d.camera_id}|{d.track_id}|{d.violation}|{d.source_video}"})
    gps = d.gps
    if gps is None and camera.kind in location.MOBILE:  # a vehicle's phone streams GPS to us live
        from app.services import live

        gps = await live.fix_for(db, camera, d.observed_at)

    # The same vehicle, the same violation, the same video: one case, several detections.
    case = None
    if d.source_video:
        case = (await db.execute(
            select(Case).join(Detection)
            .where(Detection.camera_id == d.camera_id, Detection.track_id == d.track_id,
                   Detection.violation == d.violation, Detection.source_video == d.source_video)
        )).scalars().first()
    created = case is None
    if case is None:
        case = Case(number=await _next_number(db, Case, "HS"), violation=d.violation, camera_id=d.camera_id,
                    jurisdiction_path=camera.jurisdiction_path,
                    observed_at=d.observed_at, confidence=d.confidence, confidence_band=band(d.confidence),
                    # A candidate (helmet, seatbelt) waits for the AI second look before any officer sees it.
                    status="ai_pending" if (d.extra or {}).get("candidate")
                    else "needs_plate")
        if camera.kind in location.MOBILE:
            from app.services import fleet

            shift = await fleet.shift_for(db, camera, d.observed_at)
            case.shift_id = shift.id if shift else None
        db.add(case)
        await db.flush()
    else:
        case.confidence = max(case.confidence, d.confidence)
        case.confidence_band = band(case.confidence)

    db.add(Detection(case_id=case.id, camera_id=d.camera_id, observed_at=d.observed_at, violation=d.violation,
                     confidence=d.confidence, track_id=d.track_id, boxes=d.boxes,
                     model_versions=d.model_versions, frame_evidence_id=frame.id, source_video=d.source_video,
                     frame_index=d.frame_index, extra=d.extra or {},
                     location=location.for_frame(camera, d.observed_at, gps), clock=d.clock))
    await db.flush()
    await audit.record(
        db, actor_type="service", actor_id="vision",
        action="case.created" if created else "case.detection_added", record_type="case", record_id=str(case.id),
        detail={"case": case.number, "violation": d.violation, "confidence": d.confidence,
                "frame_sha256": frame.sha256, "models": d.model_versions},
    )
    if d.plate and case.plate_read is None:
        # Kept, measured against the officer, and filled in only for a camera that has proven itself.
        from app.services import plate_reading

        use = await plate_reading.record(db, case, text=d.plate, confidence=d.plate_confidence or 0,
                                         reads=d.plate_reads or 1, raw=d.plate_raw,
                                         model=(d.model_versions or {}).get("plates"), crop=plate_crop)
        if use and case.status == "needs_plate":
            await _check_plate(db, case, d.plate, source="vision", actor=("service", "vision"))
    await db.commit()
    return await get_case(db, case.id), created


async def _check_plate(db: AsyncSession, case: Case, plate: str, *, source: str,
                       actor: tuple[str, str]) -> VehicleLookup:
    plate = vehicle_registry.normalise(plate)
    reg = await vehicle_registry.lookup(plate, (await integrations.get(db, "vahan")).mode)
    found, src = reg.found, reg.source
    lk = VehicleLookup(case_id=case.id, plate=plate, found=found, vehicle=reg.vehicle, source=src,
                       owner_encrypted=crypto.encrypt_json(reg.owner) if reg.owner else None,
                       owner_phone_hash=crypto.phone_hash((reg.owner or {}).get("mobile")))
    db.add(lk)
    case.plate, case.plate_source = plate, source
    case.status = "ready_for_review" if found else "needs_plate"
    await db.flush()
    await audit.record(db, actor_type=actor[0], actor_id=actor[1], action="case.plate_checked",
                       record_type="case", record_id=str(case.id),
                       detail={"case": case.number, "plate": plate, "found": found, "source": src,
                               "plate_source": source})
    return lk


async def set_plate(db: AsyncSession, case: Case, plate: str, officer: Officer) -> VehicleLookup:
    if not rbac.can(officer.role, rbac.Permission.CASE_DECIDE):
        raise CaseError("Your role cannot work on cases.")
    if case.status in CLOSED:
        raise CaseError("This case is already decided.")
    if not vehicle_registry.looks_valid(plate):
        raise CaseError("That does not look like an Indian registration number (for example JH01AB1234).")
    from app.services import plate_reading

    plate_reading.officer_checked(case, plate)
    lk = await _check_plate(db, case, plate, source="officer", actor=("officer", str(officer.id)))
    await db.commit()
    return lk


async def reopen(db: AsyncSession, case: Case, officer: Officer) -> Case:
    """A spot check: an officer disagrees with the AI clearing a helmet candidate."""
    if not rbac.can(officer.role, rbac.Permission.CASE_DECIDE):
        raise CaseError("Your role cannot work on cases.")
    if case.status != "ai_cleared":
        raise CaseError("Only a case the AI cleared can be reopened.")
    case.status = "needs_plate"
    case.ai_check = {**(case.ai_check or {}), "reopened_by_officer": True}  # the AI was wrong: counted in Results
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="case.reopened",
                       record_type="case", record_id=str(case.id), detail={"case": case.number})
    await db.commit()
    return case


async def decide(db: AsyncSession, case: Case, officer: Officer, *, decision: str, reason_code: str | None,
                 reason_text: str | None, vehicle_match_confirmed: bool, evidence_seen: list[str]) -> Case:
    if not rbac.can(officer.role, rbac.Permission.CASE_DECIDE):
        raise CaseError("Your role cannot decide cases.")
    if decision not in {"approve", "reject", "more_evidence"}:
        raise CaseError("Unknown decision.")
    if case.status in CLOSED:
        raise CaseError("This case is already decided.")
    if sorted(set(evidence_seen)) != evidence_hashes(case):
        raise CaseError("The evidence changed while you were reviewing. Reload the case and look again.")

    lk = case.lookups[-1] if case.lookups else None
    if decision == "approve":
        if case.status != "ready_for_review" or lk is None or not lk.found or lk.plate != case.plate:
            raise CaseError("A registration record must be found for the plate before approval.")
        if not vehicle_match_confirmed:
            raise CaseError("Confirm that the vehicle in the evidence matches the registration record.")
        if case.report_id is not None:
            from app.services import citizen_challans

            if await citizen_challans.forwarded_by(db, case) == officer.id:
                raise CaseError("You sent this citizen report for a challan: a different officer must decide it.")
        from app.services import fleet

        device = await fleet.device_problem(db, case.camera, case.observed_at)
        if device:
            raise CaseError(f"{device} Reject it or ask for more evidence.")
        when = frame_clock.of_case(case)
        if when["status"] == "bad":
            raise CaseError(f"When this happened is not certain enough for a challan: {when['problem']} "
                            "Reject it or ask for more evidence.")
        if location.of_case(case)["status"] != "ok":
            raise CaseError("Where this happened is not certain enough for a challan: "
                            + " ".join(location.of_case(case)["problems"])
                            + " Reject it or ask for more evidence.")
    else:
        if not reason_code or reason_code not in REJECT_REASONS:
            raise CaseError("Choose a reason.")
        if reason_code == "other" and not (reason_text or "").strip():
            raise CaseError("Explain the reason.")

    await _lock_numbers(db)
    hashes = evidence_hashes(case)
    dec = OfficerDecision(case_id=case.id, officer_id=officer.id, decision=decision, reason_code=reason_code,
                          reason_text=(reason_text or "").strip() or None, evidence_hashes=hashes,
                          plate_confirmed=case.plate if decision == "approve" else None,
                          vehicle_match_confirmed=vehicle_match_confirmed, decided_at=datetime.now(UTC))
    db.add(dec)
    case.status = {"approve": "approved", "reject": "rejected", "more_evidence": "more_evidence"}[decision]
    await db.flush()
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action=f"case.{decision}",
                       record_type="case", record_id=str(case.id),
                       detail={"case": case.number, "officer": officer.username, "badge": officer.badge_no,
                               "reason": reason_code, "evidence": hashes, "plate": dec.plate_confirmed})
    if decision == "approve":
        from app.services import workflow  # here: workflow imports this module's neighbours

        if await workflow.in_warning_period(db, case.observed_at):
            await workflow.camera_warning(db, case, officer)
        else:
            ch = await _make_challan(db, case, officer, dec, lk)
            await workflow.after_challan(db, case, ch)
    await db.commit()
    return await get_case(db, case.id)


async def _make_challan(db: AsyncSession, case: Case, officer: Officer, dec: OfficerDecision,
                        lk: VehicleLookup) -> Challan:
    from app.services import workflow  # here: workflow imports this module's neighbours

    demo = settings.demo_mode
    offence = OFFENCES[case.violation]
    best = max(case.detections, key=lambda x: x.confidence)
    number = await _next_number(db, Challan, "HS-DEMO" if demo else "HS-CH")
    cam = case.camera
    # The only place owner details are decrypted: to print them on the challan.
    record = {**(lk.vehicle or {}), **(crypto.decrypt_json(lk.owner_encrypted) if lk.owner_encrypted else {})}
    where = location.of_case(case)
    map_png, map_note = await challan_map.for_case(db, where)
    frame, boxes, caption, more = evidence_store.read(best.frame), best.boxes, "", []
    if case.violation == "red_light":
        # Two frames make the case: before the stop line with the signal red, and past it.
        by = {(d.extra or {}).get("frame"): d for d in sorted(case.detections, key=lambda x: x.frame_index or 0)}
        b, a = by.get("before the stop line"), by.get("past the stop line")
        if b and a:
            red = (b.extra or {}).get("red_for_s")
            frame, boxes = evidence_store.read(b.frame), b.boxes
            caption = f"1. Before the stop line, signal red{f' for {red} s' if red else ''}."
            more = [(evidence_store.read(a.frame), a.boxes, "2. Past the stop line, signal still red.")]
    elif case.violation == "no_parking":
        mins = (best.extra or {}).get("stood_minutes")
        caption = f"Standing in the marked no-parking zone for {mins} minutes." if mins else ""
    pdf = challan_pdf.render(
        map_png=map_png, map_note=map_note, when=frame_clock.of_case(case),
        number=number, case_number=case.number, offence=offence, plate=case.plate or "", record=record,
        record_source=lk.source,
        camera={"id": cam.id, "name": cam.name, "kind": cam.kind,
                # A citizen report: the place the reporter gave, checked against the phone's GPS.
                "place": (await db.get(CitizenReport, case.report_id)).place if case.report_id else cam.place,
                "device_approval_ref": cam.device_approval_ref},
        where=where,
        observed_at=case.observed_at,
        officer={"full_name": officer.full_name, "designation": officer.designation, "badge_no": officer.badge_no},
        decided_at=dec.decided_at, frame=frame, boxes=boxes, frame_caption=caption, more_frames=more,
        evidence_hashes=dec.evidence_hashes, demo=demo,
        notice_facts=notice.Facts(
            number=number, plate=case.plate or "", offence_en=offence.label, offence_hi=offence.label_hi,
            section=offence.section, fine_inr=offence.fine_inr, observed_at=case.observed_at,
            place=(await db.get(CitizenReport, case.report_id)).place if case.report_id else cam.place,
            pay_url=workflow.PAY_URL, portal_url=f"{settings.public_web_url.rstrip('/')}/challan"),
        notice_santali=settings.notice_santali,
    )
    ev = await evidence_store.store(db, pdf, kind="challan_pdf", mime="application/pdf")
    ch = Challan(case_id=case.id, number=number, offence=offence.label, mv_act_section=offence.section,
                 fine_inr=offence.fine_inr, pdf_evidence_id=ev.id, issued_by=officer.id, demo=demo)
    db.add(ch)
    case.status = "challan_issued"
    await db.flush()
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="challan.generated",
                       record_type="case", record_id=str(case.id),
                       detail={"case": case.number, "challan": number, "pdf_sha256": ev.sha256, "demo": demo})
    return ch
