"""Live operation: the time of each frame, GPS streamed from the vehicle, camera health."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.conftest import INGEST, ingest, login
from tests.test_location import PLATE, pdf_text

NOW = datetime.now(UTC).replace(microsecond=0)


def clock(offset_ms, checked=NOW):
    return {"source": "receiver", "ntp_server": "samay1.nic.in", "offset_ms": offset_ms, "checked_at": checked.isoformat()}


async def approve(client, world, case_id):
    await login(client, world["users"]["z1"])
    await client.post(f"/api/v1/cases/{case_id}/plate", json={"plate": PLATE})
    d = (await client.get(f"/api/v1/cases/{case_id}")).json()
    r = await client.post(f"/api/v1/cases/{case_id}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    return d, r


async def test_the_challan_says_how_the_time_was_kept(client, world):
    c = await ingest(client, world["cam1"], track="clk1", seed=81, clock=clock(140), observed_at=NOW.isoformat())
    d, r = await approve(client, world, c["case_id"])
    assert d["time_source"]["status"] == "ok"
    assert r.status_code == 200, r.text
    text = pdf_text((await client.get(f"/api/v1/challans/{r.json()['challan']['id']}/pdf")).content)
    assert "samay1.nic.in" in text and "140 ms ahead" in text


async def test_a_clock_far_off_blocks_the_challan(client, world):
    c = await ingest(client, world["cam1"], track="clk2", seed=82, clock=clock(-95_000), observed_at=NOW.isoformat())
    d, r = await approve(client, world, c["case_id"])
    assert d["time_source"]["status"] == "bad"
    assert r.status_code == 409 and "When this happened" in r.json()["detail"]
    # a memory-card file: the camera's own clock, which our check never measured
    c = await ingest(client, world["cam1"], track="clk4", seed=86, observed_at=NOW.isoformat(),
                     clock={**clock(30), "source": "camera_file"})
    d, _ = await approve(client, world, c["case_id"])
    assert d["time_source"]["status"] == "unknown" and "camera's own clock" in d["time_source"]["problem"]
    # no clock at all: shown as unchecked, not blocked (the officer decides; the challan says so)
    c = await ingest(client, world["cam1"], track="clk3", seed=83)
    d, _ = await approve(client, world, c["case_id"])
    assert d["time_source"]["status"] == "unknown"


async def test_gps_streamed_from_the_vehicle_locates_its_frames(client, world):
    at = NOW - timedelta(minutes=2)
    fixes = [{"at": (at + timedelta(seconds=s)).isoformat(), "lat": 22.8 + s * 1e-5, "lon": 86.18, "accuracy_m": 7,
              "speed_kmh": 30, "heading_deg": 90} for s in range(0, 10, 2)]
    # the officer in the vehicle sends it; an officer of another zone cannot
    await login(client, world["users"]["z2"])
    assert (await client.post(f"/api/v1/cameras/{world['mobile']}/gps", json={"fixes": fixes})).status_code == 404
    await login(client, world["users"]["z1"])
    r = await client.post(f"/api/v1/cameras/{world['mobile']}/gps", json={"fixes": fixes + [{"at": "bad"}]})
    assert r.json() == {"stored": 5}
    assert (await client.post(f"/api/v1/cameras/{world['cam1']}/gps", json={"fixes": fixes})).status_code == 422
    c = await ingest(client, world["mobile"], track="gps1", seed=84, observed_at=(at + timedelta(seconds=4.5)).isoformat(),
                     clock=clock(20))
    d, r = await approve(client, world, c["case_id"])
    assert d["location"]["source"] == "device_gps" and abs(d["location"]["lat"] - 22.80004) < 1e-6
    assert r.status_code == 200, r.text
    # a frame with no reading within 3 s gets no location
    c = await ingest(client, world["mobile"], track="gps2", seed=85, observed_at=(at + timedelta(seconds=30)).isoformat())
    d, r = await approve(client, world, c["case_id"])
    assert r.status_code == 409


async def test_health_shows_silent_and_working_cameras(client, world):
    beat = {"camera_id": world["cam1"], "stream_ok": True, "backlog_s": 40, "pending_files": 1,
            "source": "rtsp://admin:secret-pass@10.0.0.5:554/stream1", "clock": clock(15),
            "last_frame_at": NOW.isoformat(), "software": "vision 0.1"}
    r = await client.post("/api/v1/ingest/heartbeat", json=beat, headers=INGEST)
    assert r.json()["state"] == "ok"
    assert (await client.post("/api/v1/ingest/heartbeat", json=beat)).status_code == 401
    await client.post("/api/v1/ingest/heartbeat", json={**beat, "camera_id": world["cam2"], "backlog_s": 3600}, headers=INGEST)
    await login(client, world["users"]["z1"])
    rows = {c["id"]: c for c in (await client.get("/api/v1/cameras/health")).json()}
    assert world["cam2"] not in rows                        # another zone's camera
    assert rows[world["cam1"]]["state"] == "ok"
    assert rows[world["mobile"]]["state"] == "never"
    from app.db import SessionLocal
    from app.models import Camera
    from app.services import live

    async with SessionLocal() as db:
        cam = await db.get(Camera, world["cam1"])
        assert cam.health["source"] == "rtsp://10.0.0.5:554"   # the camera's password is not kept
        later = cam.last_seen_at + timedelta(minutes=7)
        assert live.state(cam, later)["state"] == "silent"
        cam2 = await db.get(Camera, world["cam2"])
        assert live.state(cam2)["state"] == "behind"
