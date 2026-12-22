"""Figures for the results screen, limited to the officer's area."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentOfficer, DbSession, require
from app.core import audit, scope
from app.core.offences import OFFENCES, REJECT_REASONS
from app.core.rbac import Permission
from app.models import Camera, Case, OfficerDecision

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


APPROVED = {"approved", "challan_issued", "warning_issued"}


@router.get("/results/accuracy", dependencies=[Depends(require(Permission.RESULTS_READ))])
async def accuracy(db: DbSession, officer: CurrentOfficer, area: str | None = None) -> dict[str, Any]:
    """How often the system is right on real roads, judged by the officers' own decisions.

    "Real" means the officer saw the violation: approved, or rejected for a reason other
    than "no violation visible" (an unreadable plate is still a real violation).
    """
    where = scope.visible(Case.jurisdiction_path, officer.jurisdiction_path, area)
    rows = (await db.execute(
        select(Case).options(selectinload(Case.decisions))
        .where(where, Case.status.in_(APPROVED | {"rejected", "ai_cleared"}) | Case.ai_check.is_not(None))
        .order_by(Case.observed_at.desc()).limit(20000))).scalars().all()
    kinds = dict((await db.execute(select(Camera.id, Camera.kind))).all())

    def judged(c: Case) -> str | None:
        if c.status in APPROVED:
            return "real"
        if c.status == "rejected":
            last = c.decisions[-1] if c.decisions else None
            return "wrong" if last is not None and last.reason_code == "not_a_violation" else "real"
        return None

    def bucket() -> dict[str, int]:
        return {"decided": 0, "real": 0, "wrong": 0, "challans": 0}

    by_v: dict[str, dict[str, int]] = {}
    by_cam: dict[str, dict[str, int]] = {}
    ai = {"checked_and_decided": 0, "agree": 0, "ai_yes_officer_no": 0, "ai_no_officer_yes": 0,
          "ai_unsure": 0, "cleared": 0, "cleared_reopened": 0}
    for c in rows:
        j = judged(c)
        if j:
            for b in (by_v.setdefault(c.violation, bucket()), by_cam.setdefault(c.camera_id, bucket())):
                b["decided"] += 1
                b[j] += 1
                b["challans"] += c.status in APPROVED
        a = c.ai_check or {}
        if c.status == "ai_cleared" or a.get("reopened_by_officer"):
            ai["cleared"] += 1
            ai["cleared_reopened"] += bool(a.get("reopened_by_officer"))
        if j and a.get("status") == "done":
            ai["checked_and_decided"] += 1
            o = a.get("outcome")
            if o == "unsure":
                ai["ai_unsure"] += 1
            elif (o == "yes") == (j == "real"):
                ai["agree"] += 1
            else:
                ai["ai_yes_officer_no" if o == "yes" else "ai_no_officer_yes"] += 1

    def share(b: dict[str, int], k: str) -> float | None:
        return round(b[k] / b["decided"], 3) if b["decided"] else None

    return {
        "by_violation": [{"violation": k, "label": OFFENCES[k].label if k in OFFENCES else k, **b,
                          "real_share": share(b, "real"), "challan_share": share(b, "challans")}
                         for k, b in sorted(by_v.items(), key=lambda x: -x[1]["decided"])],
        "by_camera": [{"camera_id": k, "kind": kinds.get(k, "?"), **b, "real_share": share(b, "real")}
                      for k, b in sorted(by_cam.items(), key=lambda x: -x[1]["decided"])],
        "ai": ai,
    }
