"""Citizen rewards: off until the state sets them, earned only by a challan that stood,
capped per mobile, claimed with the report's key, paid outside, then the UPI ID wiped."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.api.v1 import reports as report_routes
from app.core import crypto
from app.db import SessionLocal
from app.models import AuditEntry, Case, Challan, CitizenReport, Officer, OutboxMessage, Reward
from app.services import retention, rewards
from app.services.reports import _hash_key
from tests.conftest import ingest, login

MOBILE = "9876500011"
KEY = "reporter-key-123"


async def challan_from_report(client, world, track: str, seed: int, *, days_ago: int = 40) -> dict:
    """A challan whose case came from a citizen report (built directly: the report path
    itself is tested in test_reports.py)."""
    c = await ingest(client, world["cam1"], track=track, seed=seed, violation="no_helmet")
    await login(client, world["users"]["z1"])
    await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": "JH01XX0002"})
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 200, r.text
    ref = f"R{uuid.uuid4().hex[:9].upper()}"
    async with SessionLocal() as db:
        rep = CitizenReport(reference=ref, key_hash=_hash_key(KEY), violation="no_helmet", jurisdiction_path=world["z1"],
                            observed_at=datetime.now(UTC) - timedelta(days=days_ago + 1), place="Market",
                            status="sent_for_challan", media_kind="video", decided_at=datetime.now(UTC) - timedelta(days=60),
                            reporter_contact_encrypted=crypto.encrypt_json({"contact": MOBILE}),
                            reporter_phone_hash=crypto.phone_hash(MOBILE))
        db.add(rep)
        await db.flush()
        case = await db.get(Case, uuid.UUID(c["case_id"]))
        case.report_id = rep.id
        ch = (await db.execute(select(Challan).where(Challan.case_id == case.id))).scalar_one()
        ch.demo, ch.issued_at = False, datetime.now(UTC) - timedelta(days=days_ago)
        await db.commit()
        return {"report_id": rep.id, "reference": ref, "challan_id": ch.id}


async def reward_of(report_id) -> Reward | None:
    async with SessionLocal() as db:
        return (await db.execute(select(Reward).where(Reward.report_id == report_id))).scalar_one_or_none()


async def test_reward_is_earned_capped_claimed_paid_and_voided(client, world):
    report_routes.reset_for_tests()
    on_rules = {"on": True, "order_ref": "GO 45/2027 dated 3 Feb 2027", "amount_inr": 100, "when": "stood",
                "hold_days": 30, "monthly_cap": 1, "claim_days": 90}
    cc = {"on": True, "notification_ref": "Notification 12/2027 dated 2 Jan 2027", "offences": ["no_helmet"], "max_age_days": 7}
    first = await challan_from_report(client, world, "rw1", 501)
    second = await challan_from_report(client, world, "rw2", 502)
    await login(client, world["users"]["admin"])
    try:
        # Needs the order, and challans from citizen reports turned on.
        assert (await client.put("/api/v1/settings/rewards", json={**on_rules, "order_ref": ""})).status_code == 422
        assert "citizen reports" in (await client.put("/api/v1/settings/rewards", json=on_rules)).text
        assert (await client.put("/api/v1/settings/policies/citizen-challans", json=cc)).status_code == 200
        assert (await client.put("/api/v1/settings/rewards", json={**on_rules, "amount_inr": 0})).status_code == 422
        assert (await client.put("/api/v1/settings/rewards", json=on_rules)).status_code == 200
        await login(client, world["users"]["dadmin"])  # a district administrator cannot set it
        assert (await client.put("/api/v1/settings/rewards", json=on_rules)).status_code in (403, 422)

        async with SessionLocal() as db:
            out = await rewards.sweep(db)
        assert out["earned"] >= 1 and out["over_cap"] >= 1  # the same mobile, cap of one a month
        a, b = await reward_of(first["report_id"]), await reward_of(second["report_id"])
        assert a.status == "earned" and a.amount_inr == 100
        assert b.status == "over_cap" and b.amount_inr == 0
        async with SessionLocal() as db:
            assert (await rewards.sweep(db))["earned"] == 0  # never twice
            told = (await db.execute(select(OutboxMessage).where(
                OutboxMessage.target_type == "report", OutboxMessage.target_id == str(first["report_id"])))).scalars().all()
            assert any("reward" in (m.body or "") for m in told)

        # The reporter sees it with the reference and key, and claims it with a UPI ID.
        st = (await client.post("/api/v1/public/reports/status",
                                json={"reference": first["reference"], "key": KEY})).json()
        assert st["reward"]["status"] == "earned" and st["reward"]["amount_inr"] == 100
        over = (await client.post("/api/v1/public/reports/status",
                                  json={"reference": second["reference"], "key": KEY})).json()
        assert over["reward"] is None and over["status"] == "sent_for_challan"
        base = {"reference": first["reference"], "key": KEY}
        assert (await client.post("/api/v1/public/reports/reward", json={**base, "upi": "not a upi"})).status_code == 409
        assert (await client.post("/api/v1/public/reports/reward", json={**base, "key": "wrong", "upi": "a@okbank"})).status_code == 404
        ok = await client.post("/api/v1/public/reports/reward", json={**base, "upi": "ravi.k@okbank"})
        assert ok.status_code == 200 and ok.json()["reward"]["status"] == "claimed"
        assert "ravi" not in ok.text  # the UPI ID is never sent back

        # The reporter's mobile outlives the contact rule while the reward is unpaid.
        async with SessionLocal() as db:
            await retention.run(db)
            assert (await db.get(CitizenReport, first["report_id"])).reporter_contact_encrypted is not None

        # Only a state-level administrator makes the payment list; making it is audited.
        await login(client, world["users"]["dadmin"])
        assert (await client.post("/api/v1/settings/rewards/batch")).status_code in (403, 409)
        await login(client, world["users"]["admin"])
        lst = await client.post("/api/v1/settings/rewards/batch")
        assert lst.status_code == 200 and "ravi.k@okbank" in lst.text and lst.headers["cache-control"] == "no-store"
        batch = lst.headers["x-batch"]
        async with SessionLocal() as db:
            made = (await db.execute(select(AuditEntry).where(AuditEntry.action == "rewards.batch_made")
                                     .order_by(AuditEntry.seq.desc()))).scalars().first()
            assert made.detail["officer"] == "Officer admin" and made.detail["changes"]["batch"] == batch
        assert (await client.post(f"/api/v1/settings/rewards/batch/{batch}/paid", json={"paid_ref": "x"})).status_code == 409
        paid = await client.post(f"/api/v1/settings/rewards/batch/{batch}/paid", json={"paid_ref": "TRY/2027/0042"})
        assert paid.status_code == 200 and paid.json()["paid"] >= 1
        a = await reward_of(first["report_id"])
        assert a.status == "paid" and a.upi_encrypted is None and a.paid_ref == "TRY/2027/0042"

        # A challan cancelled before payment voids its reward.
        third = await challan_from_report(client, world, "rw3", 503)
        async with SessionLocal() as db:
            r = await rewards.rules(db)
            admin = (await db.execute(select(Officer).where(Officer.username == world["users"]["admin"]))).scalar_one()
            keep = {k: r[k] for k in ("on", "order_ref", "amount_inr", "when", "hold_days", "claim_days")}
            await rewards.set_rules(db, admin, **keep, monthly_cap=10)
            await db.commit()
            await rewards.sweep(db)
        assert (await reward_of(third["report_id"])).status == "earned"
        async with SessionLocal() as db:
            (await db.get(Challan, third["challan_id"])).status = "cancelled"
            await db.commit()
            await rewards.sweep(db)
        assert (await reward_of(third["report_id"])).status == "void"
    finally:
        await login(client, world["users"]["admin"])
        await client.put("/api/v1/settings/rewards", json={**on_rules, "on": False})
        await client.put("/api/v1/settings/policies/citizen-challans", json={**cc, "on": False})


async def test_nothing_is_earned_while_rewards_are_off(client, world):
    x = await challan_from_report(client, world, "rw9", 509)
    async with SessionLocal() as db:
        await rewards.sweep(db)
    assert await reward_of(x["report_id"]) is None
