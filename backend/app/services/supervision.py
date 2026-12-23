"""For supervisors: vehicles that keep breaking the rules, and how the queue is moving.

Repeat offenders: plates with several challans or warnings in a period, within the
officer's area. A plate is personal data, so the list is only for officers who decide
cases, every look is in the audit log, and cases whose personal data has been removed
(retention) are not in it. Offences that carry licence disqualification (no helmet,
triple riding: Sections 194C/194D) are counted apart: an officer may refer the
vehicle's driver to the licensing authority. Nothing is referred automatically.

Workload: per zone, what is waiting and for how long, how fast cases are decided,
and (for supervisors) per officer: how many they decided and how many of their
challans were cancelled on appeal.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import scope
from app.models import Appeal, Case, Challan, CitizenReport, Officer, OfficerDecision, Warning

DISQUALIFYING = ("no_helmet", "triple_riding")
WAITING = ("needs_plate", "ready_for_review", "more_evidence", "ai_pending")


async def repeat_offenders(db: AsyncSession, officer: Officer, *, days: int = 90, at_least: int = 3,
                           area: str | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=days)
    where = scope.visible(Case.jurisdiction_path, officer.jurisdiction_path, area)
    rows: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "challans": 0, "warnings": 0, "unpaid": 0, "disqualifying": 0, "by_offence": defaultdict(int),
        "cases": [], "first": None, "last": None})

    def note(plate, at, offence, case_no, case_id):
        r = rows[plate]
        r["by_offence"][offence] += 1
        r["first"] = min(filter(None, (r["first"], at)))
        r["last"] = max(filter(None, (r["last"], at)))
        if case_id and len(r["cases"]) < 20:
            r["cases"].append({"id": str(case_id), "number": case_no, "offence": offence, "at": at.isoformat()})
        if offence in DISQUALIFYING:
            r["disqualifying"] += 1

    for case, ch in (await db.execute(
            select(Case, Challan).join(Challan, Challan.case_id == Case.id)
            .where(where, Case.plate.is_not(None), Case.purged_at.is_(None), Challan.status != "cancelled",
                   Challan.issued_at >= since))).all():
        rows[case.plate]["challans"] += 1
        rows[case.plate]["unpaid"] += ch.paid_at is None
        note(case.plate, case.observed_at, case.violation, case.number, case.id)
    for w, case in (await db.execute(
            select(Warning, Case).join(Case, Case.id == Warning.case_id)
            .where(where, Case.plate.is_not(None), Case.purged_at.is_(None), Warning.issued_at >= since))).all():
        rows[case.plate]["warnings"] += 1
        note(case.plate, case.observed_at, case.violation, case.number, case.id)
    rwhere = scope.visible(CitizenReport.jurisdiction_path, officer.jurisdiction_path, area)
    for w, rep in (await db.execute(
            select(Warning, CitizenReport).join(CitizenReport, CitizenReport.id == Warning.report_id)
            .where(rwhere, CitizenReport.plate.is_not(None), CitizenReport.purged_at.is_(None),
                   Warning.issued_at >= since))).all():
        rows[rep.plate]["warnings"] += 1
        note(rep.plate, rep.observed_at, rep.violation, None, None)

    out = []
    for plate, r in rows.items():
        total = r["challans"] + r["warnings"]
        if total < at_least:
            continue
        out.append({"plate": plate, "total": total, "challans": r["challans"], "warnings": r["warnings"],
                    "unpaid": r["unpaid"], "disqualifying": r["disqualifying"], "by_offence": dict(r["by_offence"]),
                    "first": r["first"].isoformat(), "last": r["last"].isoformat(),
                    "cases": sorted(r["cases"], key=lambda c: c["at"], reverse=True)})
    return sorted(out, key=lambda x: (-x["total"], -x["disqualifying"], x["plate"]))


def _hours(xs: list[float]) -> float | None:
    return round(median(xs) / 3600, 1) if xs else None


async def workload(db: AsyncSession, officer: Officer, *, area: str | None = None, per_officer: bool = False,
                   now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    where = scope.visible(Case.jurisdiction_path, officer.jurisdiction_path, area)
    zones: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "waiting": dict.fromkeys(WAITING, 0), "oldest_waiting": None, "decided_7d": 0, "decide_hours": [],
        "reports_waiting": 0, "appeals_open": 0, "oldest_appeal": None})

    for path, st, n, oldest in (await db.execute(
            select(Case.jurisdiction_path, Case.status, func.count(), func.min(Case.created_at))
            .where(where, Case.status.in_(WAITING)).group_by(Case.jurisdiction_path, Case.status))).all():
        z = zones[path]
        z["waiting"][st] = n
        if st != "ai_pending":
            z["oldest_waiting"] = min(filter(None, (z["oldest_waiting"], oldest)))

    first = (select(OfficerDecision.case_id, func.min(OfficerDecision.decided_at).label("at"))
             .group_by(OfficerDecision.case_id).subquery())
    officers: dict[str, dict[str, Any]] = defaultdict(lambda: {"decided_7d": 0, "decided_30d": 0, "approved": 0,
                                                               "rejected": 0, "hours": [], "cancelled_on_appeal": 0})
    for path, created, at in (await db.execute(
            select(Case.jurisdiction_path, Case.created_at, first.c.at).join(first, first.c.case_id == Case.id)
            .where(where, first.c.at >= now - timedelta(days=30)))).all():
        z = zones[path]
        z["decide_hours"].append((at - created).total_seconds())
        if at >= now - timedelta(days=7):
            z["decided_7d"] += 1

    rwhere = scope.visible(CitizenReport.jurisdiction_path, officer.jurisdiction_path, area)
    for path, n in (await db.execute(select(CitizenReport.jurisdiction_path, func.count())
                                     .where(rwhere, CitizenReport.status == "submitted")
                                     .group_by(CitizenReport.jurisdiction_path))).all():
        zones[path]["reports_waiting"] = n
    for path, n, oldest in (await db.execute(
            select(Case.jurisdiction_path, func.count(), func.min(Appeal.created_at))
            .join(Challan, Challan.case_id == Case.id).join(Appeal, Appeal.challan_id == Challan.id)
            .where(where, Appeal.status == "open").group_by(Case.jurisdiction_path))).all():
        zones[path]["appeals_open"], zones[path]["oldest_appeal"] = n, oldest

    def age(at):
        return round((now - at).total_seconds() / 3600, 1) if at else None

    out_zones = [{"area": p, "waiting": z["waiting"], "waiting_total": sum(v for k, v in z["waiting"].items() if k != "ai_pending"),
                  "oldest_waiting_hours": age(z["oldest_waiting"]), "decided_7d": z["decided_7d"],
                  "median_hours_to_decide": _hours(z["decide_hours"]), "reports_waiting": z["reports_waiting"],
                  "appeals_open": z["appeals_open"], "oldest_appeal_hours": age(z["oldest_appeal"])}
                 for p, z in sorted(zones.items())]
    result: dict[str, Any] = {"zones": out_zones}

    if per_officer:
        for d, case in (await db.execute(
                select(OfficerDecision, Case).join(Case, Case.id == OfficerDecision.case_id)
                .where(where, OfficerDecision.decided_at >= now - timedelta(days=30)))).all():
            o = officers[str(d.officer_id)]
            o["decided_30d"] += 1
            o["decided_7d"] += d.decided_at >= now - timedelta(days=7)
            o["approved"] += d.decision == "approve"
            o["rejected"] += d.decision == "reject"
            o["hours"].append((d.decided_at - case.created_at).total_seconds())
        for issued_by, n in (await db.execute(
                select(Challan.issued_by, func.count()).join(Case, Case.id == Challan.case_id)
                .where(where, Challan.status == "cancelled", Challan.issued_at >= now - timedelta(days=90))
                .group_by(Challan.issued_by))).all():
            officers[str(issued_by)]["cancelled_on_appeal"] = n
        people = {str(o.id): o for o in (await db.execute(select(Officer).where(
            Officer.id.in_([uuid.UUID(k) for k in officers])))).scalars()} if officers else {}
        result["officers"] = sorted(
            [{"name": people[k].full_name if k in people else "?", "badge": people[k].badge_no if k in people else "",
              "area": people[k].jurisdiction_path if k in people else "", "decided_7d": v["decided_7d"],
              "decided_30d": v["decided_30d"], "approved": v["approved"], "rejected": v["rejected"],
              "median_hours_to_decide": _hours(v["hours"]), "cancelled_on_appeal_90d": v["cancelled_on_appeal"]}
             for k, v in officers.items()], key=lambda x: -x["decided_30d"])
    return result
