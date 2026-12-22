"""Figures for the results screen, limited to the officer's area."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.deps import CurrentOfficer, DbSession, require
from app.core import audit, scope
from app.core.offences import REJECT_REASONS
from app.core.rbac import Permission
from app.models import Case, OfficerDecision

router = APIRouter(tags=["results"])


@router.get("/results", dependencies=[Depends(require(Permission.RESULTS_READ))])
async def results(db: DbSession, officer: CurrentOfficer, area: str | None = None) -> dict[str, Any]:
    where = scope.visible(Case.jurisdiction_path, officer.jurisdiction_path, area)
    by_status = dict((await db.execute(select(Case.status, func.count()).where(where).group_by(Case.status))).all())
    by_violation = dict((await db.execute(
        select(Case.violation, func.count()).where(where).group_by(Case.violation))).all())
    reasons = dict((await db.execute(
        select(OfficerDecision.reason_code, func.count()).join(Case, Case.id == OfficerDecision.case_id)
        .where(where, OfficerDecision.decision == "reject").group_by(OfficerDecision.reason_code))).all())
    from app.models import Challan

    cancelled = (await db.execute(select(func.count()).select_from(Challan).join(Case, Case.id == Challan.case_id)
                                  .where(where, Challan.status == "cancelled"))).scalar_one()
    approved = by_status.get("challan_issued", 0) + by_status.get("approved", 0) + by_status.get("warning_issued", 0)
    decided = approved + by_status.get("rejected", 0)
    return {"cases": sum(by_status.values()), "by_status": by_status, "by_violation": by_violation,
            "reject_reasons": {REJECT_REASONS.get(k, k): v for k, v in reasons.items()},
            "approval_rate": round(approved / decided, 3) if decided else None,
            "cancelled_on_appeal": cancelled}


@router.get("/audit/verify", dependencies=[Depends(require(Permission.AUDIT_READ))])
async def verify(db: DbSession) -> dict[str, Any]:
    r = await audit.verify_chain(db)
    return {"ok": r.ok, "entries": r.entries, "first_bad_seq": r.first_bad_seq, "latest_hash": r.latest_hash}


@router.get("/results/impact", dependencies=[Depends(require(Permission.RESULTS_READ))])
async def impact(db: DbSession, officer: CurrentOfficer, months: int = 6) -> dict[str, Any]:
    """Deaths before and after the programme start, in pilot areas and in control
    areas. The honest number is the difference between the two changes: a fall that
    also happened in the control areas was not caused by enforcement."""
    from datetime import date

    from app.models import CrashStat, Jurisdiction

    areas = [j for j in (await db.execute(select(Jurisdiction).where(
        scope.visible(Jurisdiction.path, officer.jurisdiction_path), Jurisdiction.programme != "none"))).scalars()]
    groups: dict[str, dict[str, float]] = {g: {"before": 0, "after": 0, "areas": 0, "months_before": 0,
                                               "months_after": 0} for g in ("pilot", "control")}
    rows = []
    for j in areas:
        start = j.programme_start
        y, m = start.year, start.month - months
        while m <= 0:
            y, m = y - 1, m + 12
        first = date(y, m, 1)
        stats = list((await db.execute(select(CrashStat).where(CrashStat.jurisdiction_path == j.path,
                                                                 CrashStat.month >= first))).scalars())
        before = [s for s in stats if s.month < date(start.year, start.month, 1)]
        after = [s for s in stats if s.month >= date(start.year, start.month, 1)]
        b, a = sum(s.deaths for s in before), sum(s.deaths for s in after)
        g = groups[j.programme]
        g["before"] += b / max(1, len(before))
        g["after"] += a / max(1, len(after))
        g["areas"] += 1
        rows.append({"path": j.path, "name": j.name, "programme": j.programme, "start": start.isoformat(),
                     "deaths_per_month_before": round(b / max(1, len(before)), 2),
                     "deaths_per_month_after": round(a / max(1, len(after)), 2) if after else None,
                     "months_before": len(before), "months_after": len(after)})

    def change(g):
        return None if not g["areas"] or not g["before"] else round((g["after"] - g["before"]) / g["before"] * 100, 1)

    p, c = change(groups["pilot"]), change(groups["control"])
    return {"areas": rows, "pilot_change_pct": p, "control_change_pct": c,
            "difference_pct_points": None if p is None or c is None else round(p - c, 1),
            "note": "Needs several months of data on both sides before it means anything."}
