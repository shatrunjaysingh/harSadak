"""Run a recorded video through detection, tracking, the rules and face blurring.

    uv run python -m pipeline.run VIDEO --camera cameras/demo-rnc-z1-01.json [--post] [--every 2]

The time of each frame: from VIDEO.times if the live recorder wrote one (the moment each
frame arrived, by this computer's NTP-checked clock), else --start plus the frame's
position. --clock-source says which clock that is; it is sent with every case.

Writes out/<video>-annotated.mp4 (faces blurred, boxes drawn) and out/<video>-violations.json.
With --post, each violation becomes a case in the backend (INGEST_URL, INGEST_TOKEN).
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2

from . import ingest
from .clock import Clock
from .detector import Detector, TiledDetector
from .faces import FaceBlur
from .gps import GpsTrack
from .helmet import HelmetClassifier
from .plates import Reader
from .rules import MOTOR, Lane, Rules, Zones
from .tracker import Tracker

IST = timezone(timedelta(hours=5, minutes=30))
OUT = Path(__file__).resolve().parents[1] / "out"
COLOUR = {"person": (87, 120, 4), "motorcycle": (235, 99, 37), "car": (9, 83, 180), "bus": (161, 105, 3), "truck": (161, 105, 3)}


def load_camera(path: Path, w: int, h: int) -> tuple[str, list[Lane], Zones]:
    cfg = json.loads(path.read_text())
    lanes = [Lane([(x * w, y * h) for x, y in lane["polygon"]], tuple(lane["direction"])) for lane in cfg.get("lanes", [])]
    return cfg["camera_id"], lanes, Zones.from_config(cfg.get("zones"), w, h)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video", type=Path)
    ap.add_argument("--camera", type=Path, required=True)
    ap.add_argument("--every", type=int, default=2, help="process every Nth frame")
    ap.add_argument("--per-second", type=float, default=0,
                    help="check about N frames a second, whatever the camera's frame rate (overrides --every)")
    ap.add_argument("--start", help="when the recording started, ISO time (default: file time)")
    ap.add_argument("--post", action="store_true", help="send violations to the backend")
    ap.add_argument("--max-seconds", type=float, default=0)
    ap.add_argument("--tiles", type=int, default=0, help="tile size in pixels, e.g. 640 or 320 (zooms in for wide or high cameras)")
    ap.add_argument("--gps", type=Path, help="mobile cameras: the GPS log (CSV or GPX) recorded with the video")
    ap.add_argument("--helmet-candidates", type=int, default=0, metavar="PER_MINUTE",
                    help="with no helmet model: send up to N two-wheelers a minute for the AI second look (each costs a model call)")
    ap.add_argument("--cabin-candidates", type=int, default=0, metavar="PER_MINUTE",
                    help="send up to N cars a minute coming towards the camera for the AI second look on seatbelt "
                         "and phone use (each costs a model call)")
    ap.add_argument("--clock-source", choices=("receiver", "camera_file", "camera_name", "camera_checked"),
                    help="whose clock gave the time (default: receiver with a .times file, else camera_file)")
    ap.add_argument("--clock-check", help="camera_checked: the time-code check, as JSON (offset_ms, checked_at, method); "
                                          "--start is already corrected by it")
    ap.add_argument("--no-video", action="store_true", help="do not write the annotated video (live use)")
    a = ap.parse_args()

    cap = cv2.VideoCapture(str(a.video))
    if not cap.isOpened():
        raise SystemExit(f"cannot open {a.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    camera_id, lanes, zones = load_camera(a.camera, w, h)
    if a.per_second:
        a.every = max(1, round(fps / a.per_second))
    start = datetime.fromisoformat(a.start) if a.start else datetime.fromtimestamp(a.video.stat().st_mtime, IST)
    times_file = a.video.with_suffix(".times")
    times = [int(x) for x in times_file.read_text().split()] if times_file.exists() else None
    clock = Clock(a.clock_source or ("receiver" if times else "camera_file")) if a.post else None

    def when(frame_index: int) -> datetime:
        if times and frame_index < len(times):
            return datetime.fromtimestamp(times[frame_index] / 1000, IST)
        return start + timedelta(seconds=frame_index / fps)

    detector, blur, helmet = Detector(), FaceBlur(), HelmetClassifier.load()
    plates = Reader.load()  # None without the plate models: officers type plates
    track = GpsTrack.load(a.gps) if a.gps else None
    if track:
        print(f"GPS log: {len(track.fixes)} readings")
    if a.tiles:
        detector = TiledDetector(Detector(conf=0.3), tile=a.tiles, overlap=a.tiles // 5)
    tracker = Tracker(MOTOR)  # vehicles are tracked; riders are matched to them each frame
    rules = Rules(lanes, h, helmet=helmet, helmet_candidates=a.helmet_candidates > 0, checks_per_s=fps / a.every,
                  zones=zones, fps=fps, cabin_candidates=a.cabin_candidates > 0)
    budget: dict[tuple[str, int], int] = {}  # (kind, minute of video) -> candidates sent, to cap the model calls
    versions = {"detector": detector.version(), "runtime": getattr(detector, "base", detector).backend,
                "faces": "yunet-2023mar+head-fallback",
                "helmet": helmet.version if helmet else ("ai-candidates" if a.helmet_candidates else "off"), "rules": "v2",
                "cabin": "ai-candidates" if a.cabin_candidates else "off",
                "plates": plates.version if plates else "off"}

    OUT.mkdir(exist_ok=True)
    stem = a.video.stem
    writer = None if a.no_video else cv2.VideoWriter(str(OUT / f"{stem}-annotated.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps / a.every, (w, h))
    violations, frame_no, t0 = [], -1, time.time()
    token = os.environ.get("INGEST_TOKEN", "dev-ingest-token")
    base = os.environ.get("INGEST_URL", "http://localhost:8010")

    def settle(ended):
        for t in ended:
            for v in rules.finish(t):
                if v.extra.get("candidate"):
                    key = ("cabin" if v.extra.get("cabin") else "helmet", int(v.frame_index / fps // 60))
                    if budget.get(key, 0) >= (a.cabin_candidates if v.extra.get("cabin") else a.helmet_candidates):
                        continue
                    budget[key] = budget.get(key, 0) + 1
                at = when(v.frame_index)
                fix = track.at(at) if track else None
                rec = {"violation": v.violation, "track": v.track_id, "confidence": v.confidence,
                       "frame": v.frame_index, "at": at.isoformat(), **v.extra,
                       "box": [round(f(b["box"][i] for b in v.boxes)) for f, i in ((min, 0), (min, 1), (max, 2), (max, 3))]
                       if v.boxes else None, **({"gps": fix} if track else {})}
                if track and fix is None:
                    print(f"  (no GPS reading within 2 s of frame {v.frame_index}: its case cannot become a challan)")
                if a.post:
                    stamp = ({"source": "camera_checked", **json.loads(a.clock_check)} if a.clock_check
                             else clock.stamp())
                    plate, crop = None, None
                    if plates and v.boxes:
                        got, crop_img = plates(v.evidence, v.boxes[0]["box"])
                        if got:
                            plate = {"plate": got.text, "plate_confidence": got.confidence, "plate_reads": 1,
                                     "plate_raw": got.raw}
                            crop = cv2.imencode(".jpg", crop_img, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
                            rec["plate"] = got.text
                    rec["case"] = ingest.post(base, token, camera_id, v, at, a.video.name, versions, fix, stamp,
                                              plate, crop)
                violations.append(rec)
                print(f"  {v.violation:14s} track {v.track_id:4d}  conf {v.confidence:.2f}  frame {v.frame_index}"
                      + (f"  -> case {rec['case']['case_number']}" if a.post else ""))

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame_no += 1
        if frame_no % a.every:
            continue
        if a.max_seconds and frame_no / fps > a.max_seconds:
            break
        dets = detector(frame)
        people = [d for d in dets if d.label == "person"]
        cache: dict = {}

        def blurred():
            if "f" not in cache:
                cache["f"] = blur(frame, people)
            return cache["f"]

        active, ended = tracker.update(frame_no, dets)
        rules.observe(frame_no, blurred, active, dets, frame)
        settle(ended)
        if writer is None:
            continue

        view = blurred().copy()
        for d in dets:
            c = COLOUR.get(d.label, (5, 183, 242))
            x1, y1, x2, y2 = (int(v) for v in d.box)
            cv2.rectangle(view, (x1, y1), (x2, y2), c, 2)
        for t in active:
            if t.label == "motorcycle":
                x1, y1 = int(t.box[0]), int(t.box[1])
                n = t.data.get("riders", [0])[-1]
                cv2.putText(view, f"#{t.id} riders {n}", (x1, max(12, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
        for lane in lanes:
            pts = [(int(x), int(y)) for x, y in lane.polygon]
            for i in range(len(pts)):
                cv2.line(view, pts[i - 1], pts[i], (0, 200, 255), 1)
        writer.write(view)

    settle(tracker.flush())
    if writer:
        writer.release()
    secs = time.time() - t0
    (OUT / f"{stem}-violations.json").write_text(json.dumps(
        {"video": a.video.name, "camera_id": camera_id, "frames": frame_no + 1, "fps": fps, "processed_every": a.every,
         "seconds_taken": round(secs, 1), "model_versions": versions, "violations": violations}, indent=2))
    print(f"{frame_no + 1} frames in {secs:.0f}s; {len(violations)} violations. Helmet check: {versions['helmet']}.")
    print(f"See {OUT / (stem + '-annotated.mp4')}")


if __name__ == "__main__":
    main()
