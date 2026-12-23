"""Repeat offenders and the queue, each limited to the officer's area."""

from __future__ import annotations

from sqlalchemy import select

from app.db import SessionLocal
from app.models import AuditEntry
from tests.conftest import ingest, login

PLATE = "JH01XX0002"


async def challan(client, cam, track, seed, violation="no_helmet"):
    c = await ingest(client, cam, track=track, seed=seed, violation=violation)
    await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": PLATE})
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 200, r.text
    return c


async def test_repeat_offenders_are_listed_in_the_area_only_and_audited(client, world):
    await login(client, world["users"]["z1"])
    for i, v in enumerate(("no_helmet", "triple_riding", "red_light")):
        await challan(client, world["cam1"], f"ro{i}", 300 + i, v)
    r = (await client.get("/api/v1/results/repeat-offenders?days=30&at_least=3")).json()
    mine = [x for x in r["vehicles"] if x["plate"] == PLATE]
    assert mine and mine[0]["challans"] >= 3 and mine[0]["disqualifying"] >= 2 and mine[0]["unpaid"] >= 3
    assert len(mine[0]["cases"]) >= 3
    # Zone 2 sees none of zone 1's vehicles.
    await login(client, world["users"]["z2"])
    r2 = (await client.get("/api/v1/results/repeat-offenders?days=30&at_least=3")).json()
    assert not any(c["number"] in {x["number"] for x in mine[0]["cases"]}
                   for v in r2["vehicles"] for c in v["cases"])
    # A viewer or field officer cannot open the list; every look is audited.
    await login(client, world["users"]["field"])
    assert (await client.get("/api/v1/results/repeat-offenders")).status_code == 403
    async with SessionLocal() as db:
        n = (await db.execute(select(AuditEntry).where(AuditEntry.action == "repeat_offenders.viewed"))).scalars().all()
        assert len(n) >= 2


async def test_workload_shows_the_queue_and_per_officer_only_to_supervisors(client, world):
    await ingest(client, world["cam1"], track="wl1", seed=320)
    await ingest(client, world["cam1"], track="wl2", seed=321)
    await login(client, world["users"]["z1"])
    await challan(client, world["cam1"], "wl3", 322)
    w = (await client.get("/api/v1/results/workload")).json()
    z = next(x for x in w["zones"] if x["area"] == world["z1"])
    assert z["waiting_total"] >= 2 and z["decided_7d"] >= 1 and z["median_hours_to_decide"] is not None
    assert "officers" not in w  # a reviewer does not see colleagues' figures
    await login(client, world["users"]["sup"])
    w = (await client.get("/api/v1/results/workload")).json()
    assert any(o["name"] == "Officer z1" and o["decided_7d"] >= 1 for o in w["officers"])
    assert {x["area"] for x in w["zones"]} >= {world["z1"]}
