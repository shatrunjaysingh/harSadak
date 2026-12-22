"""Our patrol vehicles and the existing CCTV: approvals, stream addresses kept secret,
crews on duty, the vehicle's GPS shared by its cameras, and in-app recordings."""

from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import UTC, date, datetime, timedelta

import cv2
import numpy as np

from app.api.v1 import reports as report_routes
from tests.conftest import INGEST, ingest, login
from tests.test_live import approve

NOW = datetime.now(UTC).replace(microsecond=0)


async def add_vehicle(client, world, vid="PV-01", **kw):
    await login(client, world["users"]["dadmin"])
    body = {"id": f"{vid}-{world['s']}", "registration": "JH 01 GA 1234", "name": "Patrol 1",
            "jurisdiction_path": world["z1"], "authorisation_ref": "Transport Dept order 12/2026",
            "authorisation_expires": (date.today() + timedelta(days=200)).isoformat()} | kw
    r = await client.post("/api/v1/fleet/vehicles", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def test_stream_address_is_kept_secret(client, world):
    await login(client, world["users"]["dadmin"])
    url = "rtsp://viewer:S3cret!@10.20.0.5:554/Streaming/Channels/101"
    r = await client.put(f"/api/v1/fleet/connections/{world['cam1']}", json={"enabled": True})
    assert r.status_code == 422  # no address yet
    r = await client.put(f"/api/v1/fleet/connections/{world['cam1']}", json={"stream": url, "enabled": True})
    assert r.status_code == 200, r.text
    assert r.json()["stream"] == "rtsp://10.20.0.5:554/Streaming/Channels/101"
    listed = (await client.get("/api/v1/fleet/connections")).text
    assert "S3cret" not in listed and "viewer" not in listed
    log = await client.get("/api/v1/audit/log")
    assert log.status_code == 200 and "camera.connection_changed" in log.text and "S3cret" not in log.text
    # an officer of the other zone cannot touch it; a reviewer cannot either
    await login(client, world["users"]["z1"])
    assert (await client.put(f"/api/v1/fleet/connections/{world['cam1']}", json={"enabled": False})).status_code == 403
    # only the camera manager, with the ingest token, gets the address
    client.cookies.clear()
    assert (await client.get("/api/v1/fleet/manager/cameras")).status_code == 401
    got = (await client.get("/api/v1/fleet/manager/cameras", headers=INGEST)).json()
    assert any(c["id"] == world["cam1"] and c["stream"] == url for c in got)


async def test_field_staff_go_on_duty_but_see_no_cases(client, world):
    v = await add_vehicle(client, world)
    await client.put(f"/api/v1/fleet/connections/{world['mobile']}",
                     json={"vehicle_id": v["id"], "mount": "front", "ingest": "depot"})
    await login(client, world["users"]["field"])
    assert (await client.get("/api/v1/cases")).status_code == 403
    assert (await client.get("/api/v1/patrol/plan")).status_code == 403
    assert (await client.get("/api/v1/fleet/vehicles")).status_code == 403
    assert [x["id"] for x in (await client.get("/api/v1/fleet/duty/vehicles")).json()] == [v["id"]]
    # a crew member of the other zone cannot take it
    await login(client, world["users"]["z2"])
    assert v["id"] not in [x["id"] for x in (await client.get("/api/v1/fleet/duty/vehicles")).json()]
    assert (await client.post("/api/v1/fleet/duty/start", json={"vehicle_id": v["id"]})).status_code == 404
    await login(client, world["users"]["field"])
    r = await client.post("/api/v1/fleet/duty/start", json={"vehicle_id": v["id"], "clock_offset_ms": 320})
    assert r.status_code == 200, r.text
    assert r.json()["phone_clock_offset_ms"] == 320
    assert (await client.post("/api/v1/fleet/duty/start", json={"vehicle_id": v["id"]})).status_code == 409
    # the crew's phone sends the vehicle's GPS
    at = NOW - timedelta(seconds=30)
    fixes = [{"at": (at + timedelta(seconds=s)).isoformat(), "lat": 23.36 + s * 1e-5, "lon": 85.33, "accuracy_m": 6}
             for s in range(0, 10, 2)]
    assert (await client.post("/api/v1/fleet/duty/gps", json={"fixes": fixes})).json() == {"stored": 5}
    r = await client.post("/api/v1/fleet/duty/marks", json={"at": (NOW - timedelta(seconds=5)).isoformat(),
                                                            "violation": "no_helmet"})
    assert r.json() == {"marks": 1}
    assert (await client.post("/api/v1/fleet/duty/marks", json={
        "at": (NOW - timedelta(days=1)).isoformat(), "violation": "no_helmet"})).status_code == 422
    # a camera on that vehicle finds its position from the vehicle's GPS
    c = await ingest(client, world["mobile"], track="pv1", seed=91, observed_at=(at + timedelta(seconds=4)).isoformat())
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    assert d["location"]["status"] == "ok", d["location"]
    await login(client, world["users"]["field"])
    assert (await client.post("/api/v1/fleet/duty/end")).json()["marks"] == 1
    # the supervisor sees the shift
    await login(client, world["users"]["sup"])
    shifts = (await client.get("/api/v1/fleet/shifts")).json()
    assert shifts[0]["officer"] == "Officer field" and shifts[0]["marks"] == 1


async def test_lapsed_approval_blocks_the_challan(client, world):
    v = await add_vehicle(client, world, vid="PV-02",
                          authorisation_expires=(date.today() - timedelta(days=3)).isoformat())
    assert v["authorisation"] == "expired"
    await client.put(f"/api/v1/fleet/connections/{world['mobile']}", json={"vehicle_id": v["id"]})
    gps = {"lat": 23.364, "lon": 85.326, "accuracy_m": 5, "at": NOW.isoformat()}
    c = await ingest(client, world["mobile"], track="pv2", seed=92, gps=gps, observed_at=NOW.isoformat())
    _, r = await approve(client, world, c["case_id"])
    assert r.status_code == 409 and "authorisation for vehicle JH01GA1234 ran out" in r.json()["detail"]
    # the camera's own approval certificate too
    await login(client, world["users"]["dadmin"])
    await client.put(f"/api/v1/fleet/connections/{world['cam1']}", json={
        "device_approval_ref": "167A/JH/0042", "device_approval_expires": (date.today() - timedelta(days=1)).isoformat()})
    c = await ingest(client, world["cam1"], track="pv3", seed=93, observed_at=NOW.isoformat())
    _, r = await approve(client, world, c["case_id"])
    assert r.status_code == 409 and "Rule 167A approval ran out" in r.json()["detail"]


def clip(seconds=3, fps=10) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        w = cv2.VideoWriter(f.name, cv2.VideoWriter_fourcc(*"mp4v"), fps, (320, 240))
        for i in range(seconds * fps):
            w.write(np.full((240, 320, 3), (i * 7) % 255, np.uint8))
        w.release()
        return open(f.name, "rb").read()


async def send_recording(client, world, data, **over):
    started = NOW - timedelta(minutes=10)
    cap = {"started_at": started.isoformat(), "ended_at": (started + timedelta(seconds=3)).isoformat(),
           "clock_offset_ms": 45_000, "sha256": hashlib.sha256(data).hexdigest(),
           "marks": [{"t": 1.5}], "gps": [{"t": 1.4, "lat": 23.3601, "lon": 85.3301, "accuracy_m": 8},
                                          {"t": 0.2, "lat": 23.40, "lon": 85.40, "accuracy_m": 8}]} | over
    meta = {"violation": "no_helmet", "area": world["z1"], "observed_at": NOW.isoformat(), "capture": cap}
    return await client.post("/api/v1/public/reports", data={"meta": json.dumps(meta)},
                             files=[("files", ("rec.mp4", data, "video/mp4"))])


async def test_in_app_recording_from_a_citizen(client, world):
    from app.db import SessionLocal
    from app.models import Jurisdiction

    async with SessionLocal() as db:  # the zone's rough extent, as the real data has
        (await db.get(Jurisdiction, world["z1"])).geo = {"points": [[23.36, 85.33]], "radius_km": 3}
        await db.commit()
    report_routes.reset_for_tests()
    data = clip()
    r = await send_recording(client, world, data)
    assert r.status_code == 201, r.text
    await login(client, world["users"]["z1"])
    rows = (await client.get("/api/v1/reports")).json()
    d = (await client.get(f"/api/v1/reports/{rows[0]['id']}")).json()
    cap = d["capture"]
    assert cap["sealed"] and cap["clock"]["status"] == "corrected" and cap["in_chosen_area"] == "yes"
    # the time is the marked moment by the server's clock, not the phone's 45 s fast one
    assert datetime.fromisoformat(d["observed_at"]) == NOW - timedelta(minutes=10, seconds=45) + timedelta(seconds=1.5)
    assert d["place"].startswith("GPS 23.36010, 85.33010")
    assert len(d["frames"]) == 2  # just before the tap
    assert "85.40" not in json.dumps(d)  # the route is not kept, only the marked moment
    # changed after recording: not sealed, and the officer is told
    report_routes.reset_for_tests()
    r = await send_recording(client, world, data, sha256="0" * 64)
    assert r.status_code == 201
    await login(client, world["users"]["z1"])
    rows = (await client.get("/api/v1/reports")).json()
    assert (await client.get(f"/api/v1/reports/{rows[0]['id']}")).json()["capture"]["sealed"] is False
    # too long
    r = await send_recording(client, world, data, ended_at=(NOW + timedelta(minutes=1)).isoformat())
    assert r.status_code == 422
