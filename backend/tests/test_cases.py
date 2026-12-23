"""The rules that must never break: zones, officer-only approval, personal data, audit."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select, text

from app.core import audit
from app.db import SessionLocal
from app.models import VehicleLookup
from tests.conftest import INGEST, PASSWORD, ingest, login

SAMPLE_PLATE = "JH01XX0002"  # in seed/vehicle_registry_sample.json
OWNER_BITS = ("Sample Owner", "Sample address", "97XXXXXX02")


async def test_ingest_needs_the_token(client, world):
    r = await client.post("/api/v1/ingest/detections", data={"meta": "{}"},
                          files={"frame": ("f.jpg", b"x", "image/jpeg")})
    assert r.status_code == 401


async def test_same_vehicle_same_video_is_one_case(client, world):
    a = await ingest(client, world["cam1"], track="same", seed=1)
    b = await ingest(client, world["cam1"], track="same", seed=2)
    assert a["created"] and not b["created"]
    assert a["case_id"] == b["case_id"]


async def test_login_and_wrong_password(client, world):
    r = await client.post("/api/v1/auth/login", json={"username": world["users"]["z1"], "password": "nope"})
    assert r.status_code == 401
    await login(client, world["users"]["z1"])
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["jurisdiction_path"] == world["z1"]


async def test_login_locks_after_repeated_failures(client, world):
    for _ in range(5):
        await client.post("/api/v1/auth/login", json={"username": world["users"]["z2"], "password": "nope"})
    r = await client.post("/api/v1/auth/login", json={"username": world["users"]["z2"], "password": PASSWORD})
    assert r.status_code == 429


async def test_officer_sees_only_their_zone(client, world):
    c1 = await ingest(client, world["cam1"], track="z1", seed=3)
    c2 = await ingest(client, world["cam2"], track="z2", seed=4)

    await login(client, world["users"]["z2"])
    ids = {c["id"] for c in (await client.get("/api/v1/cases")).json()}
    assert c2["case_id"] in ids and c1["case_id"] not in ids
    # Outside the zone looks exactly like "does not exist".
    assert (await client.get(f"/api/v1/cases/{c1['case_id']}")).status_code == 404
    assert (await client.post(f"/api/v1/cases/{c1['case_id']}/plate", json={"plate": SAMPLE_PLATE})).status_code == 404

    # A district supervisor sees both zones and can narrow to one.
    await login(client, world["users"]["sup"])
    ids = {c["id"] for c in (await client.get("/api/v1/cases")).json()}
    assert {c1["case_id"], c2["case_id"]} <= ids
    ids = {c["id"] for c in (await client.get("/api/v1/cases", params={"area": world["z1"]})).json()}
    assert c1["case_id"] in ids and c2["case_id"] not in ids
    detail_z1 = (await client.get(f"/api/v1/cases/{c1['case_id']}")).json()

    # Evidence from zone 1 is not served to a zone 2 officer either.
    frame_id = detail_z1["detections"][0]["frame"]["id"]
    await login(client, world["users"]["z2"])
    assert (await client.get(f"/api/v1/evidence/{frame_id}")).status_code == 404
    # Asking to "narrow" to an area outside your own shows nothing extra.
    ids = {c["id"] for c in (await client.get("/api/v1/cases", params={"area": world["z1"]})).json()}
    assert c1["case_id"] not in ids


async def test_approval_rules_and_challan(client, world):
    c = await ingest(client, world["cam1"], track="approve", seed=5)
    cid = c["case_id"]
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{cid}")).json()
    assert d["status"] == "needs_plate"

    # No plate yet: approval refused.
    r = await client.post(f"/api/v1/cases/{cid}/decision",
                          json={"decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 409

    r = await client.post(f"/api/v1/cases/{cid}/plate", json={"plate": "jh 01 xx 0002"})
    assert r.status_code == 200 and r.json()["found"] and r.json()["status"] == "ready_for_review"

    # Must confirm the vehicle matches, and must have seen the current evidence.
    r = await client.post(f"/api/v1/cases/{cid}/decision",
                          json={"decision": "approve", "vehicle_match_confirmed": False, "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 409
    r = await client.post(f"/api/v1/cases/{cid}/decision",
                          json={"decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": ["0" * 64]})
    assert r.status_code == 409

    r = await client.post(f"/api/v1/cases/{cid}/decision",
                          json={"decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "challan_issued"
    pdf = await client.get(f"/api/v1/challans/{r.json()['challan']['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["cache-control"] == "no-store"

    # Decided once, never again.
    r = await client.post(f"/api/v1/cases/{cid}/decision",
                          json={"decision": "reject", "reason_code": "duplicate", "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 409


async def test_reject_needs_a_reason(client, world):
    c = await ingest(client, world["cam1"], track="reject", seed=6)
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision",
                          json={"decision": "reject", "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 409
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision",
                          json={"decision": "reject", "reason_code": "other", "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 409
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision",
                          json={"decision": "reject", "reason_code": "not_a_violation", "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 200 and r.json()["status"] == "rejected"


async def test_admin_cannot_decide(client, world):
    c = await ingest(client, world["cam1"], track="admin", seed=7)
    await login(client, world["users"]["admin"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision",
                          json={"decision": "reject", "reason_code": "duplicate", "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 409


async def test_the_ingest_token_cannot_decide(client, world):
    c = await ingest(client, world["cam1"], track="token", seed=8)
    client.cookies.clear()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision", headers=INGEST,
                          json={"decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": []})
    assert r.status_code == 401


async def test_owner_details_never_leave_the_server(client, world):
    c = await ingest(client, world["cam1"], track="pii", seed=9)
    await login(client, world["users"]["z1"])
    r = await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": SAMPLE_PLATE})
    body = r.text + (await client.get(f"/api/v1/cases/{c['case_id']}")).text
    body += (await client.get("/api/v1/cases")).text
    for bit in OWNER_BITS:
        assert bit not in body
    # And they are encrypted in the database.
    async with SessionLocal() as db:
        lk = (await db.execute(select(VehicleLookup).where(VehicleLookup.plate == SAMPLE_PLATE))).scalars().first()
        assert lk.owner_encrypted and all(bit not in lk.owner_encrypted for bit in OWNER_BITS)
        assert "owner" not in json.dumps(lk.vehicle)


async def test_audit_chain_is_append_only_and_verifies(client, world):
    await ingest(client, world["cam1"], track="audit", seed=10)
    async with SessionLocal() as db:
        assert (await audit.verify_chain(db)).ok
        with pytest.raises(Exception, match="append-only"):
            await db.execute(text("UPDATE audit_entries SET action = 'x'"))
        await db.rollback()
        with pytest.raises(Exception, match="append-only"):
            await db.execute(text("DELETE FROM audit_entries"))
        await db.rollback()


async def test_tampering_is_detected(world):
    async with SessionLocal() as db:
        seq, action = (await db.execute(text("SELECT seq, action FROM audit_entries ORDER BY seq LIMIT 1"))).one()
        await db.execute(text("ALTER TABLE audit_entries DISABLE TRIGGER audit_entries_append_only"))
        await db.execute(text("UPDATE audit_entries SET action = 'case.approve' WHERE seq = :s"), {"s": seq})
        check = await audit.verify_chain(db)
        assert not check.ok and check.first_bad_seq == seq
        await db.rollback()  # put everything back, trigger included
    async with SessionLocal() as db:
        assert (await audit.verify_chain(db)).ok


async def test_simultaneous_detections_of_one_vehicle_make_one_case_and_numbers_stay_unique(client, world):
    import asyncio

    from tests.conftest import ingest

    same = await asyncio.gather(*(ingest(client, world["cam1"], track="race1", seed=700 + i) for i in range(6)))
    assert len({r["case_id"] for r in same}) == 1 and sum(r["created"] for r in same) == 1
    many = await asyncio.gather(*(ingest(client, world["cam2"], track=f"race-{i}", seed=720 + i) for i in range(8)))
    numbers = [r["case_number"] for r in many]
    assert len(set(numbers)) == 8
