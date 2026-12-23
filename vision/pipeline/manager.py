"""Run every connected camera from one command, on the server inside the control room
(or the depot) network:

    INGEST_URL=https://... INGEST_TOKEN=... uv run python -m pipeline.manager --depot /data/depot

Every minute it asks the server which cameras are switched on (Settings > Cameras,
"Connect"), and keeps one camera program (pipeline.live) running for each:

  * stream cameras (city CCTV through the control room's video system): records and
    checks the live stream;
  * depot cameras (our patrol vehicles, body cameras): watches DEPOT/<camera id>/, where
    the dock or the Wi-Fi copy at the depot puts each trip's files. The vehicle's GPS
    comes from the crew's phone, matched on the server.

A camera program that stops is restarted (waiting longer each time it fails again); a
camera switched off is stopped. Stream addresses are passed in the environment, never
on the command line, and never written to disk here.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

POLL_S = 60


@dataclass
class Running:
    spec: dict
    proc: subprocess.Popen | None = None
    started: float = 0.0
    failures: int = 0
    next_try: float = 0.0
    log: Path | None = None
    extra: list[str] = field(default_factory=list)


def fetch(base: str, token: str) -> list[dict] | None:
    try:
        r = httpx.get(f"{base}/api/v1/fleet/manager/cameras", headers={"Authorization": f"Bearer {token}"}, timeout=15)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        print(f"cannot reach the server ({type(e).__name__}); keeping cameras as they are", file=sys.stderr, flush=True)
        return None


def command(spec: dict, work: Path, depot: Path | None, per_second: float) -> tuple[list[str], dict] | None:
    """The camera program for one camera, or None if it cannot run here."""
    cfg = work / "cameras" / f"{spec['id']}.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(json.dumps({"camera_id": spec["id"], "lanes": spec.get("lanes") or [], "zones": spec.get("zones") or {},
                               "note": "written by the camera manager from the server's settings"}, indent=1))
    cmd = [sys.executable, "-m", "pipeline.live", "--camera", str(cfg), "--per-second", str(per_second),
           "--spool", str(work / "spool" / spec["id"])]
    env = {k: v for k, v in os.environ.items() if k != "CAMERA_STREAM"}
    if spec.get("ingest") == "depot":
        if depot is None:
            return None
        folder = depot / spec["id"]
        folder.mkdir(parents=True, exist_ok=True)
        cmd += ["--watch", str(folder), "--delete-processed"]
    else:
        if not spec.get("stream"):
            return None
        cmd += ["--stream"]
        env["CAMERA_STREAM"] = spec["stream"]
    return cmd, env


def stop(r: Running) -> None:
    if r.proc and r.proc.poll() is None:
        r.proc.send_signal(signal.SIGTERM)
        try:
            r.proc.wait(30)
        except subprocess.TimeoutExpired:
            r.proc.kill()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", type=Path, default=Path("managed"), help="camera files, pieces and logs (default ./managed)")
    ap.add_argument("--depot", type=Path, help="folder with one sub-folder per vehicle or body camera")
    ap.add_argument("--per-second", type=float, default=6)
    ap.add_argument("--max-cameras", type=int, default=0, help="run at most this many (0: no limit)")
    a = ap.parse_args()
    base = os.environ.get("INGEST_URL", "http://localhost:8010").rstrip("/")
    token = os.environ.get("INGEST_TOKEN", "dev-ingest-token")
    (a.work / "logs").mkdir(parents=True, exist_ok=True)
    running: dict[str, Running] = {}
    quit_now = False

    def on_signal(*_: object) -> None:
        nonlocal quit_now
        quit_now = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    print(f"Camera manager: asking {base} every {POLL_S} s which cameras to run. Ctrl-C to stop.", flush=True)
    last_poll = 0.0
    while not quit_now:
        now = time.monotonic()
        if now - last_poll >= POLL_S or not last_poll:
            last_poll = now
            specs = fetch(base, token)
            if specs is not None:
                if a.max_cameras:
                    specs = specs[: a.max_cameras]
                wanted = {s["id"]: s for s in specs}
                for cid in list(running):
                    if cid not in wanted or wanted[cid] != running[cid].spec:
                        why = "switched off" if cid not in wanted else "settings changed"
                        print(f"{cid}: {why}; stopping", flush=True)
                        stop(running.pop(cid))
                for cid, s in wanted.items():
                    running.setdefault(cid, Running(spec=s, log=a.work / "logs" / f"{cid}.log"))
        for cid, r in running.items():
            if r.proc and r.proc.poll() is None:
                if r.failures and time.monotonic() - r.started > 600:
                    r.failures = 0  # ran 10 minutes: healthy again
                continue
            if r.proc is not None:  # it stopped
                r.failures += 1
                wait = min(2 ** r.failures * 5, 600)
                r.next_try = time.monotonic() + wait
                print(f"{cid}: camera program stopped (exit {r.proc.returncode}); restarting in {wait} s. "
                      f"See {r.log}", flush=True)
                r.proc = None
            if time.monotonic() < r.next_try:
                continue
            made = command(r.spec, a.work, a.depot, a.per_second)
            if made is None:
                if not r.failures:
                    print(f"{cid}: cannot run here (no stream address, or a depot camera without --depot)", flush=True)
                r.failures, r.next_try = max(r.failures, 1), time.monotonic() + 600
                continue
            cmd, env = made
            with open(r.log, "a") as log:
                r.proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                          cwd=Path(__file__).resolve().parent.parent)
            r.started = time.monotonic()
            print(f"{cid}: running ({r.spec.get('ingest')})", flush=True)
        time.sleep(1)
    print("Stopping all cameras ...", flush=True)
    for r in running.values():
        stop(r)


if __name__ == "__main__":
    main()
