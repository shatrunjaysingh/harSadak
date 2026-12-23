"""Turn the officers' checked plates into a training set for the plate reader.

    python -m training.prepare plate-training-set.zip data/

The zip is the one Administration downloads from the backend (results/plate-dataset):
plate crops a camera made, each with the plate an officer typed for that case. Plate
numbers are personal data: run this, and the training, on the state's own server, and
delete the folder when the model is made.

What it does:
  * keeps only plates that are valid Indian plates as typed (an officer's typo would
    teach the model a wrong answer), and one copy of each crop;
  * splits train / validation by plate number, so one vehicle's crops are never on
    both sides (the score would otherwise flatter the model);
  * marks crops tall enough to hold two lines, so the score can be read for two-wheelers
    on their own;
  * writes train.csv and val.csv in fast-plate-ocr's format (image_path, plate_text),
    plus stats.json.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import cv2
import numpy as np
from pipeline.plates import fix

#: Fewer than this and a fine-tune will mostly learn the cameras' backgrounds.
ENOUGH = 2000
TWO_LINE_RATIO = 0.38  # height / width above which a crop may hold two lines (as split_lines)


def _val_side(plate: str, share: float) -> bool:
    return int(hashlib.sha256(plate.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < share


def prepare(zip_path: Path, out: Path, val_share: float = 0.15) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / "crops").mkdir(exist_ok=True)
    rows: dict[str, list[str]] = {"train": [], "val": []}
    stats = {"in_file": 0, "kept": 0, "not_a_valid_plate": 0, "duplicate": 0, "unreadable_image": 0,
             "two_line": 0, "plates": 0}
    seen, plates = set(), set()
    with zipfile.ZipFile(zip_path) as z:
        labels = list(csv.DictReader(io.StringIO(z.read("labels.csv").decode())))
        for r in labels:
            stats["in_file"] += 1
            typed = (r.get("plate_text") or "").strip().upper()
            good = fix(typed)
            if not good or good.text != typed or good.fixes:
                stats["not_a_valid_plate"] += 1
                continue
            data = z.read(r["image_path"])
            digest = hashlib.sha256(data).hexdigest()
            if digest in seen:
                stats["duplicate"] += 1
                continue
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if img is None or img.shape[0] < 8 or img.shape[1] < 16:
                stats["unreadable_image"] += 1
                continue
            seen.add(digest)
            plates.add(typed)
            name = f"crops/{digest[:16]}.jpg"
            (out / name).write_bytes(data)
            stats["two_line"] += img.shape[0] / img.shape[1] >= TWO_LINE_RATIO
            rows["val" if _val_side(typed, val_share) else "train"].append([name, typed])
            stats["kept"] += 1
    for side, items in rows.items():
        with open(out / f"{side}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["image_path", "plate_text"])
            w.writerows(items)
        stats[side] = len(items)
    stats["plates"] = len(plates)
    stats["enough"] = stats["kept"] >= ENOUGH
    (out / "stats.json").write_text(json.dumps(stats, indent=2))
    return stats


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    s = prepare(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(s, indent=2))
    if not s["enough"]:
        print(f"Only {s['kept']} usable crops: collect at least {ENOUGH} before training.")
