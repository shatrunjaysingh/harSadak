"""Vehicles and people, with YOLOX-S (Apache-2.0) from the OpenCV model zoo.

Runs on the processor, no GPU: with Intel's OpenVINO when it is installed
(`uv sync --extra fast`; Linux and Windows servers, Apple-silicon Macs), which is
faster on Intel processors, otherwise OpenCV's own DNN module. Same model file, same
pinned hash, same results either way. DETECTOR_BACKEND=opencv forces OpenCV."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

MODELS = Path(__file__).resolve().parents[1] / "models"
YOLOX = MODELS / "object_detection_yolox_2022nov.onnx"
# Pinned: a model file that changes is a different system, and evidence names its model.
YOLOX_SHA256 = "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"

# COCO ids for the classes we use.
CLASSES = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


@dataclass
class Det:
    label: str
    box: tuple[float, float, float, float]  # x1, y1, x2, y2 in frame pixels
    score: float


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Detector:
    size = 640

    def __init__(self, model: Path = YOLOX, conf: float = 0.35, nms: float = 0.5, verify: bool = True) -> None:
        if not model.exists():
            raise FileNotFoundError(f"{model.name} missing: see vision/README.md to download it.")
        if verify and sha256(model) != YOLOX_SHA256:
            raise ValueError(f"{model.name} does not match its pinned SHA-256.")
        self.conf, self.nms = conf, nms
        self.backend, self._run = "opencv", None
        if os.environ.get("DETECTOR_BACKEND", "auto") != "opencv":
            try:
                import openvino as ov

                core = ov.Core()
                compiled = core.compile_model(str(model), "CPU", {"PERFORMANCE_HINT": "LATENCY"})
                request, out = compiled.create_infer_request(), compiled.output(0)
                self._run = lambda blob: request.infer({0: blob})[out]
                self.backend = f"openvino-{ov.__version__.split('-')[0]}"
            except ImportError:
                pass
        if self._run is None:
            net = cv2.dnn.readNet(str(model))

            def run(blob):
                net.setInput(blob)
                return net.forward()
            self._run = run
        grids, strides = [], []
        for s in (8, 16, 32):
            n = self.size // s
            xv, yv = np.meshgrid(np.arange(n), np.arange(n))
            grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
            strides.append(np.full((n * n, 1), s))
        self.grids = np.concatenate(grids).astype(np.float32)
        self.strides = np.concatenate(strides).astype(np.float32)

    def version(self) -> str:
        return "yolox-s-2022nov-coco"

    def __call__(self, frame: np.ndarray) -> list[Det]:
        h, w = frame.shape[:2]
        r = min(self.size / h, self.size / w)
        canvas = np.full((self.size, self.size, 3), 114, np.uint8)
        canvas[: int(h * r), : int(w * r)] = cv2.resize(frame, (int(w * r), int(h * r)))
        blob = cv2.dnn.blobFromImage(canvas)  # BGR, 0-255, NCHW: what this export expects
        out = self._run(blob)[0]
        xy = (out[:, :2] + self.grids) * self.strides
        wh = np.exp(out[:, 2:4]) * self.strides
        scores = out[:, 4:5] * out[:, 5:]
        cls = scores.argmax(1)
        best = scores[np.arange(len(cls)), cls]
        keep = (best >= self.conf) & np.isin(cls, list(CLASSES))
        if not keep.any():
            return []
        xy, wh, cls, best = xy[keep], wh[keep], cls[keep], best[keep]
        boxes = np.concatenate([xy - wh / 2, wh], 1) / r  # x, y, w, h in frame pixels
        idx = cv2.dnn.NMSBoxesBatched(boxes.tolist(), best.tolist(), cls.tolist(), self.conf, self.nms)
        dets = []
        for i in np.array(idx).reshape(-1):
            x, y, bw, bh = boxes[i]
            dets.append(Det(CLASSES[int(cls[i])], (float(max(0.0, x)), float(max(0.0, y)), float(min(w, x + bw)), float(min(h, y + bh))),
                            float(best[i])))
        return dets


class TiledDetector:
    """Runs the detector on overlapping tiles at full resolution, then merges. Needed for
    wide or high cameras where a two-wheeler is only 20-40 pixels across: shrinking the
    whole frame to 640 pixels loses them. Costs one model run per tile."""

    def __init__(self, base: Detector, tile: int = 640, overlap: int = 128) -> None:
        self.base, self.tile, self.overlap = base, tile, overlap

    def version(self) -> str:
        return f"{self.base.version()}+tiles{self.tile}"

    def _starts(self, size: int) -> list[int]:
        if size <= self.tile:
            return [0]
        step = self.tile - self.overlap
        starts = list(range(0, size - self.tile, step)) + [size - self.tile]
        return sorted(set(starts))

    def __call__(self, frame: np.ndarray) -> list[Det]:
        h, w = frame.shape[:2]
        found: list[Det] = []
        for y in self._starts(h):
            for x in self._starts(w):
                for d in self.base(frame[y:y + self.tile, x:x + self.tile]):
                    x1, y1, x2, y2 = d.box
                    found.append(Det(d.label, (x1 + x, y1 + y, x2 + x, y2 + y), d.score))
        if not found:
            return []
        boxes = [[d.box[0], d.box[1], d.box[2] - d.box[0], d.box[3] - d.box[1]] for d in found]
        labels = [list(CLASSES.values()).index(d.label) for d in found]
        keep = cv2.dnn.NMSBoxesBatched(boxes, [d.score for d in found], labels, self.base.conf, self.base.nms)
        return [found[i] for i in np.array(keep).reshape(-1)]
