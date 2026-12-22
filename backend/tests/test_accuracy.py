"""Real-world accuracy from officers' decisions, and the budget-capped Indicus trial."""

from __future__ import annotations

import sys

from app.db import SessionLocal
from app.models import Case
from tests.conftest import ingest, login
from tests.test_location import try_approve


async def test_accuracy_counts_officer_judgements(client, world):
    d, r = await try_approve(client, world, world["cam1"], "acc1", 90)
    assert r.status_code == 200
    c2 = await ingest(client, world["cam1"], track="acc2", seed=91)
    c3 = await ingest(client, world["cam1"], track="acc3", seed=92)
    await login(client, world["users"]["z1"])
    for cid, reason in ((c2["case_id"], "not_a_violation"), (c3["case_id"], "plate_unreadable")):
        x = (await client.get(f"/api/v1/cases/{cid}")).json()
        rr = await client.post(f"/api/v1/cases/{cid}/decision", json={
            "decision": "reject", "reason_code": reason, "evidence_seen": x["evidence_hashes"]})
        assert rr.status_code == 200, rr.text
    async with SessionLocal() as db:  # the AI said "no" on the approved one: a disagreement
        c = await db.get(Case, d["id"])
        c.ai_check = {"status": "done", "outcome": "no"}
        await db.commit()
    a = (await client.get("/api/v1/results/accuracy")).json()
    v = next(x for x in a["by_violation"] if x["decided"] == 3)
    assert (v["real"], v["wrong"], v["challans"]) == (2, 1, 1) and v["real_share"] == 0.667
    assert a["ai"]["checked_and_decided"] == 1 and a["ai"]["ai_no_officer_yes"] == 1
    await login(client, world["users"]["z2"])  # another zone sees none of it
    assert not any(x["camera_id"] == world["cam1"] for x in (await client.get("/api/v1/results/accuracy")).json()["by_camera"])


async def test_indicus_trial_sends_nothing_without_yes(client, world, monkeypatch, capsys):
    from app.services import image_check
    from scripts import indicus_trial

    calls = []

    async def fake_available(db):
        return True, type("Row", (), {"config": {}, "mode": "live", "secret_encrypted": b"x"})()

    async def fake_check(db, case_id, **k):
        calls.append(case_id)
        c = await db.get(Case, case_id)
        c.ai_check = {"status": "done", "outcome": "yes", "model": "test-model", "answer": {"riders": 3}}
        await db.commit()
        return c

    async def fake_get(db, key):
        return type("Row", (), {"config": {"base_url": "https://indicus.example"}, "mode": "live",
                                "secret_encrypted": b"x"})()

    await ingest(client, world["cam1"], track="tri1", seed=93)
    monkeypatch.setattr(image_check, "available", fake_available)
    monkeypatch.setattr(image_check, "check", fake_check)
    monkeypatch.setattr(indicus_trial.integrations, "get", fake_get)
    monkeypatch.setattr(sys, "argv", ["x", "--cases", "50", "--area", world["z1"]])
    await indicus_trial.main()
    out = capsys.readouterr().out
    assert calls == [] and "Nothing was sent" in out and "model call(s)" in out
    monkeypatch.setattr(sys, "argv", ["x", "--cases", "1", "--area", world["z1"], "--yes"])
    await indicus_trial.main()
    assert len(calls) == 1 and "test-model" in capsys.readouterr().out
