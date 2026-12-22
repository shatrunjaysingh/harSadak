"""Faces are blurred before any frame leaves the machine: YuNet (MIT) finds them, and as
a fallback the top of every person box is blurred too, because YuNet misses small,
turned or helmeted faces. Plates are never blurred: they are the evidence."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .detector import MODELS, Det

YUNET = MODELS / "face_detection_yunet_2023mar.onnx"


class FaceBlur:
    def __init__(self, model: Path = YUNET) -> None:
        self.model = str(model)
        self.det = None
        self.size: tuple[int, int] | None = None

    def _faces(self, frame: np.ndarray) -> list[tuple[int, int, int, int]]:
        h, w = frame.shape[:2]
        if self.det is None or self.size != (w, h):
            self.det = cv2.FaceDetectorYN.create(self.model, "", (w, h), 0.6, 0.3, 5000)
            self.size = (w, h)
        _, faces = self.det.detect(frame)
        if faces is None:
            return []
        return [tuple(int(v) for v in f[:4]) for f in faces]

    def __call__(self, frame: np.ndarray, people: list[Det]) -> np.ndarray:
        out = frame.copy()
        h, w = out.shape[:2]
        regions = list(self._faces(frame))
        for p in people:
            x1, y1, x2, y2 = p.box
            ph = y2 - y1
            # head: the top fifth of the person box, slightly narrowed
            regions.append((int(x1 + (x2 - x1) * 0.15), int(y1), int((x2 - x1) * 0.7), int(ph * 0.2)))
        for x, y, bw, bh in regions:
            x, y = max(0, x), max(0, y)
            x2, y2 = min(w, x + bw), min(h, y + bh)
            if x2 - x < 2 or y2 - y < 2:
                continue
            roi = out[y:y2, x:x2]
            k = max(3, (min(roi.shape[:2]) // 3) | 1)
            out[y:y2, x:x2] = cv2.GaussianBlur(roi, (k, k), 0)
        return out
