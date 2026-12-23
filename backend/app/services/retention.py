"""How long personal data is kept, and removing it when that time is up (DPDP Act:
kept only as long as the purpose needs it). Runs once a day; a state-level
administrator sets the periods, within limits that keep what the law and appeals need.

What goes, and when (days, counted from the decision or the issue):

    rejected      90   cases rejected by an officer or cleared by the AI second look:
                       frames, plate crop, owner lookup and plate
    challan     1095   challan cases, once no appeal is open: also the challan PDF
    reports       90   citizen reports that did not become a challan: frames, the
                       owner's details and the plate
    contact       30   the reporter's mobile number, kept only to tell them the outcome
    plate_crops  365   the camera's plate crops (the training set) on every case
    nic_files    180   NIC hand-over files, once NIC's numbers are recorded

What stays: a stub of each record with its counts (violation, district, dates,
status), and every evidence file's SHA-256, so the audit log still says exactly
what existed and when it was removed. Undecided work is never touched. Live GPS
has its own period (settings.gps_keep_days). The audit log is never deleted.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.models import (
    Appeal,
    Case,
    Challan,
    CitizenReport,
    Detection,
    EvidenceFile,
    NicBatch,
    Officer,
    ReportFrame,
)
from app.services import evidence_store

log = logging.getLogger(__name__)

KEY = "retention"
DEFAULT = {"rejected": 90, "challan": 1095, "reports": 90, "contact": 30, "plate_crops": 365, "nic_files": 180}
#: The shortest a state may choose: appeals, court and audit need at least this.
MINIMUM = {"rejected": 30, "challan": 365, "reports": 30, "contact": 7, "plate_crops": 30, "nic_files": 90}
MAXIMUM = 3650
CLOSED_CASE = ("rejected", "ai_cleared")


class RetentionError(Exception):
    pass


async def rules(db: AsyncSession) -> dict[str, int]:
    from app.services import workflow

    return {**DEFAULT, **(await workflow.policy(db, KEY, DEFAULT) or {})}


async def set_rules(db: AsyncSession, officer: Officer, new: dict[str, int]) -> dict[str, int]:
    from app.services import workflow

    if "/" in officer.jurisdiction_path:
        raise RetentionError("Only a state-level administrator can change how long data is kept.")
    out = {}
    for k, v in {**await rules(db), **new}.items():
        if k not in DEFAULT:
            raise RetentionError(f"Unknown period: {k}")
        if not MINIMUM[k] <= int(v) <= MAXIMUM:
            raise RetentionError(f"{k}: between {MINIMUM[k]} and {MAXIMUM} days.")
        out[k] = int(v)
    await workflow.set_policy(db, officer, KEY, out)
    return out


async def _erase_unshared(db: AsyncSession, ids: set[uuid.UUID], now: datetime, keep_cases: bool = True) -> int:
    """Erase these evidence files, unless a record that is being kept still uses one."""
    if not ids:
        return 0
    n = 0
    for ev in (await db.execute(select(EvidenceFile).where(EvidenceFile.id.in_(ids)))).scalars():
        if ev.erased_at is not None:
            continue
        used = (await db.execute(select(Detection.id).join(Case, Case.id == Detection.case_id).where(
            Detection.frame_evidence_id == ev.id, Case.purged_at.is_(None)).limit(1))).first()
        used = used or (await db.execute(select(ReportFrame.id).join(CitizenReport).where(
            ReportFrame.evidence_id == ev.id, CitizenReport.purged_at.is_(None)).limit(1))).first()
        if used:
            continue
        n += evidence_store.erase(ev, now)
    return n


async def _purge_case(db: AsyncSession, case: Case, now: datetime, with_pdf: bool) -> set[uuid.UUID]:
    files = {d.frame_evidence_id for d in case.detections}
    crop = (case.plate_read or {}).get("crop_evidence_id")
    if crop:
        files.add(uuid.UUID(crop))
    if with_pdf and case.challan is not None:
        files.add(case.challan.pdf_evidence_id)
    for lk in list(case.lookups):
        await db.delete(lk)
    case.plate, case.plate_read, case.purged_at = None, None, now
    if case.ai_check and isinstance(case.ai_check.get("answer"), dict):
        case.ai_check = {**case.ai_check, "answer": {**case.ai_check["answer"], "plate": ""}}
    return files


async def due(db: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    """What the next run would remove, for the administrator's screen. Counts only."""
    return await run(db, now, dry_run=True)


