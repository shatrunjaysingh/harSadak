"""Sends a violation to the backend: the blurred frame plus what was found. Uses the
ingest token, which can create cases but can never read or decide them."""

from __future__ import annotations

import json
from datetime import datetime

import cv2
import httpx

from .rules import Violation


def post(base_url: str, token: str, camera_id: str, v: Violation, observed_at: datetime, source_video: str,
         model_versions: dict[str, str], gps: dict | None = None, clock: dict | None = None,
         plate: dict | None = None, plate_crop: bytes | None = None) -> dict:
    ok, jpg = cv2.imencode(".jpg", v.evidence, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise RuntimeError("could not encode the evidence frame")
    meta = {"camera_id": camera_id, "observed_at": observed_at.isoformat(), "violation": v.violation,
            "confidence": v.confidence, "track_id": f"t{v.track_id}", "source_video": source_video,
            "frame_index": v.frame_index, "boxes": v.boxes, "model_versions": model_versions, "extra": v.extra,
            "gps": gps, "clock": clock, **(plate or {})}
    files = {"frame": ("frame.jpg", jpg.tobytes(), "image/jpeg")}
    if plate_crop:
        files["plate_crop"] = ("plate.jpg", plate_crop, "image/jpeg")
    r = httpx.post(f"{base_url}/api/v1/ingest/detections", headers={"Authorization": f"Bearer {token}"},
                   data={"meta": json.dumps(meta)}, files=files,
                   timeout=30)
    r.raise_for_status()
    return r.json()
