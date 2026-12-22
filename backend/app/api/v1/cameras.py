"""The camera register: every device, where it is, and who surveyed it.

GET  /cameras                    devices in your area, with their location status
POST /cameras                    register a device (camera:write)
PATCH /cameras/{id}              name, place, kind, Rule 167A approval (camera:write)
PUT  /cameras/{id}/location      the surveyed position, taken at the camera (camera:write)

A position is recorded with who surveyed it and when, in the audit log with the old
and the new value. Cases keep the position they were recorded with.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import CurrentOfficer, DbSession, require
from app.core import audit, scope
from app.core.rbac import Permission
from app.models import Camera, Detection, Jurisdiction, Officer
from app.services import live, location

router = APIRouter(prefix="/cameras", tags=["cameras"], dependencies=[Depends(require(Permission.CASE_READ))])
WRITE = [Depends(require(Permission.CAMERA_WRITE))]
KINDS = ("fixed", "cctv", "vehicle", "bodycam", "drone", "toll", "demo")


def out(c: Camera, surveyor: str | None, cases: int) -> dict[str, Any]:
    mobile = c.kind in location.MOBILE
    return {"id": c.id, "name": c.name, "place": c.place, "kind": c.kind, "mobile": mobile,
            "jurisdiction_path": c.jurisdiction_path, "device_approval_ref": c.device_approval_ref,
            "lat": c.lat, "lon": c.lon, "road": c.road, "heading_deg": c.heading_deg,
            "accuracy_m": c.location_accuracy_m, "note": c.location_note,
            "surveyed_at": c.surveyed_at.isoformat() if c.surveyed_at else None, "surveyed_by": surveyor,
            "location_status": "per_frame_gps" if mobile else "surveyed" if c.surveyed_at else "not_surveyed",
            "frames": cases}


async def _get(db: DbSession, officer: Officer, camera_id: str) -> Camera:
    c = await db.get(Camera, camera_id)
    if c is None or not scope.covers(officer.jurisdiction_path, c.jurisdiction_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such camera in your area.")
    return c


@router.get("/health")
async def health(db: DbSession, officer: CurrentOfficer) -> list[dict[str, Any]]:
    """Is each camera in your area working: reporting, keeping up, clock right, GPS live."""
    rows = (await db.execute(select(Camera).where(scope.visible(Camera.jurisdiction_path, officer.jurisdiction_path))
                             .order_by(Camera.jurisdiction_path, Camera.id))).scalars().all()
    out_ = []
    for c in rows:
        h = c.health or {}
        out_.append({"id": c.id, "name": c.name, "place": c.place, "kind": c.kind, "mobile": c.kind in location.MOBILE,
                     "jurisdiction_path": c.jurisdiction_path, **live.state(c),
                     "last_seen_at": c.last_seen_at.isoformat() if c.last_seen_at else None,
                     "last_frame_at": h.get("last_frame_at"), "backlog_s": h.get("backlog_s"),
                     "pending_files": h.get("pending_files"), "clock_offset_ms": (h.get("clock") or {}).get("offset_ms"),
                     "ntp_server": (h.get("clock") or {}).get("ntp_server"), "gps_last_at": h.get("gps_last_at"),
                     "errors": h.get("errors") or [], "software": h.get("software"), "silent_since": h.get("silent_since")})
    return out_


class FixesIn(BaseModel):
    fixes: list[dict[str, Any]] = Field(max_length=600)


@router.post("/{camera_id}/gps")
async def send_gps(camera_id: str, body: FixesIn, db: DbSession, officer: CurrentOfficer) -> dict[str, int]:
    """From the phone in a patrol vehicle, while its camera records (the /gps page)."""
    c = await _get(db, officer, camera_id)
    try:
        return {"stored": await live.store_fixes(db, c, body.fixes, f"officer:{officer.id}")}
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


@router.get("")
async def list_cameras(db: DbSession, officer: CurrentOfficer) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Camera).where(scope.visible(Camera.jurisdiction_path, officer.jurisdiction_path))
                             .order_by(Camera.jurisdiction_path, Camera.id))).scalars().all()
    counts = dict((await db.execute(select(Detection.camera_id, func.count()).group_by(Detection.camera_id))).all())
    names = {o.id: o.full_name for o in (await db.execute(
        select(Officer).where(Officer.id.in_([c.surveyed_by_id for c in rows if c.surveyed_by_id])))).scalars()}
    return [out(c, names.get(c.surveyed_by_id), counts.get(c.id, 0)) for c in rows]


class CameraIn(BaseModel):
    id: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=2, max_length=128)
    place: str = Field(min_length=2, max_length=256)
    kind: str
    jurisdiction_path: str
    device_approval_ref: str | None = Field(None, max_length=128)


@router.post("", status_code=201, dependencies=WRITE)
async def create(body: CameraIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    cid = body.id.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{2,63}", cid):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Use capital letters, digits and dashes for the ID.")
    if body.kind not in KINDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown kind of device.")
    area = await db.get(Jurisdiction, body.jurisdiction_path)
    if area is None or area.level != "zone" or not scope.covers(officer.jurisdiction_path, area.path):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a zone inside your area.")
    if await db.get(Camera, cid):
        raise HTTPException(status.HTTP_409_CONFLICT, "A camera with that ID exists.")
    c = Camera(id=cid, name=body.name.strip(), place=body.place.strip(), kind=body.kind,
               jurisdiction_path=area.path, device_approval_ref=(body.device_approval_ref or "").strip() or None, lanes=[])
    db.add(c)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="camera.created",
                       record_type="camera", record_id=cid,
                       detail={"camera": cid, "kind": body.kind, "area": area.path, "officer": officer.full_name})
    await db.commit()
    return out(c, None, 0)


class CameraPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=128)
    place: str | None = Field(None, min_length=2, max_length=256)
    device_approval_ref: str | None = Field(None, max_length=128)


@router.patch("/{camera_id}", dependencies=WRITE)
async def update(camera_id: str, body: CameraPatch, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await _get(db, officer, camera_id)
    changed = {k: v for k, v in body.model_dump(exclude_none=True).items() if getattr(c, k) != v}
    for k, v in changed.items():
        setattr(c, k, v.strip() if isinstance(v, str) else v)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="camera.updated",
                       record_type="camera", record_id=c.id,
                       detail={"camera": c.id, "fields": sorted(changed), "officer": officer.full_name})
    await db.commit()
    return out(c, None, 0)


class LocationIn(BaseModel):
    lat: float
    lon: float
    accuracy_m: float = Field(gt=0, le=50)
    heading_deg: float | None = Field(None, ge=0, lt=360)
    road: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=300)


@router.put("/{camera_id}/location", dependencies=WRITE)
async def survey(camera_id: str, body: LocationIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await _get(db, officer, camera_id)
    if c.kind in location.MOBILE:
        raise HTTPException(status.HTTP_409_CONFLICT, "A mobile camera has no fixed position: each frame carries its GPS.")
    if not location.valid_point(body.lat, body.lon):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That is not a valid position.")
    if body.accuracy_m > 15:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Survey to 15 m or better: stand at the camera, wait for the GPS to settle, try again.")
    old = {"lat": c.lat, "lon": c.lon, "accuracy_m": c.location_accuracy_m}
    c.lat, c.lon = round(body.lat, 6), round(body.lon, 6)
    c.location_accuracy_m, c.heading_deg = round(body.accuracy_m, 1), body.heading_deg
    c.road, c.location_note = (body.road or "").strip() or None, (body.note or "").strip() or None
    c.surveyed_at, c.surveyed_by_id = datetime.now(UTC), officer.id
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="camera.surveyed",
                       record_type="camera", record_id=c.id,
                       detail={"camera": c.id, "old": old, "new": {"lat": c.lat, "lon": c.lon,
                               "accuracy_m": c.location_accuracy_m}, "officer": officer.full_name,
                               "badge": officer.badge_no})
    await db.commit()
    return out(c, officer.full_name, 0)