async def run(db: AsyncSession, now: datetime | None = None, dry_run: bool = False) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    r = await rules(db)
    ago = {k: now - timedelta(days=v) for k, v in r.items()}
    out = dict.fromkeys(("rejected_cases", "challan_cases", "reports", "contacts", "plate_crops", "nic_files",
                         "files_erased"), 0)
    files: set[uuid.UUID] = set()

    # Rejected or cleared cases: decided (last change) before the period.
    for case in (await db.execute(select(Case).where(
            Case.purged_at.is_(None), Case.status.in_(CLOSED_CASE), Case.updated_at < ago["rejected"]))).scalars():
        out["rejected_cases"] += 1
        if not dry_run:
            files |= await _purge_case(db, case, now, with_pdf=False)

    # Challan cases with no appeal open.
    open_appeal = select(Appeal.challan_id).where(Appeal.status == "open")
    for case in (await db.execute(select(Case).join(Challan, Challan.case_id == Case.id).where(
            Case.purged_at.is_(None), Challan.issued_at < ago["challan"], Challan.id.notin_(open_appeal)))).scalars():
        out["challan_cases"] += 1
        if not dry_run:
            files |= await _purge_case(db, case, now, with_pdf=True)

    # Citizen reports that did not become a challan.
    for rep in (await db.execute(select(CitizenReport).where(
            CitizenReport.purged_at.is_(None), CitizenReport.status != "sent_for_challan",
            CitizenReport.status != "submitted", CitizenReport.decided_at < ago["reports"]))).scalars():
        out["reports"] += 1
        if not dry_run:
            files |= {f.evidence_id for f in rep.frames}
            rep.owner_encrypted, rep.owner_phone_hash, rep.plate, rep.vehicle = None, None, None, None
            rep.reporter_contact_encrypted, rep.purged_at = None, now

    # The reporter's mobile, once they have been told.
    from app.services import rewards

    for rep in (await db.execute(select(CitizenReport).where(
            CitizenReport.reporter_contact_encrypted.is_not(None), CitizenReport.decided_at < ago["contact"],
            # Kept while a reward is still to be claimed or paid: the reporter must be told.
            CitizenReport.id.not_in(rewards.holds_contact())))).scalars():
        out["contacts"] += 1
        if not dry_run:
            rep.reporter_contact_encrypted = None

    # Plate crops on cases that are kept.
    for case in (await db.execute(select(Case).where(
            Case.purged_at.is_(None), Case.plate_read.is_not(None), Case.created_at < ago["plate_crops"]))).scalars():
        crop = (case.plate_read or {}).get("crop_evidence_id")
        if not crop:
            continue
        out["plate_crops"] += 1
        if not dry_run:
            files.add(uuid.UUID(crop))
            case.plate_read = {**case.plate_read, "crop_evidence_id": None}

    # NIC hand-over files, once numbered.
    for b in (await db.execute(select(NicBatch).join(EvidenceFile, EvidenceFile.id == NicBatch.file_evidence_id).where(
            NicBatch.status == "numbered", NicBatch.made_at < ago["nic_files"], EvidenceFile.erased_at.is_(None)))).scalars():
        out["nic_files"] += 1
        if not dry_run:
            files.add(b.file_evidence_id)

    if dry_run:
        return {"rules": r, "due": out}
    await db.flush()
    out["files_erased"] = await _erase_unshared(db, files, now)
    if any(out.values()):
        await audit.record(db, actor_type="service", actor_id="retention", action="retention.applied",
                           record_type="retention", record_id=now.date().isoformat(), detail={**out, "rules": r})
    await db.commit()
    return {"rules": r, "done": out}


async def run_forever(session_factory, every_s: int = 3600) -> None:
    last = None
    while True:
        try:
            today = datetime.now(UTC).date()
            if last != today:
                from app.services import rewards

                async with session_factory() as db:
                    await rewards.sweep(db)  # first: a reward keeps the reporter's mobile
                async with session_factory() as db:
                    await run(db)
                last = today
        except Exception as e:  # noqa: BLE001 - must not die
            log.warning("retention run failed: %s", type(e).__name__)
        await asyncio.sleep(every_s)
