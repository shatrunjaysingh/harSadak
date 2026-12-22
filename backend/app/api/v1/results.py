"""Figures for the results screen, limited to the officer's area."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.deps import CurrentOfficer, DbSession, require_role
from app.core import audit, scope
from app.core.offences import REJECT_REASONS
from app.models import Case, OfficerDecision

router = APIRouter(tags=["results"])


@router.get("/results")
async def results(db: DbSession, officer: CurrentOfficer, area: str | None = None) -> dict[str, Any]:
    where = scope.visible(Case.jurisdiction_path, officer.jurisdiction_path, area)
    by_status = dict((await db.execute(select(Case.status, func.count()).where(where).group_by(Case.status))).all())
    by_violation = dict((await db.execute(
        select(Case.violation, func.count()).where(where).group_by(Case.violation))).all())
    reasons = dict((await db.execute(
        select(OfficerDecision.reason_code, func.count()).join(Case, Case.id == OfficerDecision.case_id)
        .where(where, OfficerDecision.decision == "reject").group_by(OfficerDecision.reason_code))).all())
    approved = by_status.get("challan_issued", 0) + by_status.get("approved", 0)
    decided = approved + by_status.get("rejected", 0)
    return {"cases": sum(by_status.values()), "by_status": by_status, "by_violation": by_violation,
            "reject_reasons": {REJECT_REASONS.get(k, k): v for k, v in reasons.items()},
            "approval_rate": round(approved / decided, 3) if decided else None}


@router.get("/audit/verify", dependencies=[Depends(require_role("supervisor", "admin"))])
async def verify(db: DbSession) -> dict[str, Any]:
    r = await audit.verify_chain(db)
    return {"ok": r.ok, "entries": r.entries, "first_bad_seq": r.first_bad_seq, "latest_hash": r.latest_hash}
