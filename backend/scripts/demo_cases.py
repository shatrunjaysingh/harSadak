"""Post a handful of synthetic cases through the real ingest API, so the screens have
something to show before any footage exists. The frames are drawn, not filmed, and say so.

    uv run python -m scripts.demo_cases [base_url]
"""

from __future__ import annotations

import io
import json
import random
import sys
from datetime import datetime, timedelta, timezone

import httpx
from PIL import Image, ImageDraw

from app.config import settings

IST = timezone(timedelta(hours=5, minutes=30))


def frame(seed: int, riders: int, helmets: int) -> tuple[bytes, list[dict]]:
    rnd = random.Random(seed)
    W, H = 1280, 720
    im = Image.new("RGB", (W, H), (88, 96, 104))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 250], fill=(168, 186, 200))  # sky
    d.polygon([(520, 250), (760, 250), (1180, H), (100, H)], fill=(60, 62, 66))  # road
    for y in range(270, H, 70):
        d.rectangle([636, y, 644, y + 34], fill=(230, 190, 40))
    x0 = rnd.randint(300, 640)
    y0 = 330
    bike = [x0, y0 + 120, x0 + 260, y0 + 330]
    d.ellipse([x0 + 10, y0 + 250, x0 + 90, y0 + 330], outline=(20, 20, 20), width=10)
    d.ellipse([x0 + 170, y0 + 250, x0 + 250, y0 + 330], outline=(20, 20, 20), width=10)
    d.rectangle([x0 + 60, y0 + 210, x0 + 200, y0 + 260], fill=(150, 20, 20))
    boxes = [{"label": "motorcycle", "box": bike, "score": round(rnd.uniform(0.86, 0.97), 2)}]
    for i in range(riders):
        cx = x0 + 70 + i * 55
        d.rectangle([cx - 18, y0 + 90, cx + 18, y0 + 215], fill=(40 + i * 30, 70, 120))
        helmet = i < helmets
        d.ellipse([cx - 22, y0 + 40, cx + 22, y0 + 92], fill=(30, 30, 30) if helmet else (196, 150, 120))
        boxes.append({"label": "helmet" if helmet else "no_helmet", "box": [cx - 26, y0 + 36, cx + 26, y0 + 96],
                      "score": round(rnd.uniform(0.7, 0.95), 2)})
    d.rectangle([x0 + 100, y0 + 270, x0 + 170, y0 + 292], fill=(250, 250, 250))
    d.text((8, 8), "SYNTHETIC DEMO FRAME - drawn, not filmed", fill=(20, 20, 20))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue(), boxes


CASES = [
    ("DEMO-RNC-Z1-01", "no_helmet", 2, 1, 0.93),
    ("DEMO-RNC-Z1-01", "triple_riding", 3, 3, 0.88),
    ("DEMO-RNC-Z1-01", "no_helmet", 1, 0, 0.71),
    ("DEMO-RNC-Z2-01", "no_helmet", 2, 0, 0.95),
    ("DEMO-RNC-Z2-01", "triple_riding", 3, 1, 0.64),
    ("DEMO-DHN-Z1-01", "no_helmet", 1, 0, 0.9),
    ("DEMO-ESB-Z1-01", "triple_riding", 3, 0, 0.86),
    ("DEMO-ESB-Z1-01", "no_helmet", 2, 1, 0.9),
    ("DEMO-ESB-Z2-01", "no_helmet", 1, 0, 0.82),
    ("DEMO-ESB-MU-01", "triple_riding", 3, 1, 0.87),   # patrol vehicle, good GPS
    ("DEMO-ESB-MU-01", "triple_riding", 3, 0, 0.8),    # patrol vehicle, poor GPS: location uncertain
]

# Demo GPS for the patrol vehicle camera (invented positions along a Jamshedpur road).
GPS_ACCURACY = {"DEMO-ESB-MU-01": [6.0, 48.0]}


def main(base: str, only: str = "") -> None:
    now = datetime.now(IST)
    with httpx.Client(base_url=base, headers={"Authorization": f"Bearer {settings.ingest_token}"}) as c:
        for n, (cam, violation, riders, helmets, conf) in enumerate(CASES):
            if only and not cam.startswith(only):
                continue
            for k in range(2):  # two frames of the same vehicle
                jpg, boxes = frame(n * 10 + k, riders, helmets)
                at = now - timedelta(minutes=40 * n - k)
                gps = None
                if cam in GPS_ACCURACY:
                    acc = GPS_ACCURACY[cam][[c for c in CASES if c[0] == cam].index(CASES[n])]
                    gps = {"lat": round(22.80020 + n * 0.0004, 6), "lon": round(86.19010 + k * 0.0001, 6),
                           "accuracy_m": acc, "at": at.isoformat(), "speed_kmh": 28.0, "heading_deg": 85.0}
                meta = {"camera_id": cam, "observed_at": at.isoformat(), "gps": gps,
                        "violation": violation, "confidence": conf, "track_id": f"demo-{n}",
                        "source_video": "synthetic-demo", "frame_index": 100 + k * 6, "boxes": boxes,
                        "model_versions": {"detector": "synthetic-demo"}}
                r = c.post("/api/v1/ingest/detections", data={"meta": json.dumps(meta)},
                           files={"frame": ("frame.jpg", jpg, "image/jpeg")})
                r.raise_for_status()
    print("Posted the synthetic cases" + (f" for {only}." if only else "."))


if __name__ == "__main__":
    # uv run python -m scripts.demo_cases [BASE_URL] [CAMERA_PREFIX, e.g. DEMO-ESB]
    main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8010", sys.argv[2] if len(sys.argv) > 2 else "")
