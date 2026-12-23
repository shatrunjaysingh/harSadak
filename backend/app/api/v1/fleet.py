"""Patrol vehicles, their cameras' streams, and the people on duty.

Two ways video arrives:
  * CCTV that already exists: the control room's video system re-broadcasts each camera
    (RTSP); the camera manager on a server inside their network reads it.
  * Our patrol vehicles (and body cameras): authorised by the state, sent each day to a
    random place from the plan; their footage is copied at the depot, and the crew's
    phone sends the vehicle's GPS, which every camera on it shares.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import CurrentOfficer, DbSession, ingest_service, require
from app.core import audit, crypto, scope
from app.core.rbac import Permission
from app.models import Camera, Jurisdiction, Officer, Shift, ShiftMark, Vehicle
from app.services import fleet, live

router = APIRouter(prefix="/fleet", tags=["fleet"])
READ = [Depends(require(Permission.PATROL_READ))]
WRITE = [Depends(require(Permission.CAMERA_WRITE))]
DUTY = [Depends(require(Permission.FIELD_DUTY))]
MOUNTS = ("front", "rear", "left", "right", "body")
REG = re.compile(r"^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{1,4}$")
MAX_SHIFT = timedelta(hours=14)


def _today() -> date:
    return (datetime.now(UTC) + fleet.IST).date()


def _audit(officer: Officer, action: str, rtype: str, rid: str, **detail: Any) -> dict[str, Any]:
    return {"actor_type": "officer", "actor_id": str(officer.id), "action": action, "record_type": rtype,
            "record_id": rid, "detail": {**detail, "officer": officer.full_name, "badge": officer.badge_no}}


# ---------------------------------------------------------------- vehicles

def vehicle_out(v: Vehicle, cams: list[Camera]) -> dict[str, Any]:
    return {"id": v.id, "registration": v.registration, "name": v.name, "jurisdiction_path": v.jurisdiction_path,
            "operator": v.operator, "authorisation_ref": v.authorisation_ref,
            "authorisation_expires": v.authorisation_expires.isoformat() if v.authorisation_expires else None,
            "authorisation": "police" if v.operator == "police" else
            fleet.approval_state(v.authorisation_expires, v.authorisation_ref),
            "active": v.active,
            "cameras": [{"id": c.id, "mount": c.mount, "name": c.name, **live.state(c),
                         "approval": fleet.approval_state(c.device_approval_expires, c.device_approval_ref)}
                        for c in cams]}


async def _vehicle(db: DbSession, officer: Officer, vid: str) -> Vehicle:
    v = await db.get(Vehicle, vid)
    if v is None or not scope.covers(officer.jurisdiction_path, v.jurisdiction_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such vehicle in your area.")
    return v


async def _cams(db: DbSession, vids: list[str]) -> dict[str, list[Camera]]:
    out: dict[str, list[Camera]] = {v: [] for v in vids}
    for c in (await db.execute(select(Camera).where(Camera.vehicle_id.in_(vids)).order_by(Camera.id))).scalars():
        out[c.vehicle_id].append(c)
    return out


@router.get("/vehicles", dependencies=READ)
async def vehicles(db: DbSession, officer: CurrentOfficer) -> list[dict[str, Any]]:
    rows = list((await db.execute(select(Vehicle).where(
        scope.visible(Vehicle.jurisdiction_path, officer.jurisdiction_path)).order_by(Vehicle.id))).scalars())
    cams = await _cams(db, [v.id for v in rows])
    return [vehicle_out(v, cams[v.id]) for v in rows]


class VehicleIn(BaseModel):
    id: str = Field(min_length=3, max_length=32)
    registration: str = Field(min_length=6, max_length=16)
    name: str = Field(min_length=2, max_length=120)
    jurisdiction_path: str
    operator: str = "own"
    authorisation_ref: str | None = Field(None, max_length=160)
    authorisation_expires: date | None = None


def _reg(text: str) -> str:
    r = re.sub(r"[\s-]", "", text).upper()
    if not REG.fullmatch(r):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That is not a registration number (e.g. JH05AB1234).")
    return r


@router.post("/vehicles", status_code=201, dependencies=WRITE)
async def add_vehicle(body: VehicleIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    vid = body.id.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{2,31}", vid):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Use capital letters, digits and dashes for the ID.")
    if body.operator not in ("own", "police"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Operator is own or police.")
    area = await db.get(Jurisdiction, body.jurisdiction_path)
    if area is None or area.level == "state" or not scope.covers(officer.jurisdiction_path, area.path):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a district or zone inside your area.")
    if await db.get(Vehicle, vid):
        raise HTTPException(status.HTTP_409_CONFLICT, "A vehicle with that ID exists.")
    v = Vehicle(id=vid, registration=_reg(body.registration), name=body.name.strip(), jurisdiction_path=area.path,
                operator=body.operator, authorisation_ref=(body.authorisation_ref or "").strip() or None,
                authorisation_expires=body.authorisation_expires, active=True)
    db.add(v)
    await audit.record(db, **_audit(officer, "vehicle.added", "vehicle", vid, vehicle=vid,
                                    registration=v.registration, operator=v.operator, area=area.path))
    await db.commit()
    return vehicle_out(v, [])


class VehiclePatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    authorisation_ref: str | None = Field(None, max_length=160)
    authorisation_expires: date | None = None
    active: bool | None = None


@router.patch("/vehicles/{vid}", dependencies=WRITE)
async def change_vehicle(vid: str, body: VehiclePatch, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    v = await _vehicle(db, officer, vid)
    changed = {k: x for k, x in body.model_dump(exclude_unset=True).items() if getattr(v, k) != x}
    for k, x in changed.items():
        setattr(v, k, x.strip() or None if isinstance(x, str) else x)
    await audit.record(db, **_audit(officer, "vehicle.changed", "vehicle", v.id, vehicle=v.id, fields=sorted(changed)))
    await db.commit()
    return vehicle_out(v, (await _cams(db, [v.id]))[v.id])


# ---------------------------------------------------------------- camera connection

class ConnectionIn(BaseModel):
    #: rtsp://user:pass@host:554/path, or an http(s) stream. Empty string removes it.
    stream: str | None = Field(None, max_length=500)
    ingest: str | None = None              # stream · depot
    enabled: bool | None = None
    vehicle_id: str | None = None          # "" detaches
    mount: str | None = None
    device_approval_ref: str | None = Field(None, max_length=128)
    device_approval_expires: date | None = None


def stream_hint(c: Camera) -> str | None:
    """Where the stream comes from, without the password: for the screens."""
    if not c.stream_encrypted:
        return None
    u = urlsplit(crypto.decrypt_json(c.stream_encrypted)["url"])
    return f"{u.scheme}://{u.hostname}{f':{u.port}' if u.port else ''}{u.path}"


def connection_out(c: Camera) -> dict[str, Any]:
    return {"id": c.id, "ingest": c.ingest, "enabled": c.enabled, "stream": stream_hint(c),
            "vehicle_id": c.vehicle_id, "mount": c.mount, "device_approval_ref": c.device_approval_ref,
            "device_approval_expires": c.device_approval_expires.isoformat() if c.device_approval_expires else None,
            "approval": fleet.approval_state(c.device_approval_expires, c.device_approval_ref)}


@router.get("/connections", dependencies=WRITE)
async def connections(db: DbSession, officer: CurrentOfficer) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Camera).where(scope.visible(Camera.jurisdiction_path, officer.jurisdiction_path))
                             .order_by(Camera.id))).scalars()
    return [connection_out(c) | {"name": c.name, "kind": c.kind, "jurisdiction_path": c.jurisdiction_path}
            for c in rows]


@router.put("/connections/{camera_id}", dependencies=WRITE)
async def connect(camera_id: str, body: ConnectionIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await db.get(Camera, camera_id)
    if c is None or not scope.covers(officer.jurisdiction_path, c.jurisdiction_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such camera in your area.")
    if c.kind == "citizen":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Citizen phones are not connected cameras.")
    fields = body.model_dump(exclude_unset=True)
    changed: list[str] = []
    if "stream" in fields:
        url = (body.stream or "").strip()
        if url:
            u = urlsplit(url)
            if u.scheme not in ("rtsp", "rtsps", "http", "https", "srt", "tcp") or not u.hostname:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    "Give the stream address, e.g. rtsp://user:password@10.0.0.5:554/stream1")
            c.stream_encrypted = crypto.encrypt_json({"url": url})
        else:
            c.stream_encrypted = None
        changed.append("stream")
    if body.ingest is not None:
        if body.ingest not in ("stream", "depot"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ingest is stream or depot.")
        c.ingest = body.ingest
        changed.append("ingest")
    if "vehicle_id" in fields:
        if body.vehicle_id:
            v = await _vehicle(db, officer, body.vehicle_id)
            if c.kind not in ("vehicle", "bodycam", "demo"):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Only vehicle cameras go on a vehicle.")
            c.vehicle_id = v.id
        else:
            c.vehicle_id = None
        changed.append("vehicle")
    if "mount" in fields:
        if body.mount and body.mount not in MOUNTS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Mount is one of {', '.join(MOUNTS)}.")
        c.mount = body.mount or None
        changed.append("mount")
    if "device_approval_ref" in fields:
        c.device_approval_ref = (body.device_approval_ref or "").strip() or None
        changed.append("device_approval_ref")
    if "device_approval_expires" in fields:
        c.device_approval_expires = body.device_approval_expires
        changed.append("device_approval_expires")
    if body.enabled is not None:
        if body.enabled and c.ingest == "stream" and not c.stream_encrypted:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give the stream address before switching it on.")
        c.enabled = body.enabled
        changed.append("enabled" if body.enabled else "disabled")
    # The address is never written to the log: only that it changed.
    await audit.record(db, **_audit(officer, "camera.connection_changed", "camera", c.id, camera=c.id, fields=changed))
    await db.commit()
    return connection_out(c)


@router.get("/manager/cameras", dependencies=[Depends(ingest_service)])
async def manager_cameras(db: DbSession) -> list[dict[str, Any]]:
    """For the camera manager inside the control room network: what to run. The one place a
    stream address leaves the database, and only to the ingest token holder."""
    rows = (await db.execute(select(Camera).where(Camera.enabled.is_(True)).order_by(Camera.id))).scalars().all()
    out = [{"id": c.id, "kind": c.kind, "ingest": c.ingest, "vehicle_id": c.vehicle_id, "lanes": c.lanes or [],
            "zones": c.zones or {},
            "stream": crypto.decrypt_json(c.stream_encrypted)["url"] if c.stream_encrypted else None} for c in rows]
    await audit.record(db, actor_type="service", actor_id="vision", action="camera.manager_read",
                       record_type="camera", record_id="*", detail={"cameras": [c.id for c in rows]})
    await db.commit()
    return out


# ---------------------------------------------------------------- shifts

def shift_out(s: Shift, marks: int, v: Vehicle | None) -> dict[str, Any]:
    return {"id": str(s.id), "vehicle": {"id": v.id, "registration": v.registration, "name": v.name} if v else None,
            "bodycam_id": s.bodycam_id, "jurisdiction_path": s.jurisdiction_path, "assignment": s.assignment,
            "started_at": s.started_at.isoformat(), "ended_at": s.ended_at.isoformat() if s.ended_at else None,
            "phone_clock_offset_ms": s.phone_clock_offset_ms, "marks": marks}


async def _open_shift(db: DbSession, officer: Officer) -> Shift | None:
    s = (await db.execute(select(Shift).where(Shift.officer_id == officer.id, Shift.ended_at.is_(None))
                          .order_by(Shift.started_at.desc()))).scalars().first()
    if s and datetime.now(UTC) - s.started_at > MAX_SHIFT:  # forgotten: close it where it should have ended
        s.ended_at = s.started_at + MAX_SHIFT
        await db.commit()
        return None
    return s


async def _marks(db: DbSession, sid: uuid.UUID) -> int:
    return (await db.execute(select(func.count()).select_from(ShiftMark).where(ShiftMark.shift_id == sid))).scalar_one()


@router.get("/duty/vehicles", dependencies=DUTY)
async def duty_vehicles(db: DbSession, officer: CurrentOfficer) -> list[dict[str, Any]]:
    """Vehicles a crew member can take out: active ones in their area. No plan here."""
    rows = (await db.execute(select(Vehicle).where(Vehicle.active.is_(True)).order_by(Vehicle.id))).scalars()
    return [{"id": v.id, "registration": v.registration, "name": v.name} for v in rows if _crew_may_take(officer, v)]


def _crew_may_take(officer: Officer, v: Vehicle) -> bool:
    """A vehicle of the crew's own area, or of the district their zone is in."""
    return scope.covers(officer.jurisdiction_path, v.jurisdiction_path) or scope.covers(v.jurisdiction_path,
                                                                                         officer.jurisdiction_path)


