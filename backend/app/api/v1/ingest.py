"""Detections from the vision service. This route can create cases; it can never
approve one."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, ValidationError

from app.api.deps import DbSession, ingest_service
from app.services import cases, image_check

router = APIRouter(prefix="/ingest", tags=["ingest"])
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
    plate: str | None = None
    plate_confidence: float | None = None
    extra: dict[str, Any] = {}
    #: Mobile devices: the GPS for this frame {lat, lon, accuracy_m, at, speed_kmh, heading_deg}.
    gps: dict[str, Any] | None = None


@router.post("/detections", status_code=201)
async def ingest_detection(
    db: DbSession,
    background: BackgroundTasks,
    meta: Annotated[str, Form()],
    frame: Annotated[UploadFile, File()],
    _: Annotated[str, Depends(ingest_service)],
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
    case, created = await cases.ingest(db, cases.DetectionIn(**m.model_dump()), data)
    if created:
        # After the response: a slow model never holds up the camera software.
        background.add_task(image_check.check_in_background, case.id)
    return {"case_id": str(case.id), "case_number": case.number, "created": created}
