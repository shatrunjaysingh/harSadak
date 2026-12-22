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


def video_frames(data: bytes, count: int = 3, at: list[float] | None = None) -> list[tuple[bytes, int]]:
    """Frames from the clip, faces blurred: at the given seconds (the moments the person
    tapped "mark"), or else `count` spread across it. The clip itself is not kept.
    Reads straight through, so it works for phone recordings (WebM) that do not say how
    many frames they have."""
    with tempfile.NamedTemporaryFile(suffix=".video") as f:
        f.write(data)
        f.flush()
        cap = cv2.VideoCapture(f.name)
        if not cap.isOpened():
            raise ValueError("That file is not a video we can read.")
        fps = cap.get(cv2.CAP_PROP_FPS)
        fps = fps if 1 <= fps <= 120 else 30.0
        frames: list[tuple[float, np.ndarray]] = []
        i = 0
        while len(frames) < 7200:
            ok, img = cap.read()
            if not ok:
                break
            ms = cap.get(cv2.CAP_PROP_POS_MSEC)
            t = ms / 1000 if ms and ms > 0 else i / fps
            # Keep about 5 a second: enough to choose from, small in memory.
            if not frames or t - frames[-1][0] >= 0.2:
                frames.append((t, img))
            i += 1
        cap.release()
    if not frames:
        raise ValueError("Could not read any frames from that video.")
    end = frames[-1][0]
    targets = [min(max(0.0, x), end) for x in at] if at else [end * (k + 1) / (count + 1) for k in range(count)]
    out, used = [], set()
    for target in targets:
        j = min(range(len(frames)), key=lambda k: abs(frames[k][0] - target))
        if j in used:
            continue
        used.add(j)
        blurred, n = _blur(frames[j][1])
        out.append((_jpeg(blurred), n))
    return out
