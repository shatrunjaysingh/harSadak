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


# --- what officers on duty saw, against what the cameras found ------------------------

#: A mark and a case are the same event if they are this close in time.
MATCH_S = 30


@router.get("/results/marks", dependencies=[Depends(require(Permission.RESULTS_READ))])
async def marks_against_cases(db: DbSession, officer: CurrentOfficer, area: str | None = None,
                              days: int = 30) -> dict[str, Any]:
    """For shifts with a vehicle or body camera: each "I saw one" mark is matched to a
    case from that shift's cameras of the same violation within 30 s. A mark with no
    case is one the cameras missed; a case with no mark is one only the camera saw
    (the crew may simply not have noticed: it is not counted against the camera)."""
    from datetime import UTC, datetime, timedelta

    from app.models import Shift, ShiftMark

    since = datetime.now(UTC) - timedelta(days=max(1, min(days, 365)))
    shifts = (await db.execute(select(Shift).where(
        scope.visible(Shift.jurisdiction_path, officer.jurisdiction_path, area), Shift.started_at >= since))).scalars().all()
    cams = (await db.execute(select(Camera))).scalars().all()
    by_type: dict[str, dict[str, int]] = {}
    rows: list[dict[str, Any]] = []
    for s in shifts:
        ids = [c.id for c in cams if (s.vehicle_id and c.vehicle_id == s.vehicle_id) or c.id == s.bodycam_id]
        end = s.ended_at or datetime.now(UTC)
        marks = (await db.execute(select(ShiftMark).where(ShiftMark.shift_id == s.id).order_by(ShiftMark.at))).scalars().all()
        found = [] if not ids else (await db.execute(select(Case).where(
            Case.camera_id.in_(ids), Case.observed_at >= s.started_at - timedelta(seconds=MATCH_S),
            Case.observed_at <= end + timedelta(seconds=MATCH_S)).order_by(Case.observed_at))).scalars().all()
        used: set = set()
        matched = missed = 0
        for m in marks:
            hit = next((c for c in found if c.id not in used
                        and (m.violation == "other" or c.violation == m.violation)
                        and abs((c.observed_at - m.at).total_seconds()) <= MATCH_S), None)
            t = by_type.setdefault(m.violation, {"marks": 0, "matched": 0, "missed": 0, "camera_only": 0})
            t["marks"] += 1
            if hit is not None:
                used.add(hit.id)
                matched += 1
                t["matched"] += 1
            else:
                missed += 1
                t["missed"] += 1
        camera_only = [c for c in found if c.id not in used]
        for c in camera_only:
            by_type.setdefault(c.violation, {"marks": 0, "matched": 0, "missed": 0, "camera_only": 0})["camera_only"] += 1
        if marks or found:
            rows.append({"shift_id": str(s.id), "started_at": s.started_at.isoformat(), "vehicle_id": s.vehicle_id,
                         "bodycam_id": s.bodycam_id, "cameras": len(ids), "marks": len(marks), "matched": matched,
                         "missed": missed, "camera_only": len(camera_only)})
    total = {k: sum(t[k] for t in by_type.values()) for k in ("marks", "matched", "missed", "camera_only")}
    return {"days": days, "match_seconds": MATCH_S, "total": total,
            "caught_share": round(total["matched"] / total["marks"], 3) if total["marks"] else None,
            "by_violation": [{"violation": k, "label": OFFENCES[k].label if k in OFFENCES else "Other", **v,
                              "caught_share": round(v["matched"] / v["marks"], 3) if v["marks"] else None}
                             for k, v in sorted(by_type.items())],
            "shifts": sorted(rows, key=lambda r: r["started_at"], reverse=True)[:50]}


# --- plate reading, camera by camera ---------------------------------------------------

@router.get("/results/plates", dependencies=[Depends(require(Permission.RESULTS_READ))])
async def plate_scores(db: DbSession, officer: CurrentOfficer, area: str | None = None) -> dict[str, Any]:
    """How often each camera's plate read matched what the officer typed without seeing it."""
    from app.services import plate_reading

    cams = (await db.execute(select(Camera).where(
        scope.visible(Camera.jurisdiction_path, officer.jurisdiction_path, area)))).scalars().all()
    rows = [await plate_reading.camera_score(db, c.id) for c in cams]
    rows = [r for r in rows if r["reads"]]
    return {"trust_after": plate_reading.TRUST_MIN, "trust_share": plate_reading.TRUST_SHARE,
            "blind_share": plate_reading.BLIND_SHARE, "cameras": sorted(rows, key=lambda r: -r["checked"])}


@router.get("/results/plate-dataset", dependencies=[Depends(require(Permission.INTEGRATION_WRITE))])
async def plate_dataset(db: DbSession, officer: CurrentOfficer):
    """Plate crops with officers' plates, to train a plate model on Indian plates. Audited."""
    from fastapi import Response

    from app.services import plate_reading

    data, n = await plate_reading.dataset(db)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="plates.dataset_downloaded",
                       record_type="dataset", record_id="plates", detail={"crops": n, "officer": officer.full_name})
    await db.commit()
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="plate-training-set.zip"', "Cache-Control": "no-store"})


@router.get("/results/repeat-offenders", dependencies=[Depends(require(Permission.CASE_DECIDE))])
async def repeat_offenders(db: DbSession, officer: CurrentOfficer, days: int = 90, at_least: int = 3,
                           area: str | None = None) -> dict[str, Any]:
    """Vehicles with several challans or warnings, in your area. Plates are personal data:
    only for officers who decide cases, and every look is audited."""
    from app.services import supervision

    days, at_least = max(7, min(days, 365)), max(2, min(at_least, 50))
    rows = await supervision.repeat_offenders(db, officer, days=days, at_least=at_least, area=area)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="repeat_offenders.viewed",
                       record_type="officer", record_id=str(officer.id),
                       detail={"days": days, "at_least": at_least, "area": area or officer.jurisdiction_path,
                               "vehicles": len(rows), "officer": officer.full_name})
    await db.commit()
    return {"days": days, "at_least": at_least, "vehicles": rows}


@router.get("/results/workload", dependencies=[Depends(require(Permission.RESULTS_READ))])
async def workload(db: DbSession, officer: CurrentOfficer, area: str | None = None) -> dict[str, Any]:
    """What is waiting and how fast it moves, by zone; per officer for supervisors."""
    from app.core.rbac import can
    from app.services import supervision

    return await supervision.workload(db, officer, area=area, per_officer=can(officer.role, Permission.OFFICER_READ))
