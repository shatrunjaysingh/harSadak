"""The audit log, readable by auditors and administrators. Entries about cases and
reports are limited to the reader's area; account and settings entries need a
state-level reader."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select

from app.api.deps import CurrentOfficer, DbSession, require
from app.core import scope
from app.core.rbac import Permission
from app.models import AuditEntry, Camera, Case, CitizenReport, Officer, Shift, Vehicle

router = APIRouter(prefix="/audit", tags=["audit"], dependencies=[Depends(require(Permission.AUDIT_READ))])

#: Fields shown from an entry's detail. Never free text or anything personal.
SHOWN = ("case", "report", "violation", "plate", "found", "reason", "challan", "warning", "officer", "badge",
         "username", "role", "area", "mode", "enabled", "ok", "added", "updated", "skipped", "changes",
         "camera", "vehicle", "registration", "operator", "fields", "marks", "bodycam", "assigned_site")


@router.get("/log")
async def log(db: DbSession, officer: CurrentOfficer, before: int | None = None, limit: int = 100) -> dict[str, Any]:
    mine = officer.jurisdiction_path
    state_level = "/" not in mine
    case_ids = select(Case.id.cast(AuditEntry.record_id.type)).where(scope.visible(Case.jurisdiction_path, mine))
    report_ids = select(CitizenReport.id.cast(AuditEntry.record_id.type)).where(
        scope.visible(CitizenReport.jurisdiction_path, mine))
    officer_ids = select(Officer.id.cast(AuditEntry.record_id.type)).where(scope.visible(Officer.jurisdiction_path, mine))
    camera_ids = select(Camera.id).where(scope.visible(Camera.jurisdiction_path, mine))
    vehicle_ids = select(Vehicle.id).where(scope.visible(Vehicle.jurisdiction_path, mine))
    shift_ids = select(Shift.id.cast(AuditEntry.record_id.type)).where(scope.visible(Shift.jurisdiction_path, mine))
    allowed = or_(
        (AuditEntry.record_type == "camera") & AuditEntry.record_id.in_(camera_ids),
        (AuditEntry.record_type == "vehicle") & AuditEntry.record_id.in_(vehicle_ids),
        (AuditEntry.record_type == "shift") & AuditEntry.record_id.in_(shift_ids),
        (AuditEntry.record_type == "case") & AuditEntry.record_id.in_(case_ids),
        (AuditEntry.record_type == "report") & AuditEntry.record_id.in_(report_ids),
        (AuditEntry.record_type == "officer") & AuditEntry.record_id.in_(officer_ids),
        *( [AuditEntry.record_type.in_(("integration", "feature", "patrol", "officer"))] if state_level else []),
    )
    q = select(AuditEntry).where(allowed).order_by(AuditEntry.seq.desc()).limit(max(1, min(limit, 200)))
    if before:
        q = q.where(AuditEntry.seq < before)
    rows = list((await db.execute(q)).scalars())
    return {"entries": [{"seq": e.seq, "at": e.at.isoformat(), "action": e.action, "actor_type": e.actor_type,
                         "record_type": e.record_type,
                         "detail": {k: e.detail[k] for k in SHOWN if k in e.detail}} for e in rows],
            "next_before": rows[-1].seq if len(rows) == max(1, min(limit, 200)) else None}
