"""Run a camera all day.

Live stream (a pole camera, an NVR channel, a vehicle camera on the network):

    uv run python -m pipeline.live --camera cameras/jsr-z1-01.json --stream "rtsp://USER:PASS@10.0.0.5:554/1"

  records the stream in 10-minute pieces, each frame stamped with the moment it
  arrived by this computer's clock (checked against the national time server), and
  processes each piece as soon as it is complete. If the stream drops it reconnects,
  waiting 2 s, then 4, 8 ... up to 60 s. Put the stream address in the CAMERA_STREAM
  environment variable rather than on the command line, so the password is not in
  the process list.

Files (memory cards, NVR exports, a bodycam's dock):

    uv run python -m pipeline.live --camera cameras/jsr-veh-03.json --watch /data/incoming/veh-03 [--gps-dir ...]

  processes each video once it has stopped growing, in time order, and remembers what
  it has done (.processed.json in the folder), so it can be stopped and restarted.

Either way it reports to the server every minute (the Camera health screen): is the
stream up, how much video is waiting, the clock check, recent errors.

What is kept: a piece of video that produced a case is kept KEEP_DAYS (default 30)
for the court; other pieces are deleted once processed. Evidence frames are stored by
the server, with faces blurred.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import httpx

# Streams over TCP (no torn frames on a lossy link) and a 10 s limit, so a camera that
# vanishes is noticed and reconnected instead of hanging the reader. Set before cv2 loads.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|timeout;10000000")
import cv2  # noqa: E402

from .clock import Clock

IST = timezone(timedelta(hours=5, minutes=30))
VIDEO = {".mp4", ".avi", ".mkv", ".mov", ".ts"}
STABLE_S = 30            # a file that has not grown for this long is complete
SOFTWARE = "vision-live 0.1"
NAME_TIME = re.compile(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})[T_ -]?(\d{2})[-_:]?(\d{2})[-_:]?(\d{2})")


class Status:
    """Shared between the recorder, the processor and the heartbeat."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.stream_ok: bool | None = None
        self.last_frame_at: str | None = None
        self.last_file: str | None = None
        self.errors: deque[str] = deque(maxlen=5)
        self.pending: list[Path] = []
        self.oldest_pending: datetime | None = None
        self.stop = threading.Event()

    def error(self, msg: str) -> None:
        stamp = datetime.now(IST).strftime("%H:%M")
        with self.lock:
            self.errors.append(f"{stamp} {msg}"[:200])
        print(f"[{stamp}] {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- the recorder

def record(source: str, spool: Path, segment_s: int, status: Status, pace: bool) -> None:
    """Reads the stream and writes SEGMENT.mp4 plus SEGMENT.times (arrival time of each frame, ms)."""
    backoff = 2
    while not status.stop.is_set():
        cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG) if "://" in source else cv2.VideoCapture(source)
        if not cap.isOpened():
            status.stream_ok = False
            status.error(f"cannot open the stream; trying again in {backoff} s")
            status.stop.wait(backoff)
            backoff = min(backoff * 2, 60)
            continue
        status.stream_ok, backoff = True, 2
        fps = cap.get(cv2.CAP_PROP_FPS)
        fps = fps if 1 <= fps <= 60 else 25
        writer = times = None
        seg_start = 0.0
        name = ""
        failures = 0
        while not status.stop.is_set():
            ok, frame = cap.read()
            now = time.time()
            if not ok and pace:
                status.stop.set()  # the test file ended
                break
            if not ok:
                failures += 1
                if failures < 25:
                    continue
                status.stream_ok = False
                status.error("the stream stopped sending frames; reconnecting")
                break
            failures = 0
            if writer is None or now - seg_start >= segment_s:
                if writer is not None:
                    _close(writer, times, spool, name)
                seg_start = now
                name = datetime.fromtimestamp(now, UTC).strftime("%Y%m%dT%H%M%SZ")
                h, w = frame.shape[:2]
                writer = cv2.VideoWriter(str(spool / f"{name}.part.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
                times = open(spool / f"{name}.part.times", "w")  # noqa: SIM115 - closed in _close
            writer.write(frame)
            times.write(f"{int(now * 1000)}\n")
            status.last_frame_at = datetime.fromtimestamp(now, UTC).isoformat(timespec="seconds")
            if pace:  # a file standing in for a camera: play it at its own speed
                time.sleep(max(0.0, 1 / fps - (time.time() - now)))
        if writer is not None:
            _close(writer, times, spool, name)
        cap.release()


def _close(writer, times, spool: Path, name: str) -> None:
    writer.release()
    times.close()
    # Renamed only when complete, so the processor never reads a half-written piece.
    (spool / f"{name}.part.times").rename(spool / f"{name}.times")
    (spool / f"{name}.part.mp4").rename(spool / f"{name}.mp4")


# ---------------------------------------------------------------- the processor

def start_time(path: Path) -> tuple[datetime, str]:
    """When the video started, and whose clock says so."""
    if path.with_suffix(".times").exists():
        first = path.with_suffix(".times").open().readline().strip()
        return datetime.fromtimestamp(int(first) / 1000, IST), "receiver"
    m = NAME_TIME.search(path.stem)
    if m:
        t = datetime(*(int(x) for x in m.groups()))
        return (t.replace(tzinfo=UTC) if path.stem.endswith("Z") else t.replace(tzinfo=IST)), "camera_name"
    return datetime.fromtimestamp(path.stat().st_mtime, IST), "camera_file"


def ready(folder: Path, done: set[str]) -> list[Path]:
    now = time.time()
    files = [p for p in folder.iterdir() if p.suffix.lower() in VIDEO and ".part" not in p.name
             and p.name not in done and not p.name.startswith(".")]
    return sorted((p for p in files if now - p.stat().st_mtime > (0 if p.with_suffix(".times").exists() else STABLE_S)),
                  key=lambda p: start_time(p)[0])


def process(folder: Path, args, status: Status) -> None:
    state_file = folder / ".processed.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {"done": {}}
    keep = Path(args.keep_dir) if args.keep_dir else folder / "kept"
    while not status.stop.is_set() or (args.stream and status.pending):
        files = ready(folder, set(state["done"]))
        with status.lock:
            status.pending = files
            status.oldest_pending = start_time(files[0])[0] if files else None
        if not files:
            if status.stop.is_set():
                break
            status.stop.wait(5)
            continue
        video = files[0]
        started, source = start_time(video)
        gps = _gps_for(video, args.gps_dir)
        cmd = [sys.executable, "-m", "pipeline.run", str(video), "--camera", args.camera, "--post", "--no-video",
               "--every", str(args.every), "--start", started.isoformat(), "--clock-source", source]
        if args.tiles:
            cmd += ["--tiles", str(args.tiles)]
        if gps:
            cmd += ["--gps", str(gps)]
        t0 = time.time()
        r = subprocess.run(cmd, cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        found = _violations(video)
        if r.returncode != 0:
            status.error(f"{video.name}: processing failed ({(r.stderr.strip().splitlines() or ['?'])[-1][:120]})")
            state["done"][video.name] = {"error": True, "at": datetime.now(UTC).isoformat(timespec="seconds")}
        else:
            state["done"][video.name] = {"cases": found, "seconds": round(time.time() - t0)}
            print(f"[{datetime.now(IST):%H:%M}] {video.name}: {found} case(s) in {time.time() - t0:.0f} s", flush=True)
        status.last_file = video.name
        state_file.write_text(json.dumps(state, indent=1))
        _tidy(video, found, keep, args)


def _gps_for(video: Path, gps_dir: str | None) -> Path | None:
    if not gps_dir:
        return None
    logs = sorted(Path(gps_dir).glob("*.gpx")) + sorted(Path(gps_dir).glob("*.csv"))
    return logs[-1] if logs else None


def _violations(video: Path) -> int:
    out = Path(__file__).resolve().parents[1] / "out" / f"{video.stem}-violations.json"
    try:
        return len(json.loads(out.read_text())["violations"])
    except (OSError, ValueError, KeyError):
        return 0


def _tidy(video: Path, found: int, keep: Path, args) -> None:
    """Keep a piece that produced a case (for court); delete the rest when it was ours to delete."""
    times = video.with_suffix(".times")
    if found:
        keep.mkdir(exist_ok=True)
        video.rename(keep / video.name)
        if times.exists():
            times.rename(keep / times.name)
    elif args.stream or args.delete_processed:
        video.unlink(missing_ok=True)
        times.unlink(missing_ok=True)
    cutoff = time.time() - args.keep_days * 86400
    if keep.exists():
        for old in keep.iterdir():
            if old.stat().st_mtime < cutoff:
                old.unlink(missing_ok=True)


# ---------------------------------------------------------------- the heartbeat

def heartbeat(camera_id: str, status: Status, clock: Clock, source: str, every_s: int = 60) -> None:
    base = os.environ.get("INGEST_URL", "http://localhost:8010")
    token = os.environ.get("INGEST_TOKEN", "dev-ingest-token")
    while True:
        stopping = status.stop.is_set()
        with status.lock:
            oldest = status.oldest_pending
            beat = {"camera_id": camera_id, "status": "stopped" if stopping else "running", "stream_ok": status.stream_ok, "source": source,
                    "last_frame_at": status.last_frame_at, "last_file": status.last_file,
                    "pending_files": len(status.pending),
                    "backlog_s": round((datetime.now(UTC) - oldest).total_seconds()) if oldest else 0,
                    "errors": list(status.errors), "software": SOFTWARE}
        beat["clock"] = clock.stamp("receiver")
        try:
            r = httpx.post(f"{base}/api/v1/ingest/heartbeat", json=beat,
                           headers={"Authorization": f"Bearer {token}"}, timeout=10)
            if r.status_code >= 400:
                print(f"heartbeat refused: {r.status_code} {r.text[:120]}", file=sys.stderr, flush=True)
        except httpx.HTTPError as e:
            print(f"heartbeat not delivered: {type(e).__name__}", file=sys.stderr, flush=True)
        if stopping:
            return
        status.stop.wait(every_s)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--camera", required=True, help="camera file (cameras/*.json)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--stream", nargs="?", const="env", help="stream address, or leave empty to read CAMERA_STREAM")
    src.add_argument("--watch", type=Path, help="folder where video files arrive")
    ap.add_argument("--spool", type=Path, help="where live pieces are written (default: spool/<camera>)")
    ap.add_argument("--segment", type=int, default=600, help="seconds per piece (default 600)")
    ap.add_argument("--every", type=int, default=4,
                    help="check every Nth frame (default 4: at 25 fps, as accurate as 2 in tests, twice as fast; 5 lost cases)")
    ap.add_argument("--tiles", type=int, default=0)
    ap.add_argument("--gps-dir", help="watch mode, vehicle cameras: folder of GPS logs from the same trip")
    ap.add_argument("--keep-dir", help="where pieces with cases are kept (default: <folder>/kept)")
    ap.add_argument("--keep-days", type=int, default=int(os.environ.get("KEEP_DAYS", "30")))
    ap.add_argument("--delete-processed", action="store_true", help="watch mode: delete files with no case")
    ap.add_argument("--pace", action="store_true", help="testing: play a video file as if it were a live camera")
    args = ap.parse_args()

    import signal

    def _stop(*_):  # systemd, docker and launchd stop programs with SIGTERM
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    camera_id = json.loads(Path(args.camera).read_text())["camera_id"]
    status, clock = Status(), Clock("receiver")
    c = clock.check()
    print(f"Clock: {'%+.0f ms against %s' % (c['offset_ms'], c['ntp_server']) if c else 'time server not reachable: ' + str(clock.error)}")
    if c and abs(c["offset_ms"]) > 1000:
        print("WARNING: this computer's clock is more than 1 s off. Turn on automatic time (NTP) before recording.")

    if args.stream:
        source = os.environ.get("CAMERA_STREAM", "") if args.stream == "env" else args.stream
        if not source:
            raise SystemExit("Set CAMERA_STREAM or give --stream ADDRESS.")
        from urllib.parse import urlsplit

        u = urlsplit(source)
        shown = f"{u.scheme}://{u.hostname}" if u.hostname else Path(source).name  # never the password
        folder = args.spool or Path(__file__).resolve().parents[1] / "spool" / camera_id
        folder.mkdir(parents=True, exist_ok=True)
        threading.Thread(target=record, args=(source, folder, args.segment, status, args.pace), daemon=True).start()
        source = shown
    else:
        source = f"folder {args.watch.name}"
        folder = args.watch
        status.stream_ok = None
    beat = threading.Thread(target=heartbeat, args=(camera_id, status, clock, source))
    beat.start()
    print(f"Running for {camera_id}. Ctrl-C to stop.", flush=True)
    try:
        process(folder, args, status)
    except KeyboardInterrupt:
        pass
    finally:
        status.stop.set()
        beat.join(timeout=15)  # tell the server we stopped on purpose


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:  # stopped while starting: nothing was reported yet
        sys.exit(0)
