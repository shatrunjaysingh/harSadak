"""Opening a case is recorded, once per officer per half hour, with who opened it."""

from __future__ import annotations

from sqlalchemy import select

from app.core import audit
from app.db import SessionLocal
from app.models import AuditEntry
from tests.conftest import ingest, login


async def opens(case_id: str) -> list[AuditEntry]:
    async with SessionLocal() as db:
        return list((await db.execute(select(AuditEntry).where(
            AuditEntry.record_id == case_id, AuditEntry.action == "case.opened").order_by(AuditEntry.seq))).scalars())


async def test_case_open_is_recorded_once_per_officer_with_name(client, world):
    c = await ingest(client, world["cam1"], track="va1", seed=410)
    cid = c["case_id"]
    await login(client, world["users"]["z1"])
    for _ in range(3):  # the page reloads after every action
        assert (await client.get(f"/api/v1/cases/{cid}")).status_code == 200
    got = await opens(cid)
    number = got[0].detail["case"]
    assert len(got) == 1 and got[0].detail["officer"] == "Officer z1" and got[0].detail["badge"] == "B-z1"

    await login(client, world["users"]["z1b"])
    await client.get(f"/api/v1/cases/{cid}")
    assert [e.detail["officer"] for e in await opens(cid)] == ["Officer z1", "Officer z1b"]

    # An officer of another zone gets nothing, and nothing is recorded for them.
    await login(client, world["users"]["z2"])
    assert (await client.get(f"/api/v1/cases/{cid}")).status_code == 404
    assert len(await opens(cid)) == 2

    # The auditor of the district reads who opened it.
    await login(client, world["users"]["auditor"])
    log = (await client.get("/api/v1/audit/log?limit=200")).json()["entries"]
    mine = [e for e in log if e["action"] == "case.opened" and e["detail"].get("case") == number]
    assert {e["detail"]["officer"] for e in mine} >= {"Officer z1", "Officer z1b"}
    async with SessionLocal() as db:
        assert (await audit.verify_chain(db)).ok


async def test_evidence_view_names_the_officer(client, world):
    c = await ingest(client, world["cam1"], track="va2", seed=411)
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    frame = d["detections"][0]["frame"]["id"]
    assert (await client.get(f"/api/v1/evidence/{frame}")).status_code == 200
    async with SessionLocal() as db:
        e = (await db.execute(select(AuditEntry).where(
            AuditEntry.record_id == c["case_id"], AuditEntry.action == "evidence.viewed"))).scalars().first()
    assert e.detail["officer"] == "Officer z1"
