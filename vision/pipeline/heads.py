"""Teach the system helmets, on an ordinary computer (no GPU).

    1. Cut out rider heads from real footage:
         uv run python -m pipeline.heads export footage/bistupur-0900.mp4
       -> labelling/bistupur-0900/  (head pictures + label.html)
    2. Open labelling/bistupur-0900/label.html in a browser and press
         H = helmet   B = bare head   U = can't tell   Z = undo
       then "Download labels.csv" and put it in that folder.
    3. Train and choose the cut-off:
         uv run python -m pipeline.heads train labelling/*
       -> models/helmet.npz, picked up by pipeline.run (the no-helmet rule switches on).

The head pictures show faces: they stay on the labelling computer (labelling/ is never
in git) and are deleted once the model is trained. The model file holds no pictures.

The model is small on purpose: shape (HOG) and colour features with a logistic
regression, trained in seconds on a laptop. The cut-off is chosen so that, on pictures
held back from training, at least --precision of "bare head" calls are right. Every
case still goes to an officer, and the Indicus AI second look can be used as well.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import random
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LABELLING = ROOT / "labelling"
MODEL = ROOT / "models" / "helmet.npz"


def hog(gray: np.ndarray, cell: int = 8, bins: int = 9) -> np.ndarray:
    """Histogram of oriented gradients: 8x8 cells, 9 directions, 2x2 cell blocks normalised."""
    g = gray.astype(np.float32)
    gx, gy = np.zeros_like(g), np.zeros_like(g)
    gx[:, 1:-1], gy[1:-1, :] = g[:, 2:] - g[:, :-2], g[2:, :] - g[:-2, :]
    mag, ang = np.hypot(gx, gy), np.rad2deg(np.arctan2(gy, gx)) % 180
    b = np.minimum((ang / (180 / bins)).astype(int), bins - 1)
    ch, cw = g.shape[0] // cell, g.shape[1] // cell
    hist = np.zeros((ch, cw, bins), np.float32)
    for i in range(ch):
        for j in range(cw):
            sl = np.s_[i * cell:(i + 1) * cell, j * cell:(j + 1) * cell]
            hist[i, j] = np.bincount(b[sl].ravel(), mag[sl].ravel(), bins)
    blocks = [hist[i:i + 2, j:j + 2].ravel() for i in range(ch - 1) for j in range(cw - 1)]
    return np.concatenate([v / np.sqrt((v ** 2).sum() + 1e-6) for v in blocks])


def head_of(frame: np.ndarray, box) -> np.ndarray:
    """The top quarter of a rider's box: the same region the classifier sees in pipeline.run."""
    x1, y1, x2, y2 = (int(v) for v in box)
    return frame[max(0, y1): y1 + max(4, (y2 - y1) // 4), max(0, x1): x2]


def features(head: np.ndarray) -> np.ndarray:
    img = cv2.resize(head, (64, 64), interpolation=cv2.INTER_AREA)
    shape = hog(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    hsv = cv2.cvtColor(img[:32], cv2.COLOR_BGR2HSV)  # the top half: helmet shell or hair
    colour = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256]).ravel()
    return np.concatenate([shape, colour / max(colour.sum(), 1)]).astype(np.float32)


# --- 1. export ---------------------------------------------------------------------------

def export(video: Path, every: int, min_px: int, limit: int, tiles: int = 0) -> Path:
    from .detector import Detector, TiledDetector
    from .rules import riders_of

    out = LABELLING / video.stem
    out.mkdir(parents=True, exist_ok=True)
    det = TiledDetector(Detector(conf=0.3), tile=tiles, overlap=tiles // 5) if tiles else Detector()
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    n, saved, recent = -1, [], []
    while len(saved) < limit:
        ok, frame = cap.read()
        if not ok:
            break
        n += 1
        if n % every:
            continue
        dets = det(frame)
        people = [d for d in dets if d.label == "person"]
        for m in (d for d in dets if d.label == "motorcycle"):
            for r in riders_of(m, people):
                if r.box[3] - r.box[1] < min_px:
                    continue
                cx, cy = (r.box[0] + r.box[2]) / 2, r.box[1]
                if any(abs(cx - px) < 25 and abs(cy - py) < 25 and n - pn < fps for px, py, pn in recent):
                    continue  # the same rider a moment ago
                recent = [x for x in recent if n - x[2] < fps] + [(cx, cy, n)]
                head = head_of(frame, r.box)
                if head.size == 0:
                    continue
                name = f"{video.stem}-{n:06d}-{len(saved):04d}.png"
                cv2.imwrite(str(out / name), cv2.resize(head, (96, 96), interpolation=cv2.INTER_AREA))
                saved.append({"file": name, "frame": n, "t": round(n / fps, 2), "head_px": int(head.shape[0])})
    (out / "heads.json").write_text(json.dumps({"video": video.name, "heads": saved}, indent=1))
    write_label_page(out)
    print(f"{len(saved)} heads in {out}. Open {out / 'label.html'} to label them.")
    return out


def write_label_page(folder: Path) -> None:
    files = sorted(p.name for p in folder.glob("*.png"))
    key = html.escape(folder.name)
    (folder / "label.html").write_text("""<!doctype html><meta charset=utf-8><title>Label helmets</title>
<style>body{font:16px system-ui,sans-serif;margin:24px;color:#1b1b1b;max-width:760px}
#pic{width:288px;height:288px;image-rendering:pixelated;border:1px solid #ccc;border-radius:8px;display:block;margin:12px 0}
button{font:inherit;padding:8px 14px;margin-right:6px;border-radius:6px;border:1px solid #bbb;background:#fff;cursor:pointer}
.h{background:#e7f6ec}.b{background:#fde8e8}kbd{border:1px solid #bbb;border-radius:4px;padding:0 5px;font-size:13px}
small{color:#555}</style>
<h2>Is the rider wearing a helmet?</h2>
<p><small>Only pictures from this folder are shown; nothing leaves this computer. Labels are kept in this browser until you download them.</small></p>
<div id=status></div><img id=pic alt="Rider's head">
<button class=h onclick="mark('helmet')">Helmet <kbd>H</kbd></button>
<button class=b onclick="mark('bare')">Bare head <kbd>B</kbd></button>
<button onclick="mark('unsure')">Can't tell <kbd>U</kbd></button>
<button onclick="undo()">Undo <kbd>Z</kbd></button>
<p><button onclick="save()">Download labels.csv</button> <small>Put the file in this folder, then run the training.</small></p>
<p id=counts></p>
<script>
const FILES = __FILES__, KEY = "helmet-labels-__KEY__";
let labels = JSON.parse(localStorage.getItem(KEY) || "{}"), order = [];
const next = () => FILES.findIndex(f => !(f in labels));
function show() {
  const i = next(), done = Object.keys(labels).length;
  document.getElementById("status").textContent = i < 0 ? `All ${FILES.length} labelled. Download the labels.` : `Picture ${done + 1} of ${FILES.length}`;
  document.getElementById("pic").style.visibility = i < 0 ? "hidden" : "visible";
  if (i >= 0) document.getElementById("pic").src = FILES[i];
  const c = {helmet: 0, bare: 0, unsure: 0}; Object.values(labels).forEach(v => c[v]++);
  document.getElementById("counts").textContent = `Helmet ${c.helmet} · Bare head ${c.bare} · Can't tell ${c.unsure}`;
}
function mark(v) { const i = next(); if (i < 0) return; labels[FILES[i]] = v; order.push(FILES[i]); localStorage.setItem(KEY, JSON.stringify(labels)); show(); }
function undo() { const f = order.pop(); if (f) { delete labels[f]; localStorage.setItem(KEY, JSON.stringify(labels)); show(); } }
function save() {
  const csv = "file,label\\n" + Object.entries(labels).map(([f, v]) => `${f},${v}`).join("\\n") + "\\n";
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], {type: "text/csv"}));
  a.download = "labels.csv"; a.click();
}
addEventListener("keydown", e => ({h: () => mark("helmet"), b: () => mark("bare"), u: () => mark("unsure"), z: undo})[e.key.toLowerCase()]?.());
show();
</script>""".replace("__FILES__", json.dumps(files)).replace("__KEY__", key), encoding="utf-8")


# --- 3. train ------------------------------------------------------------------------------

def load_labelled(folders: list[Path]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    X, y, names = [], [], []
    for f in folders:
        lab = f / "labels.csv"
        if not lab.exists():
            print(f"  skipped {f}: no labels.csv")
            continue
        for row in csv.DictReader(lab.open()):
            if row["label"] not in ("helmet", "bare"):
                continue
            img = cv2.imread(str(f / row["file"]))
            if img is None:
                continue
            X.append(features(img))
            y.append(1 if row["label"] == "bare" else 0)
            names.append(f"{f.name}/{row['file']}")
    return np.array(X), np.array(y), names


def fit(X: np.ndarray, y: np.ndarray, l2: float = 1e-3, steps: int = 800, lr: float = 0.5) -> tuple[np.ndarray, float]:
    w, b = np.zeros(X.shape[1]), 0.0
    pos = y.mean()
    sw = np.where(y == 1, 0.5 / max(pos, 1e-6), 0.5 / max(1 - pos, 1e-6))  # balance the classes
    for _ in range(steps):
        p = 1 / (1 + np.exp(-(X @ w + b)))
        g = sw * (p - y)
        w -= lr * (X.T @ g / len(y) + l2 * w)
        b -= lr * g.mean()
    return w, b


def choose_cutoff(p: np.ndarray, y: np.ndarray, precision: float) -> tuple[float, dict]:
    best = None
    for t in np.arange(0.5, 0.991, 0.01):
        flag = p >= t
        tp, fp = int((flag & (y == 1)).sum()), int((flag & (y == 0)).sum())
        if tp + fp == 0:
            continue
        prec, rec = tp / (tp + fp), tp / max(1, int((y == 1).sum()))
        if prec >= precision:
            return round(float(t), 2), {"precision": round(prec, 3), "recall": round(rec, 3), "met_target": True}
        if best is None or prec > best[1]["precision"]:
            best = (round(float(t), 2), {"precision": round(prec, 3), "recall": round(rec, 3), "met_target": False})
    return best or (0.99, {"precision": None, "recall": 0.0, "met_target": False})


def train(folders: list[Path], precision: float, out: Path, keep: bool, seed: int = 7) -> dict:
    X, y, _ = load_labelled(folders)
    bare, helmet = int(y.sum()), int(len(y) - y.sum())
    if bare < 40 or helmet < 40:
        raise SystemExit(f"Need at least 40 of each to train; have {bare} bare heads and {helmet} helmets. Label more.")
    idx = list(range(len(y)))
    random.Random(seed).shuffle(idx)
    held = set(idx[: max(20, len(idx) // 5)])
    tr = np.array([i for i in range(len(y)) if i not in held])
    te = np.array(sorted(held))
    mean, std = X[tr].mean(0), X[tr].std(0) + 1e-6
    w, b = fit((X[tr] - mean) / std, y[tr])
    p = 1 / (1 + np.exp(-(((X[te] - mean) / std) @ w + b)))
    cut, at = choose_cutoff(p, y[te], precision)
    acc = float(((p >= 0.5) == y[te]).mean())
    report = {"trained_at": datetime.now(UTC).isoformat(timespec="seconds"), "pictures": len(y), "bare": bare,
              "helmet": helmet, "held_back": len(te), "accuracy_at_0.5": round(acc, 3), "cutoff": cut,
              "target_precision": precision, **{f"held_back_{k}": v for k, v in at.items()},
              "folders": [f.name for f in folders]}
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, w=w.astype(np.float32), b=np.float32(b), mean=mean, std=std,
                        cutoff=np.float32(cut), report=json.dumps(report))
    print(json.dumps(report, indent=2))
    if not at["met_target"]:
        print(f"WARNING: no cut-off reached {precision:.0%} right on held-back pictures. Label more, "
              f"especially bare heads, before using this model for cases.")
    if len(y) < 400:
        print(f"Note: {len(y)} pictures is a small set; aim for 400+ from several places and times of day.")
    if not keep:
        for f in folders:
            for pic in f.glob("*.png"):
                pic.unlink()
        print("Head pictures deleted (use --keep to keep them for more labelling).")
    return report


class TrainedHelmet:
    """The model pipeline.run uses when models/helmet.npz exists."""

    def __init__(self, path: Path = MODEL) -> None:
        z = np.load(path)
        self.w, self.b, self.mean, self.std = z["w"], float(z["b"]), z["mean"], z["std"]
        self.threshold = float(z["cutoff"])
        self.version = "helmet.npz " + json.loads(str(z["report"]))["trained_at"]

    def p_bare(self, frame: np.ndarray, rider) -> float:
        head = head_of(frame, rider.box)
        if head.size == 0:
            return 0.0
        return float(1 / (1 + np.exp(-(((features(head) - self.mean) / self.std) @ self.w + self.b))))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="cut out rider heads from a video")
    e.add_argument("video", type=Path)
    e.add_argument("--every", type=int, default=5, help="look at every Nth frame")
    e.add_argument("--min-px", type=int, default=96,
                   help="skip riders shorter than this: below about 96 px the head is under 24 px and a helmet cannot be judged")
    e.add_argument("--limit", type=int, default=1500)
    e.add_argument("--tiles", type=int, default=0, help="zoom in on wide or high cameras, e.g. 640")
    t = sub.add_parser("train", help="train on labelled folders")
    t.add_argument("folders", type=Path, nargs="+")
    t.add_argument("--precision", type=float, default=0.95, help="share of 'bare head' calls that must be right")
    t.add_argument("--out", type=Path, default=MODEL)
    t.add_argument("--keep", action="store_true", help="keep the head pictures after training")
    p = sub.add_parser("page", help="rebuild label.html for a folder")
    p.add_argument("folder", type=Path)
    a = ap.parse_args()
    if a.cmd == "export":
        export(a.video, a.every, a.min_px, a.limit, a.tiles)
    elif a.cmd == "train":
        train([f for f in a.folders if f.is_dir()], a.precision, a.out, a.keep)
    else:
        write_label_page(a.folder)


if __name__ == "__main__":
    main()
