"""The public dashboard: counts by month, district and offence, nothing about anyone."""

from __future__ import annotations

import json
import uuid

from app.db import SessionLocal
from app.models import Case
from app.services import public_stats
from tests.conftest import ingest, login

SAMPLE_PLATE = "JH01XX0002"


async def approve(client, cid):
    await client.post(f"/api/v1/cases/{cid}/plate", json={"plate": SAMPLE_PLATE})
    d = (await client.get(f"/api/v1/cases/{cid}")).json()
    r = await client.post(f"/api/v1/cases/{cid}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 200, r.text
    return r.json()["challan"]["number"]


async def test_off_until_a_state_administrator_publishes_it(client, world):
    public_stats.reset_for_tests()
    client.cookies.clear()
    assert (await client.get("/api/v1/public/dashboard")).json() == {"published": False}
    await login(client, world["users"]["dadmin"])  # a district administrator cannot publish
    assert (await client.put("/api/v1/settings/policies/public-dashboard", json={"on": True})).status_code == 403


async def test_counts_by_district_and_offence_with_payments_from_nic(client, world):
    public_stats.reset_for_tests()
    now = "2026-12-20T10:00:00+05:30"
    a = await ingest(client, world["cam1"], track="pd1", seed=101, violation="red_light", observed_at=now)
    b = await ingest(client, world["cam1"], track="pd2", seed=102, violation="red_light", observed_at=now)
    c = await ingest(client, world["cam1"], track="pd3", seed=103, violation="no_parking", observed_at=now)
    cleared = await ingest(client, world["cam1"], track="pd4", seed=104, violation="no_seatbelt", conf=0.3,
                           extra={"candidate": True}, observed_at=now)
    async with SessionLocal() as db:  # as if the AI second look had cleared it: never counted
        (await db.get(Case, uuid.UUID(cleared["case_id"]))).status = "ai_cleared"
        await db.commit()
    await login(client, world["users"]["z1"])
    n1 = await approve(client, a["case_id"])
    await approve(client, c["case_id"])
    d = (await client.get(f"/api/v1/cases/{b['case_id']}")).json()
    await client.post(f"/api/v1/cases/{b['case_id']}/decision", json={
        "decision": "reject", "reason_code": "not_a_violation", "evidence_seen": d["evidence_hashes"]})

    await login(client, world["users"]["admin"])
    csv = f"challan_no,paid_on,amount\n{n1},2026-12-21,1000\nHS-NOPE-1,2026-12-21,500\n"
    r = (await client.post("/api/v1/settings/echallan/payments", json={"csv": csv})).json()
    assert r["recorded"] == 1 and r["not_found"] == ["HS-NOPE-1"]
    r = await client.put("/api/v1/settings/policies/public-dashboard", json={"on": True, "note": "Pilot data."})
    assert r.status_code == 200 and r.json()["on"] is True

    client.cookies.clear()  # the public: no login
    pub = await client.get("/api/v1/public/dashboard")
    body = pub.json()
    assert body["published"] and body["note"] == "Pilot data."
    mine = [x for x in body["rows"] if x["district"] == world["dist"] and x["month"] == "2026-12"]
    red = next(x for x in mine if x["offence"] == "red_light")
    park = next(x for x in mine if x["offence"] == "no_parking")
    assert (red["found"], red["rejected"], red["challans"], red["paid"], red["paid_inr"]) == (2, 1, 1, 1, 1000)
    assert (park["found"], park["challans"], park["paid"]) == (1, 1, 0)
    assert not any(x["offence"] == "no_seatbelt" for x in mine)
    # Counts only: no plate, camera, zone, officer or case number anywhere in it.
    text = json.dumps(body)
    for secret in (SAMPLE_PLATE, world["cam1"], world["z1"], "Officer z1", n1, a["case_number"]):
        assert secret not in text, secret

    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/policies/public-dashboard", json={"on": False})
