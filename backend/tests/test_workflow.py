"""The slide's six steps, end to end: approve, e-Challan, notice, owner sees, appeal
decided by another officer. And the warning period."""

from __future__ import annotations

from sqlalchemy import select

from app.api.v1 import owners
from app.db import SessionLocal
from app.models import OutboxMessage
from tests.conftest import ingest, login

PLATE = "JH01XX0006"


async def approve(client, world, track, seed, officer="z1"):
    c = await ingest(client, world["cam1"], track=track, seed=seed)
    await login(client, world["users"][officer])
    await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": PLATE})
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 200, r.text
    return c["case_id"], r.json()


async def test_challan_goes_to_outbox_owner_sees_it_and_appeals(client, world):
    owners.reset_for_tests()
    case_id, r = await approve(client, world, "wf1", 50)
    assert r["status"] == "challan_issued"
    number = r["challan"]["number"]
    async with SessionLocal() as db:
        kinds = {m.kind for m in (await db.execute(select(OutboxMessage).where(
            OutboxMessage.target_id == r["challan"]["id"]))).scalars()}
    assert kinds == {"echallan", "sms"}

    await login(client, world["users"]["admin"])
    sent = (await client.post("/api/v1/settings/outbox/dispatch")).json()
    assert sent["sent"] == 0 and sent["held"] >= 2  # nothing leaves until connections are live

    client.cookies.clear()
    wrong = await client.post("/api/v1/public/challans/lookup", json={"number": number, "plate": "JH01XX0001"})
    assert wrong.status_code == 404  # the number alone is not enough
    seen = await client.post("/api/v1/public/challans/lookup", json={"number": number, "plate": PLATE})
    assert seen.status_code == 200
    j = seen.json()
    assert j["evidence"]["jpeg_base64"] and "Sample Owner" not in seen.text and "owner" not in j
    a = await client.post("/api/v1/public/challans/appeal", json={
        "number": number, "plate": PLATE, "reason_code": "sold", "statement": "Sold it in May, call me on 9876543210"})
    assert a.status_code == 201

    # The officer who approved cannot decide the appeal; another officer can.
    await login(client, world["users"]["z1"])
    ap = next(x for x in (await client.get("/api/v1/appeals")).json() if x["challan"] == number)
    assert ap["issued_by_me"]
    assert (await client.post(f"/api/v1/appeals/{ap['id']}/decision",
                              json={"decision": "cancelled", "note": "ok"})).status_code == 409
    await login(client, world["users"]["z1b"])
    r = await client.post(f"/api/v1/appeals/{ap['id']}/decision", json={"decision": "cancelled", "note": "Sale deed seen"})
    assert r.status_code == 200
    client.cookies.clear()
    after = (await client.post("/api/v1/public/challans/lookup", json={"number": number, "plate": PLATE})).json()
    assert after["status"] == "cancelled" and after["appeal"]["status"] == "cancelled"


async def test_warning_period_sends_a_warning_not_a_challan(client, world):
    await login(client, world["users"]["admin"])
    r = await client.put("/api/v1/settings/policies", json={"warning_period_end": "2099-12-31"})
    assert r.json()["warning_period_active"]
    try:
        _, res = await approve(client, world, "wf2", 51)
        assert res["status"] == "warning_issued" and res["challan"] is None
    finally:
        await login(client, world["users"]["admin"])
        await client.put("/api/v1/settings/policies", json={"warning_period_end": None})


async def test_impact_compares_pilot_with_control(client, world):
    await login(client, world["users"]["admin"])
    await client.put(f"/api/v1/settings/areas/{world['z1']}", json={"programme": "pilot", "programme_start": "2026-07-01"})
    await client.put(f"/api/v1/settings/areas/{world['z2']}", json={"programme": "control", "programme_start": "2026-07-01"})
    rows = ["area,month,deaths,crashes"]
    for m in range(1, 13):
        rows.append(f"{world['z1']},2026-{m:02d},{10 if m < 7 else 6},20")
        rows.append(f"{world['z2']},2026-{m:02d},{10 if m < 7 else 9},20")
    imp = await client.post("/api/v1/settings/integrations/irad/crash-import",
                            files={"file": ("irad.csv", "\n".join(rows).encode(), "text/csv")})
    assert imp.json()["added"] == 24
    await login(client, world["users"]["sup"])
    r = (await client.get("/api/v1/results/impact")).json()
    assert r["pilot_change_pct"] == -40.0 and r["control_change_pct"] == -10.0 and r["difference_pct_points"] == -30.0
