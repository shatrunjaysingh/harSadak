"""A camera's plate reads are hidden and measured until the camera has proven itself."""

from __future__ import annotations

import csv
import io
import json
import zipfile

from app.services import plate_reading
from tests.conftest import INGEST, jpeg, login

PLATE = "JH01XX0003"


async def send(client, camera, track, seed, read, conf=0.95):
    meta = {"camera_id": camera, "observed_at": "2026-12-22T10:00:00+05:30", "violation": "triple_riding",
            "confidence": 0.9, "track_id": track, "source_video": "p.mp4", "frame_index": 1,
            "boxes": [{"label": "motorcycle", "box": [100, 100, 300, 400], "score": 0.9}],
            "model_versions": {"detector": "test", "plates": "finder+reader"}, "plate": read,
            "plate_confidence": conf, "plate_reads": 3, "plate_raw": read}
    r = await client.post("/api/v1/ingest/detections", data={"meta": json.dumps(meta)}, headers=INGEST,
                          files={"frame": ("f.jpg", jpeg(seed), "image/jpeg"),
                                 "plate_crop": ("p.jpg", jpeg(seed + 500), "image/jpeg")})
    assert r.status_code == 201, r.text
    return r.json()["case_id"]


async def test_reads_stay_blind_until_the_camera_has_proven_itself(client, world, monkeypatch):
    monkeypatch.setattr(plate_reading, "TRUST_MIN", 3)
    monkeypatch.setattr(plate_reading, "BLIND_SHARE", 0.0)
    cam = world["cam2"]
    await login(client, world["users"]["z2"])

    # Shadow: the officer does not see the read until they have typed their own.
    ids = [await send(client, cam, f"pr{i}", 300 + i, PLATE) for i in range(3)]
    d = (await client.get(f"/api/v1/cases/{ids[0]}")).json()
    assert d["plate_read"] is None and d["status"] == "needs_plate"
    assert (await client.get(f"/api/v1/cases/{ids[0]}/plate-crop")).status_code == 404
    for cid in ids:
        await client.post(f"/api/v1/cases/{cid}/plate", json={"plate": PLATE})
    d = (await client.get(f"/api/v1/cases/{ids[0]}")).json()
    assert d["plate_read"]["match"] is True and d["plate_source"] == "officer"
    assert (await client.get(f"/api/v1/cases/{ids[0]}/plate-crop")).status_code == 200

    # Proven (3 of 3 here): a confident read is now filled in and looked up.
    s = (await client.get("/api/v1/results/plates")).json()
    mine = next(c for c in s["cameras"] if c["camera_id"] == cam)
    assert mine["trusted"] and mine["share"] == 1.0
    cid = await send(client, cam, "pr9", 309, PLATE)
    d = (await client.get(f"/api/v1/cases/{cid}")).json()
    assert d["plate_source"] == "vision" and d["status"] == "ready_for_review" and d["plate_read"]["blind"] is False
    # A doubtful read is still not filled in.
    low = await send(client, cam, "pr10", 310, PLATE, conf=0.6)
    assert (await client.get(f"/api/v1/cases/{low}")).json()["status"] == "needs_plate"

    # Wrong reads take the camera back to shadow by themselves.
    for i in range(3):
        cid = await send(client, cam, f"bad{i}", 320 + i, "JH01XX0009")
        await client.post(f"/api/v1/cases/{cid}/plate", json={"plate": PLATE})
    s = (await client.get("/api/v1/results/plates")).json()
    assert not next(c for c in s["cameras"] if c["camera_id"] == cam)["trusted"]

    # The checked plates and crops make a training set (state administrators only).
    assert (await client.get("/api/v1/results/plate-dataset")).status_code == 403
    await login(client, world["users"]["admin"])
    z = zipfile.ZipFile(io.BytesIO((await client.get("/api/v1/results/plate-dataset")).content))
    labels = list(csv.DictReader(io.StringIO(z.read("labels.csv").decode())))
    assert any(r["camera_id"] == cam and r["plate_text"] == PLATE for r in labels)
    assert all(r["image_path"] in z.namelist() for r in labels)
