"""Score plate readers on the held-out crops, and replace ours only with a better one.

    python -m training.evaluate data/val.csv                       # the reader in use
    python -m training.evaluate data/val.csv --candidate new.onnx  # against a new one
    python -m training.evaluate data/val.csv --candidate new.onnx --promote

Each crop is read the way the cameras read it (one line, and two lines for tall crops,
then the Indian plate rules) and compared with what the officer typed. What matters:

    right         exactly the officer's plate
    wrong_valid   a different valid plate: the dangerous mistake, it would look up
                  somebody else's vehicle. Officers still confirm the vehicle matches
                  the record, but this must not rise.
    none          nothing valid read: costs an officer's typing, nothing worse

--promote replaces models/plate_reader.onnx only if the candidate is right on at least
MARGIN more of the crops, on one-line and two-line plates both not worse, and with no
more wrong_valid. The old model is kept beside it. Cameras keep their trust scores, and
every camera's reads stay measured against officers (backend services/plate_reading.py).
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from datetime import date
from pathlib import Path

import cv2
from pipeline.plates import READER, Reader

from training.prepare import TWO_LINE_RATIO

MARGIN = 0.02


def score(model: Path, val_csv: Path) -> dict:
    reader = Reader(finder=None, reader=model)
    base = val_csv.parent
    tally = {k: {"n": 0, "right": 0, "wrong_valid": 0, "none": 0} for k in ("all", "one_line", "two_line")}
    with open(val_csv) as f:
        for row in csv.DictReader(f):
            img = cv2.imread(str(base / row["image_path"]))
            if img is None:
                continue
            got = reader.read_crop(img)
            kind = "two_line" if img.shape[0] / img.shape[1] >= TWO_LINE_RATIO else "one_line"
            result = "none" if got is None else "right" if got.text == row["plate_text"] else "wrong_valid"
            for k in ("all", kind):
                tally[k]["n"] += 1
                tally[k][result] += 1
    for t in tally.values():
        for k in ("right", "wrong_valid", "none"):
            t[f"{k}_share"] = round(t[k] / t["n"], 4) if t["n"] else None
    return {"model": model.name, **tally}


def better(new: dict, old: dict) -> tuple[bool, str]:
    if not new["all"]["n"]:
        return False, "no crops to judge on"
    if new["all"]["right_share"] < old["all"]["right_share"] + MARGIN:
        return False, f"right on {new['all']['right_share']:.1%} against {old['all']['right_share']:.1%}: not {MARGIN:.0%} better"
    if new["all"]["wrong_valid"] > old["all"]["wrong_valid"]:
        return False, "more reads of a wrong but valid plate"
    for k in ("one_line", "two_line"):
        if new[k]["n"] and new[k]["right_share"] < old[k]["right_share"]:
            return False, f"worse on {k.replace('_', '-')} plates"
    return True, "better on every count"


def promote(candidate: Path) -> Path:
    keep = READER.with_name(f"plate_reader.{date.today():%Y%m%d}.onnx")
    shutil.copy2(READER, keep)
    side = READER.with_suffix(".json")
    if side.exists():
        shutil.copy2(side, keep.with_suffix(".json"))
        side.unlink()
    shutil.copy2(candidate, READER)
    if candidate.with_suffix(".json").exists():
        shutil.copy2(candidate.with_suffix(".json"), side)
    return keep


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("val_csv", type=Path)
    ap.add_argument("--candidate", type=Path)
    ap.add_argument("--promote", action="store_true")
    a = ap.parse_args()
    old = score(READER, a.val_csv)
    out = {"in_use": old}
    if a.candidate:
        new = score(a.candidate, a.val_csv)
        ok, why = better(new, old)
        out |= {"candidate": new, "better": ok, "why": why}
        if a.promote and ok:
            out["kept_old_as"] = promote(a.candidate).name
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
