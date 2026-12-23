"""The public dashboard: monthly counts by district and offence, for anyone to see.

What is published: counts only. Violations found, how many officers rejected, challans
issued, cancelled on appeal, paid (as NIC reports it) and the money collected. Never a
plate, a place finer than a district, a camera, an officer or a person. Off until a
state-level administrator turns it on. Demo challans are never counted as real ones.
"""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.offences import OFFENCES
from app.models import Appeal, Case, Challan, CitizenReport, Jurisdiction, Officer

KEY = "public_dashboard"
DEFAULT = {"on": False, "note": ""}
MONTHS = 12
CACHE_S = 600
IST = "Asia/Kolkata"
_cache: dict[str, Any] = {}

FIELDS = ("found", "rejected", "challans", "cancelled", "paid", "fines_inr", "paid_inr", "appeals",
          "appeals_cancelled", "citizen_reports")


async def rules(db: AsyncSession) -> dict[str, Any]:
    from app.services import workflow

    return {**DEFAULT, **(await workflow.policy(db, KEY, DEFAULT) or {})}


async def set_rules(db: AsyncSession, officer: Officer, *, on: bool, note: str) -> dict[str, Any]:
    from app.services import workflow

    if "/" in officer.jurisdiction_path:
        raise PermissionError("Only a state-level administrator can publish the dashboard.")
    await workflow.set_policy(db, officer, KEY, {"on": on, "note": note.strip()[:300]})
    _cache.clear()
    return await rules(db)


def _month(col):
    return func.to_char(func.timezone(IST, col), "YYYY-MM")


def _district(path: str) -> str:
    return "/".join(path.split("/")[:2])


async def build(db: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    since = (now - timedelta(days=31 * MONTHS)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    real = Challan.demo.is_(settings.demo_mode)  # in a demo install everything is demo; else demo is left out
    rows: dict[tuple[str, str, str], dict[str, int]] = defaultdict(lambda: dict.fromkeys(FIELDS, 0))

    def add(month, path, offence, field, n):
        rows[(month, _district(path), offence)][field] += int(n or 0)

    m = _month(Case.observed_at)
    found = (await db.execute(
        select(m, Case.jurisdiction_path, Case.violation, Case.status, func.count())
        .where(Case.observed_at >= since, Case.status.notin_(("ai_cleared", "ai_pending")))
        .group_by(m, Case.jurisdiction_path, Case.violation, Case.status))).all()
    for mo, path, v, st, n in found:
        add(mo, path, v, "found", n)
        if st == "rejected":
            add(mo, path, v, "rejected", n)

    m = _month(Challan.issued_at)
    ch = (await db.execute(
        select(m, Case.jurisdiction_path, Case.violation, Challan.status,
               func.count(), func.sum(Challan.fine_inr), func.count(Challan.paid_at), func.sum(Challan.paid_inr))
        .join(Case, Case.id == Challan.case_id).where(Challan.issued_at >= since, real)
        .group_by(m, Case.jurisdiction_path, Case.violation, Challan.status))).all()
    for mo, path, v, st, n, fines, paid, paid_inr in ch:
        add(mo, path, v, "challans", n)
        add(mo, path, v, "fines_inr", fines)
        add(mo, path, v, "paid", paid)
        add(mo, path, v, "paid_inr", paid_inr)
        if st == "cancelled":
            add(mo, path, v, "cancelled", n)

    m = _month(Appeal.created_at)
    ap = (await db.execute(
        select(m, Case.jurisdiction_path, Case.violation, Appeal.status, func.count())
        .join(Challan, Challan.id == Appeal.challan_id).join(Case, Case.id == Challan.case_id)
        .where(Appeal.created_at >= since, real)
        .group_by(m, Case.jurisdiction_path, Case.violation, Appeal.status))).all()
    for mo, path, v, st, n in ap:
        add(mo, path, v, "appeals", n)
        if st == "cancelled":
            add(mo, path, v, "appeals_cancelled", n)

    m = _month(CitizenReport.created_at)
    rep = (await db.execute(
        select(m, CitizenReport.jurisdiction_path, CitizenReport.violation, func.count())
        .where(CitizenReport.created_at >= since)
        .group_by(m, CitizenReport.jurisdiction_path, CitizenReport.violation))).all()
    for mo, path, v, n in rep:
        add(mo, path, v, "citizen_reports", n)

    names = {j.path: j.name for j in (await db.execute(
        select(Jurisdiction).where(Jurisdiction.level.in_(("state", "district"))))).scalars()}
    state = next((p for p, _ in sorted(names.items()) if "/" not in p), "")
    return {
        "published": True,
        "state": names.get(state, state),
        "as_of": now.isoformat(),
        "demo": settings.demo_mode,
        "districts": {p: n for p, n in names.items() if "/" in p},
        "offences": {k: {"label": o.label, "label_hi": o.label_hi, "section": o.section} for k, o in OFFENCES.items()},
        "rows": [{"month": mo, "district": d, "offence": v, **c}
                 for (mo, d, v), c in sorted(rows.items()) if d in names or not names],
    }


async def public(db: AsyncSession) -> dict[str, Any]:
    r = await rules(db)
    if not r["on"]:
        return {"published": False}
    hit = _cache.get("v")
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    out = {**await build(db), "note": r["note"]}
    _cache["v"] = (time.monotonic(), out)
    return out


def reset_for_tests() -> None:
    _cache.clear()