@router.get("/duty", dependencies=DUTY)
async def my_duty(db: DbSession, officer: CurrentOfficer) -> dict[str, Any] | None:
    s = await _open_shift(db, officer)
    if s is None:
        return None
    return shift_out(s, await _marks(db, s.id), await db.get(Vehicle, s.vehicle_id) if s.vehicle_id else None)


class StartIn(BaseModel):
    vehicle_id: str | None = None
    bodycam_id: str | None = Field(None, max_length=64)
    #: The phone's clock against the server's (phone − server), measured by the app.
    clock_offset_ms: float | None = None


@router.post("/duty/start", dependencies=DUTY)
async def start_duty(body: StartIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    if await _open_shift(db, officer):
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already on duty. End that shift first.")
    v = await db.get(Vehicle, body.vehicle_id) if body.vehicle_id else None
    if body.vehicle_id and (v is None or not _crew_may_take(officer, v)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such vehicle in your area.")
    if v is not None and not v.active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That vehicle is not in service.")
    if v is None and not (body.bodycam_id or "").strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a vehicle, or give your body camera's number.")
    bodycam = None
    if (body.bodycam_id or "").strip():
        bodycam = await db.get(Camera, body.bodycam_id.strip().upper())
        if bodycam is None or bodycam.kind != "bodycam" or not (
                scope.covers(officer.jurisdiction_path, bodycam.jurisdiction_path)
                or scope.covers(bodycam.jurisdiction_path, officer.jurisdiction_path)):
            raise HTTPException(status.HTTP_404_NOT_FOUND,
                                "No body camera with that number in your area. Check the number on its label.")
        worn = (await db.execute(select(Shift).where(Shift.bodycam_id == bodycam.id, Shift.ended_at.is_(None),
                                                     Shift.started_at > datetime.now(UTC) - MAX_SHIFT))).scalars().first()
        if worn:
            raise HTTPException(status.HTTP_409_CONFLICT, "Someone else is on duty with that body camera.")
    if v is not None:
        busy = (await db.execute(select(Shift).where(Shift.vehicle_id == v.id, Shift.ended_at.is_(None),
                                                     Shift.started_at > datetime.now(UTC) - MAX_SHIFT))).scalars().first()
        if busy:
            raise HTTPException(status.HTTP_409_CONFLICT, "Someone is already on duty with that vehicle.")
    # Only this vehicle's line of today's secret plan: the crew learns where to go, not where the others go.
    plan = await fleet.assignment(db, v, _today()) if v else None
    s = Shift(id=uuid.uuid4(), officer_id=officer.id, vehicle_id=v.id if v else None,
              jurisdiction_path=v.jurisdiction_path if v else officer.jurisdiction_path, assignment=plan,
              started_at=datetime.now(UTC), phone_clock_offset_ms=body.clock_offset_ms,
              bodycam_id=bodycam.id if bodycam else None)
    db.add(s)
    await audit.record(db, **_audit(officer, "duty.started", "shift", str(s.id), vehicle=v.id if v else None,
                                    bodycam=s.bodycam_id, phone_clock_offset_ms=body.clock_offset_ms,
                                    assigned_site=(plan or {}).get("site")))
    await db.commit()
    return shift_out(s, 0, v)


class MarkIn(BaseModel):
    at: datetime
    violation: str
    lat: float | None = None
    lon: float | None = None
    note: str | None = Field(None, max_length=200)


@router.post("/duty/marks", dependencies=DUTY)
async def mark(body: MarkIn, db: DbSession, officer: CurrentOfficer) -> dict[str, int]:
    s = await _open_shift(db, officer)
    if s is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "You are not on duty.")
    if body.violation not in fleet.VIOLATIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown violation.")
    if body.at.tzinfo is None or not (s.started_at - timedelta(minutes=1) <= body.at <= datetime.now(UTC) + timedelta(minutes=1)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That time is outside your shift.")
    db.add(ShiftMark(shift_id=s.id, at=body.at, violation=body.violation, lat=body.lat, lon=body.lon,
                     note=(body.note or "").strip() or None))
    await db.commit()
    return {"marks": await _marks(db, s.id)}


class GpsIn(BaseModel):
    fixes: list[dict[str, Any]] = Field(max_length=600)


@router.post("/duty/gps", dependencies=DUTY)
async def duty_gps(body: GpsIn, db: DbSession, officer: CurrentOfficer) -> dict[str, int]:
    """The duty phone's GPS: for the vehicle, so all its cameras share it; or, on foot,
    for the body camera the officer is wearing."""
    s = await _open_shift(db, officer)
    if s is None or (s.vehicle_id is None and s.bodycam_id is None):
        raise HTTPException(status.HTTP_409_CONFLICT, "Start a shift with a vehicle or a body camera first.")
    if s.vehicle_id:
        v = await db.get(Vehicle, s.vehicle_id)
        return {"stored": await live.store_fixes(db, None, body.fixes, f"officer:{officer.id}", vehicle=v)}
    cam = await db.get(Camera, s.bodycam_id)
    return {"stored": await live.store_fixes(db, cam, body.fixes, f"officer:{officer.id}")}


@router.get("/duty/time-code", dependencies=DUTY)
async def time_code(db: DbSession, officer: CurrentOfficer) -> Response:
    """The signed time code the body camera or dashcam films to check its clock (PNG)."""
    from app.services import clock_code

    if await _open_shift(db, officer) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Start your shift first.")
    return Response(clock_code.png(clock_code.make()), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/duty/end", dependencies=DUTY)
async def end_duty(db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    s = await _open_shift(db, officer)
    if s is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "You are not on duty.")
    s.ended_at = datetime.now(UTC)
    n = await _marks(db, s.id)
    await audit.record(db, **_audit(officer, "duty.ended", "shift", str(s.id), marks=n))
    await db.commit()
    return shift_out(s, n, await db.get(Vehicle, s.vehicle_id) if s.vehicle_id else None)


@router.get("/shifts", dependencies=READ)
async def shifts(db: DbSession, officer: CurrentOfficer, day: date | None = None) -> list[dict[str, Any]]:
    """Supervisors: who was on duty, where they were sent, what they marked, and how many
    cases the cameras found in the same hours (how well the cameras see what people see)."""
    day = day or _today()
    start = datetime(day.year, day.month, day.day, tzinfo=UTC) - fleet.IST
    rows = list((await db.execute(select(Shift).where(
        scope.visible(Shift.jurisdiction_path, officer.jurisdiction_path),
        Shift.started_at >= start, Shift.started_at < start + timedelta(days=1)).order_by(Shift.started_at))).scalars())
    people = {o.id: o for o in (await db.execute(select(Officer).where(
        Officer.id.in_([s.officer_id for s in rows])))).scalars()}
    out = []
    for s in rows:
        o = people.get(s.officer_id)
        out.append(shift_out(s, await _marks(db, s.id), await db.get(Vehicle, s.vehicle_id) if s.vehicle_id else None)
                   | {"officer": o.full_name if o else None, "badge": o.badge_no if o else None})
    return out

