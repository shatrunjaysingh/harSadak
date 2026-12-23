"""Retention removes the person and keeps the count; server problems reach the state administrators."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.config import settings
from app.core import crypto
from app.db import SessionLocal
from app.models import AuditEntry, Case, EvidenceFile, Officer, OutboxMessage, VehicleLookup
from app.services import evidence_store, retention, server_health
from tests.conftest import ingest, login

SAMPLE_PLATE = "JH01XX0002"


async def test_rejected_case_loses_its_frames_and_owner_but_stays_counted(client, world):
    old = await ingest(client, world["cam1"], track="rt1", seed=201)
    pending = await ingest(client, world["cam1"], track="rt2", seed=202)
    await login(client, world["users"]["z1"])
    cid = old["case_id"]
    await client.post(f"/api/v1/cases/{cid}/plate", json={"plate": SAMPLE_PLATE})
    d = (await client.get(f"/api/v1/cases/{cid}")).json()
    await client.post(f"/api/v1/cases/{cid}/decision", json={
        "decision": "reject", "reason_code": "not_a_violation", "evidence_seen": d["evidence_hashes"]})

    later = datetime.now(UTC) + timedelta(days=91)
    async with SessionLocal() as db:
        preview = await retention.due(db, later)
        assert preview["due"]["rejected_cases"] >= 1
        done = (await retention.run(db, later))["done"]
        assert done["rejected_cases"] >= 1 and done["files_erased"] >= 1
    async with SessionLocal() as db:
        case = await db.get(Case, uuid.UUID(cid), populate_existing=True)
        assert case.purged_at is not None and case.plate is None and case.status == "rejected"
        assert not (await db.execute(select(VehicleLookup).where(VehicleLookup.case_id == case.id))).first()
        ev = await db.get(EvidenceFile, case.detections[0].frame_evidence_id)
        assert ev.erased_at is not None and ev.sha256  # the hash stays
        assert not (settings.evidence_dir / ev.path).exists()
        frame_id = str(ev.id)
        kept = await db.get(Case, uuid.UUID(pending["case_id"]))
        assert kept.purged_at is None  # undecided work is never touched
        entry = (await db.execute(select(AuditEntry).where(AuditEntry.action == "retention.applied")
                                  .order_by(AuditEntry.seq.desc()))).scalars().first()
        assert entry.detail["rejected_cases"] >= 1
    # The evidence answers "gone", not an error.
    await login(client, world["users"]["z1"])
    r = await client.get(f"/api/v1/evidence/{frame_id}")
    assert r.status_code == 410 and "retention" in r.json()["detail"]


async def test_periods_have_floors_and_only_state_level_sets_them(client, world):
    await login(client, world["users"]["dadmin"])
    assert (await client.put("/api/v1/settings/retention", json={"rejected": 60})).status_code in (403, 422)
    await login(client, world["users"]["admin"])
    r = await client.put("/api/v1/settings/retention", json={"challan": 100})
    assert r.status_code == 422 and "365" in r.json()["detail"]
    r = await client.put("/api/v1/settings/retention", json={"rejected": 120})
    assert r.status_code == 200 and r.json()["rules"]["rejected"] == 120
    await client.put("/api/v1/settings/retention", json={"rejected": 90})


async def test_erased_bytes_sent_again_are_stored_again():
    data = b"\xff\xd8retention-test" + uuid.uuid4().bytes
    async with SessionLocal() as db:
        ev = await evidence_store.store(db, data, kind="frame", mime="image/jpeg")
        evidence_store.erase(ev, datetime.now(UTC))
        await db.commit()
        again = await evidence_store.store(db, data, kind="frame", mime="image/jpeg")
        assert again.id == ev.id and again.erased_at is None and evidence_store.read(again) == data


async def test_server_problem_is_sent_once_then_again_when_fixed(client, world, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "backup_dir", tmp_path)
    async with SessionLocal() as db:
        admin = (await db.execute(select(Officer).where(Officer.username == world["users"]["admin"]))).scalar_one()
        admin.phone_encrypted = crypto.encrypt_json({"phone": "9876543210"})
        await db.commit()
        admin_id = str(admin.id)

    def mine(db):
        return db.execute(select(OutboxMessage).where(OutboxMessage.target_id == admin_id,
                                                      OutboxMessage.target_type == "alert"))

    async with SessionLocal() as db:
        state = await server_health.run(db)
        assert state["backup"]["ok"] is False and "no backup" in state["backup"]["detail"]
        msgs = [m for m in (await mine(db)).scalars() if m.facts.get("check") == "backup"]
        assert len(msgs) == 1 and "Backup" in msgs[0].body and "9876543210" not in msgs[0].body
        await server_health.run(db)  # still broken: not sent again within the day
        assert len([m for m in (await mine(db)).scalars() if m.facts.get("check") == "backup"]) == 1
        await server_health.run(db, datetime.now(UTC) + timedelta(hours=25))  # a day later: reminded
        assert len([m for m in (await mine(db)).scalars() if m.facts.get("check") == "backup"]) == 2

        (tmp_path / "last-ok.json").write_text(json.dumps({"at": datetime.now(UTC).isoformat()}))
        state = await server_health.run(db)
        assert state["backup"]["ok"] is True
        back = [m for m in (await mine(db)).scalars() if m.facts.get("check") == "backup" and m.facts.get("back")]
        assert len(back) == 1 and "OK again" in back[0].body
        assert state["audit"]["ok"] is True

    await login(client, world["users"]["admin"])
    r = (await client.get("/api/v1/settings/server-health")).json()
    assert any(c["key"] == "backup" and c["ok"] for c in r["checks"]) and r["recipients"] >= 1
    async with SessionLocal() as db:  # leave nothing queued to a real-looking number
        for m in (await mine(db)).scalars():
            await db.delete(m)
        await db.commit()
