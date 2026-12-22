"""Citizen reports: anyone can send, faces are blurred, only an officer in the area acts,
and the most that can happen is a warning."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta

import numpy as np
from PIL import Image

from app.api.v1 import reports as report_routes
from tests.conftest import login

PLATE = "JH01XX0003"


def photo_with_exif() -> bytes:
    rng = np.random.default_rng(1)
    img = Image.fromarray(rng.integers(0, 255, (480, 640, 3), dtype=np.uint8))
    exif = Image.Exif()
    exif[0x010F] = "SomePhoneMaker"  # Make
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


async def send(client, area, *, when=None, contact=None):
    meta = {"violation": "no_helmet", "area": area, "place": "Near the main market",
            "observed_at": (when or datetime.now(UTC) - timedelta(hours=1)).isoformat(), "plate": PLATE,
            "contact": contact}
    return await client.post("/api/v1/public/reports", data={"meta": json.dumps(meta)},
                             files=[("files", ("p.jpg", photo_with_exif(), "image/jpeg"))])


async def test_report_flow_ends_in_a_warning_not_a_challan(client, world):
    report_routes.reset_for_tests()
    r = await send(client, world["z1"], contact="9876543210")
    assert r.status_code == 201, r.text
    ref, key = r.json()["reference"], r.json()["key"]

    st = await client.post("/api/v1/public/reports/status", json={"reference": ref, "key": key})
    assert st.json()["status"] == "submitted"
    assert (await client.post("/api/v1/public/reports/status", json={"reference": ref, "key": "x"})).status_code == 404

    await login(client, world["users"]["z1"])
    rows = (await client.get("/api/v1/reports")).json()
    rid = next(x["id"] for x in rows if x["reference"] == ref)
    d = (await client.get(f"/api/v1/reports/{rid}")).json()
    assert "9876543210" not in json.dumps(d)  # the reporter's number is never shown

    frame = await client.get(f"/api/v1/reports/{rid}/frames/{d['frames'][0]['id']}")
    assert frame.status_code == 200
    assert b"SomePhoneMaker" not in frame.content  # EXIF gone

    # Warn needs a checked plate.
    assert (await client.post(f"/api/v1/reports/{rid}/decision", json={"decision": "warn"})).status_code == 409
    p = await client.post(f"/api/v1/reports/{rid}/plate", json={"plate": PLATE})
    assert p.json()["found"]
    w = await client.post(f"/api/v1/reports/{rid}/decision", json={"decision": "warn"})
    assert w.status_code == 200 and w.json()["warning"].startswith("W-")
    d = (await client.get(f"/api/v1/reports/{rid}")).json()
    assert "{owner}" in d["warning"]["text"] and "Sample Owner" not in d["warning"]["text"]
    assert "warning, not a fine" in d["warning"]["text"]
    client.cookies.clear()
    st = await client.post("/api/v1/public/reports/status", json={"reference": ref, "key": key})
    assert st.json()["status"] == "warning_prepared"


async def test_reports_are_limited_to_the_area(client, world):
    report_routes.reset_for_tests()
    r = await send(client, world["z1"])
    ref = r.json()["reference"]
    await login(client, world["users"]["z2"])
    assert ref not in [x["reference"] for x in (await client.get("/api/v1/reports")).json()]


async def test_report_rules(client, world):
    report_routes.reset_for_tests()
    assert (await send(client, "NOPE/X")).status_code == 422
    old = await send(client, world["z1"], when=datetime.now(UTC) - timedelta(days=9))
    assert old.status_code == 422
    for _ in range(10):
        last = await send(client, world["z1"])
    assert last.status_code == 429
