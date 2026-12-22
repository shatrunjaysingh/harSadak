"""Face blurring for citizen uploads, before anything is stored. Uses the same YuNet
model as the vision service. Re-encoding also strips EXIF, which on a phone photo
usually holds the reporter's exact location and device."""

from __future__ import annotations

import tempfile
from functools import lru_cache

import cv2
import numpy as np

from app.config import settings


class BlurUnavailable(RuntimeError):
    pass


@lru_cache
def _detector_path() -> str:
    if not settings.face_model_path.exists():
        raise BlurUnavailable("The face model is missing, so uploads cannot be accepted.")
    return str(settings.face_model_path)


def _blur(img: np.ndarray) -> tuple[np.ndarray, int]:
    h, w = img.shape[:2]
    scale = min(1.0, 1280 / max(h, w))  # YuNet is fast and as accurate on a smaller copy
    small = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1 else img
    det = cv2.FaceDetectorYN.create(_detector_path(), "", (small.shape[1], small.shape[0]), 0.5, 0.3, 5000)
    _, faces = det.detect(small)
    out, n = img.copy(), 0
    for f in faces if faces is not None else []:
        x, y, fw, fh = (int(v / scale) for v in f[:4])
        pad = int(0.25 * max(fw, fh))
        x1, y1, x2, y2 = max(0, x - pad), max(0, y - pad), min(w, x + fw + pad), min(h, y + fh + pad)
        if x2 - x1 < 2 or y2 - y1 < 2:
            continue
        k = max(15, (min(x2 - x1, y2 - y1) // 2) | 1)
        out[y1:y2, x1:x2] = cv2.GaussianBlur(out[y1:y2, x1:x2], (k, k), 0)
        n += 1
    return out, n


def _jpeg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise ValueError("Could not encode the image.")
    return buf.tobytes()


def photo(data: bytes) -> tuple[bytes, int]:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("That file is not a photo we can read.")
    blurred, n = _blur(img)
    return _jpeg(blurred), n


def video_frames(data: bytes, count: int = 3) -> list[tuple[bytes, int]]:
    """Three frames from across the clip, faces blurred. The clip itself is not kept."""
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(data)
        f.flush()
        cap = cv2.VideoCapture(f.name)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or total <= 0:
            raise ValueError("That file is not a video we can read.")
        out = []
        for i in range(count):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (i + 1) / (count + 1)))
            ok, img = cap.read()
            if ok:
                blurred, n = _blur(img)
                out.append((_jpeg(blurred), n))
        cap.release()
    if not out:
        raise ValueError("Could not read any frames from that video.")
    return out
