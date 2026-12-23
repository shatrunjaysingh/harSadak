"""Body cameras: the shift says who wore it; a filmed time code says how far its clock was off."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Camera, ClockCheck
from app.services import clock_code, frame_clock
from tests.conftest import INGEST, ingest, login


async def _bodycam(world) -> str:
    cid = f"BC-{world['s']}"
    async with SessionLocal() as db:
        db.add(Camera(id=cid, name="body camera", place="On foot", jurisdiction_path=world["z1"], kind="bodycam",
                      lanes=[], device_approval_ref="TEST-167A"))
        await db.commit()
    return cid


async def test_a_body_camera_case_names_who_wore_it_and_without_a_shift_cannot_be_a_challan(client, world):
    cam = await _bodycam(world)
    await login(client, world["users"]["field"])
    # Only a registered body camera of their area.
    assert (await client.post("/api/v1/fleet/duty/start", json={"bodycam_id": "BC-NOPE"})).status_code == 404
    r = await client.post("/api/v1/fleet/duty/start", json={"bodycam_id": cam.lower()})
    assert r.status_code == 200, r.text
    # Their phone's GPS goes with the body camera.
    now = datetime.now(UTC)
    g = await client.post("/api/v1/fleet/duty/gps", json={"fixes": [{"at": now.isoformat(), "lat": 23.36, "lon": 85.33,
                                                                       "accuracy_m": 6}]})
    assert g.json()["stored"] == 1
    # The time code the camera films: only on duty, and signed.
    code = await client.get("/api/v1/fleet/duty/time-code")
    assert code.status_code == 200 and code.content.startswith(b"\x89PNG")

    on = await ingest(client, cam, track="bc1", seed=80, observed_at=now.isoformat())
    await client.post("/api/v1/fleet/duty/end")
    off = await ingest(client, cam, track="bc2", seed=81, observed_at=(now + timedelta(hours=3)).isoformat())

    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{on['case_id']}")).json()
    assert d["recorded_on_duty"]["officer"] == "Officer field" and d["recorded_on_duty"]["bodycam_id"] == cam
    d2 = (await client.get(f"/api/v1/cases/{off['case_id']}")).json()
    assert d2["recorded_on_duty"] is None
    await client.post(f"/api/v1/cases/{off['case_id']}/plate", json={"plate": "JH01XX0006"})
    d2 = (await client.get(f"/api/v1/cases/{off['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{off['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d2["evidence_hashes"]})
    assert r.status_code == 409 and "who wore it" in r.text


async def test_a_filmed_time_code_measures_the_cameras_clock(client, world):
    cam = await _bodycam(world)
    standard = datetime.now(UTC).replace(microsecond=0)
    code = clock_code.make(standard)
    assert clock_code.read(code) == standard
    assert clock_code.read(code[:-1] + ("0" if code[-1] != "0" else "1")) is None  # a changed code is refused

    camera_time = standard + timedelta(seconds=7.5)  # the camera runs 7.5 s fast
    r = await client.post("/api/v1/ingest/clock-check", headers=INGEST,
                          json={"camera_id": cam, "code": code, "camera_time": camera_time.isoformat(), "source_file": "a.mp4"})
    assert r.status_code == 200 and r.json()["offset_ms"] == 7500.0
    bad = await client.post("/api/v1/ingest/clock-check", headers=INGEST,
                            json={"camera_id": cam, "code": "HS1.123.000000000000", "camera_time": camera_time.isoformat()})
    assert bad.status_code == 422
    async with SessionLocal() as db:
        row = (await db.execute(select(ClockCheck).where(ClockCheck.camera_id == cam))).scalar_one()
        assert row.method == "time_code"

    # A frame stamped with the corrected clock is stated as checked the same day, not weeks later.
    stamp = {"source": "camera_checked", "offset_ms": 7500.0, "checked_at": standard.isoformat(), "method": "time_code"}
    assert frame_clock.assess(stamp, standard + timedelta(hours=2))["status"] == "ok"
    assert "corrected by 7.5 s" in frame_clock.text(frame_clock.assess(stamp, standard + timedelta(hours=2)))
    assert frame_clock.assess(stamp, standard + timedelta(days=3))["status"] == "unknown"


async def test_marks_are_scored_against_the_cases_the_shifts_cameras_found(client, world):
    cam = await _bodycam(world)
    await login(client, world["users"]["field"])
    assert (await client.post("/api/v1/fleet/duty/start", json={"bodycam_id": cam})).status_code == 200
    now = datetime.now(UTC)
    # Seen by both; seen only by the officer; found only by the camera.
    await client.post("/api/v1/fleet/duty/marks", json={"at": now.isoformat(), "violation": "triple_riding"})
    await client.post("/api/v1/fleet/duty/marks", json={"at": (now + timedelta(seconds=1)).isoformat(), "violation": "no_helmet"})
    await ingest(client, cam, track="mk1", seed=90, observed_at=(now + timedelta(seconds=8)).isoformat())
    await ingest(client, cam, track="mk2", seed=91, observed_at=(now + timedelta(seconds=2)).isoformat(),
                 violation="wrong_side")
    await client.post("/api/v1/fleet/duty/end")

    await login(client, world["users"]["sup"])
    r = (await client.get("/api/v1/results/marks")).json()
    by = {v["violation"]: v for v in r["by_violation"]}
    assert by["triple_riding"]["matched"] == 1 and by["no_helmet"]["missed"] == 1
    assert by["wrong_side"]["camera_only"] == 1
    mine = next(s for s in r["shifts"] if s["bodycam_id"] == cam)
    assert (mine["marks"], mine["matched"], mine["missed"], mine["camera_only"]) == (2, 1, 1, 1)
    # Another zone's officer does not see this shift.
    await login(client, world["users"]["z2"])
    other = (await client.get("/api/v1/results/marks")).json()
    assert not any(s["bodycam_id"] == cam for s in other["shifts"])
