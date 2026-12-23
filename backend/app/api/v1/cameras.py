"""The camera register: every device, where it is, and who surveyed it.

GET  /cameras                    devices in your area, with their location status
POST /cameras                    register a device (camera:write)
PATCH /cameras/{id}              name, place, kind, Rule 167A approval (camera:write)
PUT  /cameras/{id}/location      the surveyed position, taken at the camera (camera:write)
GET  /cameras/{id}/snapshot      the latest still, faces blurred (to draw lanes on)
POST /cameras/{id}/snapshot      upload a still instead, e.g. a photo from the camera's own screen (camera:write)
PUT  /cameras/{id}/lanes         the lanes and the direction traffic may move in each (camera:write)
PUT  /cameras/{id}/zones         junction markings: stop line, signal lamp, no-parking zones (camera:write)

A position is recorded with who surveyed it and when, in the audit log with the old
and the new value. Cases keep the position they were recorded with.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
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
            "frames": cases, "lanes": c.lanes or [],
            "lanes_at": c.lanes_at.isoformat() if c.lanes_at else None, "zones": c.zones or {},
            "snapshot_at": c.snapshot_at.isoformat() if c.snapshot_at else None, "snapshot_source": c.snapshot_source}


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


# --- the picture and its lanes ----------------------------------------------------------

def snapshot_path(camera_id: str):
    from app.config import settings

    return settings.snapshot_dir / f"{camera_id}.jpg"


def save_snapshot(c: Camera, jpeg: bytes, source: str) -> None:
    import os

    path = snapshot_path(c.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(jpeg)
    os.replace(tmp, path)
    c.snapshot_at, c.snapshot_source = datetime.now(UTC), source


@router.get("/{camera_id}/snapshot")
async def snapshot(camera_id: str, db: DbSession, officer: CurrentOfficer) -> Response:
    c = await _get(db, officer, camera_id)
    path = snapshot_path(c.id)
    if not c.snapshot_at or not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture from this camera yet.")
    return Response(path.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/{camera_id}/snapshot", dependencies=WRITE)
async def upload_snapshot(camera_id: str, db: DbSession, officer: CurrentOfficer,
                          file: UploadFile = File(...)) -> dict[str, Any]:
    from app.services import face_blur

    c = await _get(db, officer, camera_id)
    data = await file.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The picture is larger than 8 MB.")
    try:
        blurred, _ = face_blur.photo(data)
    except Exception:  # noqa: BLE001 - not a picture we can read
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That is not a picture (use a JPEG or PNG).")
    save_snapshot(c, blurred, "upload")
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="camera.snapshot_uploaded",
                       record_type="camera", record_id=c.id, detail={"camera": c.id, "officer": officer.full_name})
    await db.commit()
    return out(c, None, 0)


class LaneIn(BaseModel):
    polygon: list[tuple[float, float]] = Field(min_length=3, max_length=12)
    direction: tuple[float, float]


class LanesIn(BaseModel):
    lanes: list[LaneIn] = Field(max_length=8)


def clean_lanes(lanes: list[LaneIn]) -> list[dict[str, Any]]:
    out_: list[dict[str, Any]] = []
    for i, lane in enumerate(lanes, 1):
        if any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in lane.polygon):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Lane {i}: every corner must be inside the picture.")
        xs, ys = [p[0] for p in lane.polygon], [p[1] for p in lane.polygon]
        area = abs(sum(xs[k] * ys[k - 1] - xs[k - 1] * ys[k] for k in range(len(xs)))) / 2
        if area < 0.002:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Lane {i} is too small: draw around the whole lane.")
        dx, dy = lane.direction
        length = (dx * dx + dy * dy) ** 0.5
        if length < 1e-6:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Lane {i}: show which way traffic moves.")
        out_.append({"polygon": [[round(x, 4), round(y, 4)] for x, y in lane.polygon],
                     "direction": [round(dx / length, 4), round(dy / length, 4)]})
    return out_


@router.put("/{camera_id}/lanes", dependencies=WRITE)
async def set_lanes(camera_id: str, body: LanesIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await _get(db, officer, camera_id)
    if c.kind in location.MOBILE:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "A moving camera has no fixed lanes: wrong-side driving is judged from the vehicle's own movement.")
    before = len(c.lanes or [])
    c.lanes = clean_lanes(body.lanes)
    c.lanes_by_id, c.lanes_at = officer.id, datetime.now(UTC)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="camera.lanes_set",
                       record_type="camera", record_id=c.id,
                       detail={"camera": c.id, "lanes_before": before, "lanes": len(c.lanes),
                               "snapshot_at": c.snapshot_at.isoformat() if c.snapshot_at else None,
                               "officer": officer.full_name})
    await db.commit()
    return out(c, None, 0)


class StopLineIn(BaseModel):
    line: tuple[tuple[float, float], tuple[float, float]]
    towards: tuple[float, float]  # the way traffic crosses the line


class ZonesIn(BaseModel):
    stop_line: StopLineIn | None = None
    signal: tuple[tuple[float, float], tuple[float, float]] | None = None  # two corners of the lamp's box
    no_parking: list[list[tuple[float, float]]] = Field(default_factory=list, max_length=6)
    no_parking_minutes: float = Field(5, ge=1, le=9)  # a piece of video is 10 minutes


def clean_zones(z: ZonesIn) -> dict[str, Any]:
    def inside(pts) -> bool:
        return all(0 <= x <= 1 and 0 <= y <= 1 for x, y in pts)

    out_: dict[str, Any] = {}
    if z.stop_line:
        (ax, ay), (bx, by) = z.stop_line.line
        tx, ty = z.stop_line.towards
        if not inside(z.stop_line.line) or ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 < 0.05:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Draw the stop line across the road, inside the picture.")
        n = (tx * tx + ty * ty) ** 0.5
        if n < 1e-6:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Show which way traffic crosses the stop line.")
        out_["stop_line"] = {"line": [[round(ax, 4), round(ay, 4)], [round(bx, 4), round(by, 4)]],
                             "towards": [round(tx / n, 4), round(ty / n, 4)]}
    if z.signal:
        (x1, y1), (x2, y2) = z.signal
        if not inside(z.signal) or abs(x2 - x1) < 0.005 or abs(y2 - y1) < 0.005:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Draw a box round the signal lamps.")
        out_["signal"] = [[round(min(x1, x2), 4), round(min(y1, y2), 4)], [round(max(x1, x2), 4), round(max(y1, y2), 4)]]
    if out_.get("stop_line") and not out_.get("signal"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "A stop line needs the signal lamp too: red-light cases are judged by the lamp in the picture.")
    zones = []
    for i, poly in enumerate(z.no_parking, 1):
        if len(poly) < 3 or not inside(poly):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"No-parking zone {i}: at least 3 corners, inside the picture.")
        zones.append([[round(x, 4), round(y, 4)] for x, y in poly])
    if zones:
        out_["no_parking"], out_["no_parking_minutes"] = zones, z.no_parking_minutes
    return out_


@router.put("/{camera_id}/zones", dependencies=WRITE)
async def set_zones(camera_id: str, body: ZonesIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    c = await _get(db, officer, camera_id)
    if c.kind in location.MOBILE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a fixed camera has a junction to mark.")
    c.zones = clean_zones(body)
    c.lanes_by_id, c.lanes_at = officer.id, datetime.now(UTC)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="camera.zones_set",
                       record_type="camera", record_id=c.id,
                       detail={"camera": c.id, "stop_line": "stop_line" in c.zones, "signal": "signal" in c.zones,
                               "no_parking_zones": len(c.zones.get("no_parking", [])),
                               "no_parking_minutes": c.zones.get("no_parking_minutes"), "officer": officer.full_name})
    await db.commit()
    return out(c, None, 0)
