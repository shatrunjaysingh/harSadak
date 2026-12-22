"""Helmet or bare head, for each rider.

No licence-clean pretrained helmet model exists that we can ship, so this loads our
own classifier once it is trained (Phase 0 weeks 2-3, on footage from the field guide):
models/helmet.onnx, input 1x3x96x96 RGB in 0..1, output two scores [helmet, bare].

Without that file the no-helmet rule is simply off. It is never guessed.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .detector import MODELS, Det

HELMET = MODELS / "helmet.onnx"


class HelmetClassifier:
    def __init__(self, model: Path = HELMET) -> None:
        self.net = cv2.dnn.readNet(str(model))

    threshold = 0.7
    version = "helmet.onnx"

    @staticmethod
    def load():
        """The ONNX model if there is one, else the one trained here (pipeline.heads), else None."""
        if HELMET.exists():
            return HelmetClassifier()
        from .heads import MODEL, TrainedHelmet

        return TrainedHelmet(MODEL) if MODEL.exists() else None

    def p_bare(self, frame: np.ndarray, rider: Det) -> float:
        x1, y1, x2, y2 = (int(v) for v in rider.box)
        head = frame[max(0, y1): y1 + max(4, (y2 - y1) // 4), max(0, x1): x2]
        if head.size == 0:
            return 0.0
        blob = cv2.dnn.blobFromImage(head, 1 / 255.0, (96, 96), swapRB=True)
        self.net.setInput(blob)
        logits = self.net.forward()[0].astype(np.float64)
        e = np.exp(logits - logits.max())
        return float(e[1] / e.sum())
