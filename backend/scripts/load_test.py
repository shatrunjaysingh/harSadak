"""Load test: many cameras sending while officers review, against a running API.

    # once: an empty database whose name contains "load", migrated
    createdb traffic_load && DATABASE_URL=postgresql+asyncpg://localhost/traffic_load .venv/bin/alembic upgrade head
    # an API on it (any port), then:
    DATABASE_URL=postgresql+asyncpg://localhost/traffic_load .venv/bin/python -m scripts.load_test \\
        --api http://127.0.0.1:8020 --cameras 60 --per-minute 6 --officers 10 --minutes 3

It refuses any database whose name does not contain "load": it adds cameras, officers
and hundreds of cases. Officers get random passwords held in memory only.

Each camera sends a 1280 x 720 JPEG detection every 60/per-minute seconds; one in three
adds a frame to its last case, as a track seen again does. Each officer signs in, lists
the open cases, opens one, looks at its frame, and waits a few seconds, like a reviewer.
At the end: latency per kind of request (median, 95th, 99th percentile), errors, and
the database and evidence growth, scaled to a day per camera for sizing the server.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import secrets
import statistics
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import cv2
import httpx
import numpy as np
from sqlalchemy import select, text

from app.config import settings
from app.core.security import hash_password
from app.db import SessionLocal
from app.models import Camera, Jurisdiction, Officer

STATE, DIST = "LT", "LT/D1"
LANES = [{"polygon": [[0, 0], [1, 0], [1, 1], [0, 1]], "direction": [0, 1]}]


_FRAMES: list[bytes] = []


def frame(seed: int) -> bytes:
    """One of 16 pre-drawn pictures with a unique tail, so each upload is a new file but the
    load generator does not spend the laptop's CPU drawing (JPEG readers ignore bytes after the end)."""
    if not _FRAMES:
        _FRAMES.extend(_draw(k) for k in range(16))
    return _FRAMES[seed % 16] + seed.to_bytes(8, "big")


def _draw(seed: int) -> bytes:
    """A road-like picture: gradient, shapes and noise, so JPEG size and face search cost are realistic."""
    rng = np.random.default_rng(seed)
    img = np.zeros((720, 1280, 3), np.uint8)
    img[:] = np.linspace(60, 170, 1280, dtype=np.uint8)[None, :, None]
    for _ in range(25):
        x, y = int(rng.integers(0, 1200)), int(rng.integers(200, 680))
        cv2.rectangle(img, (x, y), (x + int(rng.integers(30, 220)), y + int(rng.integers(20, 160))),
                      tuple(int(c) for c in rng.integers(0, 255, 3)), -1)
    img = cv2.add(img, rng.integers(0, 30, img.shape, dtype=np.uint8))
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


