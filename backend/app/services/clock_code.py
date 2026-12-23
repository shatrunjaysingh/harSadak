"""A time code a camera can film, to measure its clock.

Cameras that record to a memory card (body cameras, dashcams copied at the depot)
stamp their files with their own clock, which drifts and can be set wrong. At the start
of a shift the officer points the camera at the duty phone, which shows this code:
standard time in milliseconds, signed with the server's secret so it cannot be made
up afterwards. The vision service finds it in the video, and the difference between
the code's time and the camera's time for that frame is the camera's offset.

    HS1.<ms>.<signature>     e.g. HS1.1797987180400.3fa9c01b22de
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime

from app.config import settings

PREFIX = "HS1"


def _sig(ms: int) -> str:
    return hmac.new(settings.session_secret.encode(), f"clock:{ms}".encode(), hashlib.sha256).hexdigest()[:12]


def make(now: datetime | None = None) -> str:
    ms = int((now or datetime.now(UTC)).timestamp() * 1000)
    return f"{PREFIX}.{ms}.{_sig(ms)}"


def read(code: str) -> datetime | None:
    """The standard time in a genuine code, or None."""
    parts = (code or "").strip().split(".")
    if len(parts) != 3 or parts[0] != PREFIX or not parts[1].isdigit():
        return None
    ms = int(parts[1])
    if not hmac.compare_digest(parts[2], _sig(ms)):
        return None
    return datetime.fromtimestamp(ms / 1000, UTC)


def png(code: str, size: int = 480) -> bytes:
    import cv2
    import numpy as np

    img = cv2.QRCodeEncoder.create().encode(code)
    img = cv2.resize(img, (size, size), interpolation=cv2.INTER_NEAREST)
    img = cv2.copyMakeBorder(img, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255)
    ok, buf = cv2.imencode(".png", img.astype(np.uint8))
    return buf.tobytes()
