"""Detections from the vision service. This route can create cases; it can never
approve one."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field, ValidationError

from app.api.deps import DbSession, ingest_service
from app.config import settings
from app.core import audit
from app.models import Camera
from app.services import cases, image_check, live

router = APIRouter(prefix="/ingest", tags=["ingest"])

_gate: asyncio.Semaphore | None = None


@asynccontextmanager
async def _one_of_few():
    """Lets INGEST_CONCURRENCY detections in at a time. When cameras send more than the
    server can store, the rest are told at once to come back (503, Retry-After) instead
    of queuing until every database connection is held and officers' screens stall."""
    global _gate
    if _gate is None:
        _gate = asyncio.Semaphore(settings.ingest_concurrency)
    try:
        await asyncio.wait_for(_gate.acquire(), settings.ingest_wait_s)
    except TimeoutError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Busy: send this detection again shortly.",
                            headers={"Retry-After": "10"})
    try:
        yield
    finally:
        _gate.release()
MAX_FRAME = 15 * 1024 * 1024


class DetectionMeta(BaseModel):
    camera_id: str
    observed_at: datetime
    violation: str
    confidence: float
    track_id: str
    boxes: list[dict[str, Any]]
    model_versions: dict[str, str]
    source_video: str | None = None
    frame_index: int | None = None
    plate: str | None = Field(None, max_length=16)
    plate_confidence: float | None = Field(None, ge=0, le=1)
    plate_reads: int | None = Field(None, ge=1, le=100)
    plate_raw: str | None = Field(None, max_length=24)
    extra: dict[str, Any] = {}
    #: Mobile devices: the GPS for this frame {lat, lon, accuracy_m, at, speed_kmh, heading_deg}.
    gps: dict[str, Any] | None = None
    #: How the frame's time was kept: {source, ntp_server, offset_ms, checked_at, note}.
    clock: dict[str, Any] | None = None


def _no_credentials(source: str | None) -> str | None:
    """A stream address can carry the camera's password (rtsp://user:pass@host): keep the host only."""
    if not source:
        return None
    from urllib.parse import urlsplit

    u = urlsplit(source)
    return f"{u.scheme}://{u.hostname}{f':{u.port}' if u.port else ''}" if u.scheme and u.hostname else source.rsplit("/", 1)[-1][:80]


class GpsIn(BaseModel):
    camera_id: str
    fixes: list[dict[str, Any]]


@router.post("/gps")
async def ingest_gps(body: GpsIn, db: DbSession, _: Annotated[str, Depends(ingest_service)]) -> dict[str, int]:
    """GPS from a vehicle unit's own tracker (the phone page uses /cameras/{id}/gps)."""
    camera = await db.get(Camera, body.camera_id)
    if camera is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown camera.")
    try:
        return {"stored": await live.store_fixes(db, camera, body.fixes, "vision-service")}
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


class Heartbeat(BaseModel):
    camera_id: str
    status: str = "running"
    stream_ok: bool | None = None
    source: str | None = None
    last_frame_at: str | None = None
    last_file: str | None = None
    backlog_s: float | None = None
    pending_files: int | None = None
    clock: dict[str, Any] | None = None
    errors: list[str] = []
    software: str | None = None


@router.post("/heartbeat")
async def heartbeat(body: Heartbeat, db: DbSession, _: Annotated[str, Depends(ingest_service)]) -> dict[str, str]:
    camera = await db.get(Camera, body.camera_id)
    if camera is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown camera.")
    beat = body.model_dump()
    beat["errors"] = [e[:200] for e in body.errors[-5:]]
    beat["source"] = _no_credentials(body.source)
    await live.heartbeat(db, camera, beat)
    return live.state(camera)


@router.post("/snapshot")
async def snapshot(db: DbSession, _: Annotated[str, Depends(ingest_service)], camera_id: Annotated[str, Form()],
                   frame: Annotated[UploadFile, File()]) -> dict[str, str]:
    """A still from the camera software, faces already blurred there (pipeline/live.py)."""
    from app.api.v1.cameras import save_snapshot

    camera = await db.get(Camera, camera_id)
    if camera is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown camera.")
    data = await frame.read(3 * 1024 * 1024 + 1)
    if len(data) > 3 * 1024 * 1024 or not data.startswith(b"\xff\xd8"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Send one JPEG under 3 MB.")
    save_snapshot(camera, data, "camera")
    await db.commit()
    return {"ok": "saved"}


class ClockCheckIn(BaseModel):
    camera_id: str
    code: str = Field(max_length=80)
    #: What the camera's own clock said for the frame the code was read from.
    camera_time: datetime
    source_file: str | None = Field(None, max_length=200)


@router.post("/clock-check")
async def clock_check(body: ClockCheckIn, db: DbSession, _: Annotated[str, Depends(ingest_service)]) -> dict[str, Any]:
    """The vision service read a time code in a camera's video: record the camera's offset."""
    from app.models import ClockCheck
    from app.services import clock_code, fleet

    camera = await db.get(Camera, body.camera_id)
    if camera is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown camera.")
    standard = clock_code.read(body.code)
    if standard is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Not a genuine time code.")
    cam_t = body.camera_time if body.camera_time.tzinfo else body.camera_time.replace(tzinfo=UTC)
    offset = (cam_t - standard).total_seconds() * 1000
    if abs(offset) > 2 * 86400 * 1000:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The camera's clock is days out: set it before use.")
    shift = await fleet.shift_for(db, camera, standard)
    row = ClockCheck(camera_id=camera.id, shift_id=shift.id if shift else None, method="time_code",
                     offset_ms=round(offset, 1), standard_time=standard, camera_time=cam_t,
                     source_file=(body.source_file or "")[:200] or None, checked_at=datetime.now(UTC))
    db.add(row)
    await audit.record(db, actor_type="service", actor_id="vision", action="camera.clock_checked",
                       record_type="camera", record_id=camera.id,
                       detail={"camera": camera.id, "offset_ms": row.offset_ms, "method": "time_code",
                               "standard_time": standard.isoformat()})
    await db.commit()
    return {"offset_ms": row.offset_ms, "standard_time": standard.isoformat()}


@router.post("/detections", status_code=201)
async def ingest_detection(
    db: DbSession,
    background: BackgroundTasks,
    meta: Annotated[str, Form()],
    frame: Annotated[UploadFile, File()],
    _: Annotated[str, Depends(ingest_service)],
    plate_crop: Annotated[UploadFile | None, File()] = None,
) -> dict[str, Any]:
    try:
        m = DetectionMeta.model_validate_json(meta)
    except ValidationError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, e.errors(include_url=False))
    if frame.content_type != "image/jpeg":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "The frame must be a JPEG.")
    data = await frame.read()
    if len(data) > MAX_FRAME:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The frame is larger than 15 MB.")
    crop = None
    if plate_crop is not None:
        crop = await plate_crop.read()
        if plate_crop.content_type != "image/jpeg" or len(crop) > 300_000:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The plate crop must be a JPEG under 300 KB.")
    async with _one_of_few():
        case, created = await cases.ingest(db, cases.DetectionIn(**m.model_dump()), data, crop)
    if created:
        # After the response: a slow model never holds up the camera software.
        background.add_task(image_check.check_in_background, case.id)
    return {"case_id": str(case.id), "case_number": case.number, "created": created}