async def setup(cameras: int, officers: int) -> list[tuple[str, str]]:
    name = settings.database_url.rsplit("/", 1)[-1]
    if "load" not in name:
        raise SystemExit(f"Refusing: the database is {name!r}. Use one whose name contains 'load'.")
    zones = max(1, cameras // 20)
    creds = []
    async with SessionLocal() as db:
        for path, level in [(STATE, "state"), (DIST, "district")] + [(f"{DIST}/Z{z}", "zone") for z in range(zones)]:
            if await db.get(Jurisdiction, path) is None:
                db.add(Jurisdiction(path=path, name=path, level=level))
        for i in range(cameras):
            cid = f"CAM-LT-{i:03d}"
            if await db.get(Camera, cid) is None:
                db.add(Camera(id=cid, name=f"load {i}", place=f"Load test junction {i}", jurisdiction_path=f"{DIST}/Z{i % zones}",
                              lanes=LANES, lat=23.36 + i * 1e-4, lon=85.33, location_accuracy_m=5.0, surveyed_at=datetime.now(UTC)))
        for i in range(officers):
            user, pw = f"load.reviewer{i}", secrets.token_urlsafe(18)
            o = (await db.execute(select(Officer).where(Officer.username == user))).scalar_one_or_none()
            if o is None:
                o = Officer(username=user, full_name=f"Load reviewer {i}", designation="SI", badge_no=f"LT-{i}",
                            role="reviewer", jurisdiction_path=f"{DIST}/Z{i % zones}")
                db.add(o)
            o.password_hash, o.active = hash_password(pw), True
            creds.append((user, pw))
        await db.commit()
    return creds


class Stats:
    def __init__(self) -> None:
        self.ms: dict[str, list[float]] = defaultdict(list)
        self.errors: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        self.delivered = 0

    async def timed(self, kind: str, coro):
        t = time.perf_counter()
        try:
            r = await coro
        except httpx.HTTPError as e:
            self.errors[kind][0] += 1
            self.ms[kind].append((time.perf_counter() - t) * 1000)
            return type("Failed", (), {"status_code": 0, "json": staticmethod(lambda: {}), "error": str(e)})()
        self.ms[kind].append((time.perf_counter() - t) * 1000)
        if r.status_code >= 400:
            self.errors[kind][r.status_code] += 1
        return r

    def summary(self, seconds: float) -> dict:
        out = {}
        for kind, v in sorted(self.ms.items()):
            q = statistics.quantiles(v, n=100) if len(v) >= 2 else v * 99
            out[kind] = {"requests": len(v), "per_s": round(len(v) / seconds, 2), "p50_ms": round(statistics.median(v)),
                         "p95_ms": round(q[94]), "p99_ms": round(q[98]), "max_ms": round(max(v)),
                         "errors": dict(self.errors.get(kind, {}))}
        return out


async def camera(api: str, token: str, i: int, per_minute: float, until: float, stats: Stats) -> None:
    gap = 60 / per_minute
    await asyncio.sleep(random.random() * gap)  # cameras do not all start on the same second
    n, track = 0, None
    async with httpx.AsyncClient(base_url=api, timeout=60, headers={"Authorization": f"Bearer {token}"}) as c:
        while time.monotonic() < until:
            n += 1
            if track is None or random.random() > 1 / 3:
                track = f"lt{i}-{n}"
            meta = {"camera_id": f"CAM-LT-{i:03d}", "observed_at": datetime.now(UTC).isoformat(), "violation": "no_helmet",
                    "confidence": 0.9, "track_id": track, "source_video": "load.mp4", "frame_index": n,
                    "boxes": [{"label": "motorcycle", "box": [400, 300, 650, 620], "score": 0.9}],
                    "model_versions": {"detector": "load"}, "extra": {}}
            data = frame(i * 100_000 + n)
            for _ in range(6):  # as the camera software does (vision pipeline/ingest.py): busy -> send again
                r = await stats.timed("camera: send detection", c.post(
                    "/api/v1/ingest/detections", data={"meta": json.dumps(meta)}, files={"frame": ("f.jpg", data, "image/jpeg")}))
                if r.status_code != 503:
                    stats.delivered += r.status_code == 201
                    break
                await asyncio.sleep(float(r.headers.get("Retry-After", "10")))
            await asyncio.sleep(gap)


async def reviewer(api: str, user: str, pw: str, until: float, stats: Stats) -> None:
    async with httpx.AsyncClient(base_url=api, timeout=60) as c:
        r = await stats.timed("officer: sign in", c.post("/api/v1/auth/login", json={"username": user, "password": pw}))
        if r.status_code != 200:
            return
        while time.monotonic() < until:
            r = await stats.timed("officer: list cases", c.get("/api/v1/cases?status=needs_plate,ready_for_review&limit=100"))
            rows = r.json() if r.status_code == 200 else []
            if rows:
                case = random.choice(rows)
                d = await stats.timed("officer: open case", c.get(f"/api/v1/cases/{case['id']}"))
                if d.status_code == 200 and d.json().get("detections"):
                    fid = d.json()["detections"][0]["frame"]["id"]
                    await stats.timed("officer: view frame", c.get(f"/api/v1/evidence/{fid}"))
            await asyncio.sleep(random.uniform(3, 8))  # looking at the picture


async def sizes() -> tuple[int, int]:
    async with SessionLocal() as db:
        dbb = (await db.execute(text("select pg_database_size(current_database())"))).scalar_one()
    root = Path(settings.evidence_dir)
    ev = sum(f.stat().st_size for f in root.rglob("*") if f.is_file()) if root.exists() else 0
    return dbb, ev


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://127.0.0.1:8020")
    ap.add_argument("--cameras", type=int, default=60)
    ap.add_argument("--per-minute", type=float, default=6, help="detections per camera per minute")
    ap.add_argument("--officers", type=int, default=10)
    ap.add_argument("--minutes", type=float, default=3)
    ap.add_argument("--token", default=os.environ.get("INGEST_TOKEN", settings.ingest_token))
    a = ap.parse_args()

    creds = await setup(a.cameras, a.officers)
    db0, ev0 = await sizes()
    stats = Stats()
    start = time.monotonic()
    until = start + a.minutes * 60
    await asyncio.gather(*(camera(a.api, a.token, i, a.per_minute, until, stats) for i in range(a.cameras)),
                         *(reviewer(a.api, u, p, until, stats) for u, p in creds))
    seconds = time.monotonic() - start
    db1, ev1 = await sizes()
    sent = stats.delivered
    per_det = ((db1 - db0) + (ev1 - ev0)) / max(1, sent)
    result = {
        "setup": {"cameras": a.cameras, "per_camera_per_minute": a.per_minute, "officers": a.officers,
                  "seconds": round(seconds)},
        "requests": stats.summary(seconds),
        "detections_stored": stats.delivered,
        "detections_stored_per_s": round(stats.delivered / seconds, 2),
        "growth": {"database_mb": round((db1 - db0) / 1e6, 1), "evidence_mb": round((ev1 - ev0) / 1e6, 1),
                   "kb_per_detection": round(per_det / 1e3, 1),
                   "gb_per_camera_per_day_at_this_rate": round(per_det * a.per_minute * 60 * 24 / 1e9, 2)},
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
