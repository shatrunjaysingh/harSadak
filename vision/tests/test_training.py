"""The training set is clean and split by vehicle; a candidate replaces the reader only if better."""

from __future__ import annotations

import csv
import io
import json
import zipfile

import cv2
import numpy as np
import pytest
from training.evaluate import better
from training.prepare import prepare


def jpg(h: int, w: int, seed: int) -> bytes:
    img = np.random.default_rng(seed).integers(0, 255, (h, w, 3), dtype=np.uint8)
    return cv2.imencode(".jpg", img)[1].tobytes()


def test_prepare_keeps_valid_plates_once_and_splits_by_vehicle(tmp_path):
    rows = [("a.jpg", "JH01AB1234", jpg(40, 160, 1)), ("b.jpg", "JH01AB1234", jpg(40, 160, 2)),
            ("c.jpg", "JH01AB1234", jpg(40, 160, 1)),  # the same picture again
            ("d.jpg", "JHO1AB1234", jpg(40, 160, 3)),  # an officer's typo: O for 0
            ("e.jpg", "MH49BE5557", jpg(90, 160, 4)),  # a two-wheeler's two-line plate
            ("f.jpg", "HELLO", jpg(40, 160, 5))]
    for i in range(40):
        rows.append((f"g{i}.jpg", f"JH05C{1000 + i}", jpg(40, 160, 100 + i)))
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["image_path", "plate_text", "camera_id", "model_read", "match"])
    path = tmp_path / "set.zip"
    with zipfile.ZipFile(path, "w") as z:
        for name, plate, data in rows:
            z.writestr(f"crops/{name}", data)
            w.writerow([f"crops/{name}", plate, "CAM", "", ""])
        z.writestr("labels.csv", out.getvalue())

    s = prepare(path, tmp_path / "data")
    assert s["duplicate"] == 1 and s["not_a_valid_plate"] == 2 and s["two_line"] == 1
    assert s["kept"] == 43 and s["train"] + s["val"] == 43 and s["val"] > 0 and not s["enough"]
    sides = {}
    for side in ("train", "val"):
        with open(tmp_path / "data" / f"{side}.csv") as f:
            for r in csv.DictReader(f):
                assert (tmp_path / "data" / r["image_path"]).exists()
                sides.setdefault(r["plate_text"], set()).add(side)
    assert all(len(v) == 1 for v in sides.values())  # no vehicle on both sides
    assert json.loads((tmp_path / "data" / "stats.json").read_text())["kept"] == 43


def t(n, right, wrong, one=None, two=None):
    def part(n, r):
        return {"n": n, "right": r, "wrong_valid": 0, "none": n - r, "right_share": r / n if n else None}
    return {"all": {"n": n, "right": right, "wrong_valid": wrong, "right_share": right / n},
            "one_line": part(*(one or (n, right))), "two_line": part(*(two or (0, 0)))}


@pytest.mark.parametrize("new,ok", [
    (t(100, 30, 2), True),
    (t(100, 21, 2), False),             # not 2 points better
    (t(100, 40, 5), False),             # more wrong-but-valid reads
    (t(100, 35, 2, one=(80, 15), two=(20, 20)), False),  # worse on one-line plates
])
def test_promotion_needs_a_clearly_better_and_no_more_dangerous_model(new, ok):
    old = t(100, 20, 2, one=(80, 18), two=(20, 2))
    assert better(new, old)[0] is ok


def test_reader_input_settings_come_from_the_model_side_file(tmp_path):
    from pipeline.plates import READER_INPUT, reader_input

    m = tmp_path / "x.onnx"
    assert reader_input(m) == READER_INPUT
    m.with_suffix(".json").write_text(json.dumps({"image_color_mode": "grayscale", "img_width": 160}))
    got = reader_input(m)
    assert got["image_color_mode"] == "grayscale" and got["img_width"] == 160 and got["max_plate_slots"] == 10
