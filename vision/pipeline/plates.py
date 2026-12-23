"""Reading number plates: find the plate in the vehicle, read it, and correct the read
with Indian plate rules.

    JH01AB1234   state (2 letters), district (1-2 digits), series (0-3 letters), number (1-4 digits)
    22BH1234AB   Bharat series: year, BH, number, 1-2 letters

`fix` turns an OCR read into the most likely valid Indian plate: a letter where a digit
belongs is swapped for the digit it looks like (O->0, I->1, B->8 ...) and the other way
round, and the state code must be a real one. Each swap lowers the confidence.

`Reader` runs two ONNX models from vision/models, if present: a plate finder and a plate
reader (see docs: they are not trained on Indian plates; reads are measured against what
officers type before any are trusted, backend services/plate_reading.py). Without the
models it reads nothing and officers type plates, as today.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

MODELS = Path(__file__).resolve().parents[1] / "models"
FINDER = MODELS / "plate_finder.onnx"
READER = MODELS / "plate_reader.onnx"
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
#: How the reader model wants its input. A model we train ourselves (vision/training) sits
#: with a plate_reader.json beside it saying the same from its plate config; the published
#: model needs none.
READER_INPUT = {"img_width": 128, "img_height": 64, "image_color_mode": "rgb", "max_plate_slots": 10,
                "alphabet": ALPHABET, "pad_char": "_", "output": "plate"}


def reader_input(model: Path) -> dict:
    side = model.with_suffix(".json")
    return {**READER_INPUT, **(json.loads(side.read_text()) if side.exists() else {})}

STATES = {"AN", "AP", "AR", "AS", "BR", "CG", "CH", "DD", "DL", "DN", "GA", "GJ", "HP", "HR", "JH", "JK",
          "KA", "KL", "LA", "LD", "MH", "ML", "MN", "MP", "MZ", "NL", "OD", "OR", "PB", "PY", "RJ", "SK",
          "TN", "TR", "TS", "UK", "UA", "UP", "WB"}
AS_DIGIT = {"O": "0", "Q": "0", "D": "0", "U": "0", "I": "1", "L": "1", "J": "1", "Z": "2", "S": "5", "B": "8",
            "G": "6", "A": "4", "T": "7"}
AS_LETTER = {v: k for k, v in {"O": "0", "I": "1", "Z": "2", "S": "5", "B": "8", "G": "6", "A": "4", "T": "7"}.items()}
SWAP_COST = 0.12  # confidence lost per corrected character
MAX_SWAPS = 2
#: In the state code only the swaps OCR really makes; 6->G or 4->A there invents states
#: out of digits (seen on real video: "645E657" became a Goa plate).
STATE_SWAPS = {"0": "O", "1": "I", "8": "B", "5": "S"}


@dataclass
class Read:
    text: str
    confidence: float
    raw: str = ""
    fixes: int = 0


def _as(ch: str, kind: str) -> str | None:
    if kind == "D":
        return ch if ch.isdigit() else AS_DIGIT.get(ch)
    return ch if ch.isalpha() else AS_LETTER.get(ch)


def _shape(s: str, kinds: str) -> tuple[str, int] | None:
    out, swaps = [], 0
    for ch, k in zip(s, kinds):
        c = _as(ch, k)
        if c is None:
            return None
        swaps += c != ch
        out.append(c)
    return "".join(out), swaps


#: A wide letter the reader splits into strokes, at the start of a plate only: "11H49BE"
#: on a real two-wheeler's top line was "MH49BE". Counted as one correction.
SPLIT_LETTERS = {"11": "M", "IN": "M", "VV": "W"}


def fix(raw: str, confidence: float = 1.0) -> Read | None:
    """The most likely valid Indian plate for an OCR read, or None."""
    s = "".join(ch for ch in raw.upper() if ch.isalnum())
    plain = _fix(s, confidence)
    if s[:2] in SPLIT_LETTERS:
        joined = _fix(SPLIT_LETTERS[s[:2]] + s[2:], confidence - SWAP_COST, extra=1)
        if joined and (plain is None or joined.confidence > plain.confidence):
            return Read(joined.text, joined.confidence, raw=s, fixes=joined.fixes)
    return plain


def _fix(s: str, confidence: float, extra: int = 0) -> Read | None:
    best: tuple[int, int, str] | None = None
    n = len(s)
    # Standard: SS + district(1-2) + series(0-3) + number(1-4). Prefer 2-digit districts
    # and 4-digit numbers (the common case) when swaps tie.
    for d in (2, 1):
        for k in (4, 3, 2, 1):
            sr = n - 2 - d - k
            if not 0 <= sr <= 3:
                continue
            if any(not (c.isalpha() or c in STATE_SWAPS) for c in s[:2]):
                continue
            got = _shape(s, "L" * 2 + "D" * d + "L" * sr + "D" * k)
            if got and got[0][:2] in STATES and got[1] + extra <= MAX_SWAPS:
                rank = (got[1], (2 - d) + (4 - k))
                if best is None or rank < best[:2]:
                    best = (*rank, got[0])
    for tail in (2, 1):  # Bharat series
        if n == 8 + tail:
            got = _shape(s, "DD" + "LL" + "DDDD" + "L" * tail)
            if got and got[0][2:4] == "BH" and got[1] + extra <= MAX_SWAPS:
                rank = (got[1], 0)
                if best is None or rank < best[:2]:
                    best = (*rank, got[0])
    if best is None:
        return None
    return Read(best[2], round(max(0.0, confidence - SWAP_COST * best[0]), 3), raw=s, fixes=best[0] + extra)


def vote(reads: list[Read]) -> tuple[Read, int, float] | None:
    """Across several frames of one vehicle: (best read, how many agreed, agreement share)."""
    good = [r for r in reads if r]
    if not good:
        return None
    score: dict[str, float] = defaultdict(float)
    count: dict[str, int] = defaultdict(int)
    for r in good:
        score[r.text] += r.confidence
        count[r.text] += 1
    text = max(score, key=lambda t: (score[t], count[t]))
    share = score[text] / sum(score.values())
    conf = round(score[text] / count[text] * share, 3)
    return Read(text, conf), count[text], round(share, 3)


def split_lines(crop: np.ndarray, min_ratio: float = 0.38) -> tuple[np.ndarray, np.ndarray] | None:
    """A two-line plate cut between its lines: at the row with the least ink in the
    middle 30-70% of its height, each half with a little overlap. None for a crop too
    flat to hold two lines (a car's one-line plate is about 1:4)."""
    h, w = crop.shape[:2]
    if h < 16 or h / max(1, w) < min_ratio:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    _, ink = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    rows = ink.mean(1)
    lo, hi = int(0.3 * h), int(0.7 * h)
    cut = lo + int(np.argmin(np.convolve(rows[lo:hi], np.ones(3) / 3, mode="same")))
    pad = max(1, int(0.06 * h))
    top, bottom = crop[: cut + pad], crop[max(0, cut - pad):]
    if top.shape[0] < 8 or bottom.shape[0] < 8:
        return None
    return top, bottom


class Reader:
    """Plate finder + plate reader, both ONNX, run by OpenCV."""

    def __init__(self, finder: Path | None = FINDER, reader: Path = READER):
        self.finder = cv2.dnn.readNet(str(finder)) if finder else None  # None: reading crops only
        self.reader = cv2.dnn.readNet(str(reader))
        self.input = reader_input(reader)
        names = list(self.reader.getUnconnectedOutLayersNames())
        # The published model names its output "plate"; an exported one may not.
        self.output = self.input["output"] if self.input["output"] in names else names[0]
        self.version = f"{finder.stem if finder else 'crops'}+{reader.stem}"

    @classmethod
    def load(cls) -> Reader | None:
        if not (FINDER.exists() and READER.exists()):
            return None
        try:
            return cls()
        except cv2.error as e:  # an op OpenCV cannot run: say so, read nothing
            print(f"plate models present but OpenCV cannot run them: {str(e)[:160]}")
            return None

    def find(self, vehicle: np.ndarray, size: int = 384) -> list[tuple[np.ndarray, float]]:
        """Plate crops in a vehicle image, best first."""
        if self.finder is None:
            raise RuntimeError("This reader was loaded for crops only, without the plate finder.")
        h, w = vehicle.shape[:2]
        scale = size / max(h, w)
        canvas = np.full((size, size, 3), 114, np.uint8)
        canvas[: round(h * scale), : round(w * scale)] = cv2.resize(vehicle, (round(w * scale), round(h * scale)))
        blob = cv2.dnn.blobFromImage(canvas, 1 / 255.0, (size, size), swapRB=True)
        self.finder.setInput(blob)
        raw_out = np.asarray(self.finder.forward())
        out = raw_out.reshape(-1, raw_out.shape[-1])
        crops = []
        for row in out:
            # end-to-end output: [batch, x1, y1, x2, y2, class, score] (or without batch)
            x1, y1, x2, y2, score = (row[1], row[2], row[3], row[4], row[6]) if len(row) >= 7 else (*row[:4], row[5])
            if score < 0.3:
                continue
            x1, y1, x2, y2 = (v / scale for v in (x1, y1, x2, y2))
            # A little margin: the finder's box often clips the bottom line of a two-line plate.
            px, py = 0.06 * (x2 - x1), 0.12 * (y2 - y1)
            x1, y1, x2, y2 = int(max(0, x1 - px)), int(max(0, y1 - py)), int(x2 + px), int(y2 + py)
            crop = vehicle[y1:min(h, y2), x1:min(w, x2)]
            if crop.size and crop.shape[0] >= 8 and crop.shape[1] >= 16:
                crops.append((crop, float(score)))
        return sorted(crops, key=lambda c: -c[1])

    def _raw(self, crop: np.ndarray) -> tuple[str, float]:
        cfg = self.input
        size = (cfg["img_width"], cfg["img_height"])
        if cfg["image_color_mode"] == "grayscale":
            img = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), size, interpolation=cv2.INTER_LINEAR)[..., None]
        else:
            img = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB), size, interpolation=cv2.INTER_LINEAR)
        self.reader.setInput(img[None].astype(np.uint8))
        slots, alphabet = cfg["max_plate_slots"], cfg["alphabet"]
        probs = np.asarray(self.reader.forward(self.output)).reshape(slots, len(alphabet))
        idx = probs.argmax(1)
        raw = "".join(alphabet[i] for i in idx).replace(cfg["pad_char"], "")
        return raw, float(np.prod(probs.max(1)) ** (1 / slots))

    def read_crop(self, crop: np.ndarray) -> Read | None:
        """The plate as one line and, if the crop is tall enough to hold two (a two-wheeler's
        plate), as two lines read separately and joined. The valid reading with the higher
        confidence wins; a two-line reading must explain both lines."""
        found = []
        raw, conf = self._raw(crop)
        if (r := fix(raw, conf)) is not None:
            found.append(r)
        halves = split_lines(crop)
        if halves is not None:
            (t, tc), (b, bc) = self._raw(halves[0]), self._raw(halves[1])
            if t and b and (r := fix(t + b, (tc * bc) ** 0.5)) is not None:
                found.append(Read(r.text, r.confidence, f"{t}|{b}", r.fixes))
        return max(found, key=lambda r: r.confidence, default=None)

    def __call__(self, frame: np.ndarray, vehicle_box: list[float]) -> tuple[Read | None, np.ndarray | None]:
        x1, y1, x2, y2 = (int(v) for v in vehicle_box)
        h, w = frame.shape[:2]
        vehicle = frame[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
        if vehicle.size == 0:
            return None, None
        for crop, _ in self.find(vehicle)[:2]:
            r = self.read_crop(crop)
            if r:
                return r, crop
        return None, None
