"""Patrol vehicles and the people on duty: device approvals, the day's assignment,
shifts and what officers mark as they see it.

Rule 167A: an enforcement device needs an approval certificate, renewed every year, and
a dashboard camera counts only on a police vehicle or a vehicle the state has
authorised. So a frame taken after either has lapsed cannot become a challan.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Camera, PatrolSite, Shift, Vehicle
from app.services import patrol

IST = timedelta(hours=5, minutes=30)
VIOLATIONS = ("no_helmet", "triple_riding", "wrong_side", "red_light", "no_seatbelt", "phone_use", "no_parking", "other")


def _ist_day(at: datetime) -> date:
    return (at.astimezone(UTC) + IST).date()


async def shift_for(db: AsyncSession, camera: Camera, at: datetime) -> Shift | None:
    """The duty shift a body camera or a patrol vehicle's camera was recorded on."""
    if camera.kind == "bodycam":
        who = Shift.bodycam_id == camera.id
    elif camera.vehicle_id:
        who = Shift.vehicle_id == camera.vehicle_id
    else:
        return None
    slack = timedelta(minutes=2)
    return (await db.execute(
        select(Shift).where(who, Shift.started_at <= at + slack,
                            (Shift.ended_at.is_(None)) | (Shift.ended_at >= at - slack))
        .order_by(Shift.started_at.desc()).limit(1))).scalar_one_or_none()


async def device_problem(db: AsyncSession, camera: Camera, observed_at: datetime) -> str | None:
    """Why a frame from this device cannot become a challan, or None."""
    day = _ist_day(observed_at)
    if camera.kind == "bodycam" and await shift_for(db, camera, observed_at) is None:
        return ("No duty shift was open for this body camera when it recorded this, so nobody can say who wore it. "
                "Officers start a shift with the body camera's number on the On duty page.")
    if camera.kind == "citizen":
        from app.services import citizen_challans

        r = await citizen_challans.rules(db)
        if not (r["on"] and r["notification_ref"]):
            return "Challans from citizen reports are not turned on for this state: warnings only."
        return None
    if camera.device_approval_expires and day > camera.device_approval_expires:
        return (f"The camera's Rule 167A approval ran out on {camera.device_approval_expires:%d %b %Y}, "
                "before this was recorded.")
    if not settings.demo_mode and camera.kind != "demo" and not camera.device_approval_ref:
        return "The camera has no Rule 167A approval recorded."
    if camera.vehicle_id:
        v = await db.get(Vehicle, camera.vehicle_id)
        if v and v.operator != "police":
            if not v.authorisation_ref and not settings.demo_mode:
                return f"Vehicle {v.registration} has no state authorisation recorded for enforcement cameras."
            if v.authorisation_expires and day > v.authorisation_expires:
                return (f"The state's authorisation for vehicle {v.registration} ran out on "
                        f"{v.authorisation_expires:%d %b %Y}.")
    return None


def approval_state(expires: date | None, ref: str | None, today: date | None = None) -> str:
    """For the screens: ok · expiring (within 30 days) · expired · missing."""
    today = today or date.today()
    if not ref:
        return "missing"
    if expires is None:
        return "ok"
    if expires < today:
        return "expired"
    return "expiring" if (expires - today).days <= 30 else "ok"


async def assignment(db: AsyncSession, vehicle: Vehicle, day: date) -> dict[str, Any] | None:
    """This vehicle's place in the day's secret random plan for its home area: the active
    vehicles of the area are the plan's teams, in a fixed order."""
    vehicles = list((await db.execute(select(Vehicle).where(
        Vehicle.jurisdiction_path == vehicle.jurisdiction_path, Vehicle.active.is_(True)).order_by(Vehicle.id))).scalars())
    if vehicle not in vehicles:
        return None
    sites = list((await db.execute(select(PatrolSite).where(
        PatrolSite.jurisdiction_path.startswith(vehicle.jurisdiction_path)).order_by(PatrolSite.name))).scalars())
    rows = patrol.plan(sites, day, vehicle.jurisdiction_path, len(vehicles))
    if not rows:
        return None
    row = rows[vehicles.index(vehicle)]
    return {k: (str(v) if k == "site_id" else v) for k, v in row.items() if k != "team"} | {"day": day.isoformat()}
