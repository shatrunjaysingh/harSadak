"""Where it happened, for court: surveyed cameras, per-frame GPS for mobile ones,
and no challan when the place is uncertain."""

from __future__ import annotations

import re
import zlib
from datetime import datetime, timedelta

from tests.conftest import ingest, login

PLATE = "JH01XX0006"
AT = datetime.fromisoformat("2026-12-22T10:00:00+05:30")


def gps(acc=6.0, gap_s=0.4, **k):
    return {"lat": 22.797021, "lon": 86.183012, "accuracy_m": acc, "at": (AT + timedelta(seconds=gap_s)).isoformat(),
            "speed_kmh": 32.0, "heading_deg": 271.0, **k}


async def try_approve(client, world, camera, track, seed, g=None):
    c = await ingest(client, camera, track=track, seed=seed, gps=g)
    await login(client, world["users"]["z1"])
    await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": PLATE})
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    return d, r


def pdf_text(data: bytes) -> str:
    """The text drawn on the pages (reportlab streams are ASCII85 then Flate encoded)."""
    import base64

    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1).strip()
        try:
            if raw.endswith(b"~>"):
                raw = base64.a85decode(raw.removeprefix(b"<~")[:-2])
            out.append(zlib.decompress(raw).decode("latin-1"))
        except (ValueError, zlib.error):
            continue
    return "".join(out)


async def test_surveyed_camera_puts_its_position_on_the_challan(client, world):
    d, r = await try_approve(client, world, world["cam1"], "loc1", 70)
    assert d["location"]["status"] == "ok" and d["location"]["source"] == "camera_survey"
    assert r.status_code == 200, r.text
    pdf = await client.get(f"/api/v1/challans/{r.json()['challan']['id']}/pdf")
    text = pdf_text(pdf.content)
    assert "23.364120 N, 85.326010 E" in text and "Surveyed position of camera" in text


async def test_unsurveyed_camera_cannot_produce_a_challan(client, world):
    d, r = await try_approve(client, world, world["unsurveyed"], "loc2", 71)
    assert d["location"]["status"] == "uncertain"
    assert r.status_code == 409 and "not certain enough" in r.json()["detail"]


async def test_mobile_camera_needs_good_gps_for_that_frame(client, world):
    d, r = await try_approve(client, world, world["mobile"], "loc3", 72, gps())
    assert d["location"]["source"] == "device_gps" and d["location"]["accuracy_m"] == 6.0
    assert r.status_code == 200, r.text
    for track, g, why in (("loc4", gps(acc=45), "accuracy"), ("loc5", gps(gap_s=20), "away from"), ("loc6", None, "no GPS")):
        d, r = await try_approve(client, world, world["mobile"], track, 73, g)
        assert r.status_code == 409 and why in " ".join(d["location"]["problems"]), (track, d["location"])


async def test_survey_is_recorded_and_never_moves_old_cases(client, world):
    d, _ = await try_approve(client, world, world["cam1"], "loc7", 74)
    await login(client, world["users"]["z1"])
    body = {"lat": 23.3700, "lon": 85.3300, "accuracy_m": 4, "heading_deg": 90, "road": "Main Road"}
    assert (await client.put(f"/api/v1/cameras/{world['cam1']}/location", json=body)).status_code == 403
    await login(client, world["users"]["dadmin"])
    assert (await client.put(f"/api/v1/cameras/{world['cam1']}/location", json={**body, "accuracy_m": 40})).status_code == 422
    assert (await client.put(f"/api/v1/cameras/{world['mobile']}/location", json=body)).status_code == 409
    r = await client.put(f"/api/v1/cameras/{world['cam1']}/location", json=body)
    assert r.status_code == 200 and r.json()["surveyed_by"]
    await login(client, world["users"]["z1"])
    old = (await client.get(f"/api/v1/cases/{d['id']}")).json()["location"]
    assert (old["lat"], old["lon"]) == (23.36412, 85.32601)  # the case keeps where it was recorded
    cams = {c["id"]: c for c in (await client.get("/api/v1/cameras")).json()}
    assert cams[world["cam1"]]["lat"] == 23.37 and cams[world["mobile"]]["location_status"] == "per_frame_gps"
