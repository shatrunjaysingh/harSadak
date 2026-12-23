"""Messages through Indicus Chat & Messaging, the helpline bot's lookups, and camera alerts.

Indicus is replaced by a recorder: what would be sent is kept, and nothing leaves.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Camera, OutboxMessage, Warning
from app.services import live, messages, vehicle_registry
from tests.conftest import ingest, login

PLATE = "JH01TT4321"
OWNER_MOBILE = "9876500001"
KEY = "agp_1a2b3c4d.message-sending-test-key-xyz"


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch):
    """A registry record with a real-looking mobile (the sample records have none)."""
    real = vehicle_registry._records()
    rec = {"plate": PLATE, "class": "Motor Cycle", "maker": "Test", "model": "T", "colour": "Red",
           "owner": "Asha Test", "address": "Test address", "mobile": OWNER_MOBILE}
    monkeypatch.setattr(vehicle_registry, "_records", lambda: {**real, PLATE: rec})


@pytest.fixture
def indicus(monkeypatch: pytest.MonkeyPatch):
    """Indicus's /channels/send and /channels/sent, recorded."""
    state: dict = {"sent": [], "receipts": {}, "refuse": None}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/channels/send"):
            body = json.loads(request.content)
            if state["refuse"]:
                return httpx.Response(200, json={"sent": False, "detail": state["refuse"], "tried": []})
            state["sent"].append(body)
            return httpx.Response(200, json={"sent": True, "already": False, "channel": "whatsapp", "message_id": "w1",
                                             "detail": "Sent by WhatsApp.", "tried": []})
        if request.url.path.endswith("/channels/sent"):
            ref = request.url.params["ref"]
            return httpx.Response(200, json={"ref": ref, "messages": [
                {"channel": "whatsapp", "status": state["receipts"].get(ref, "sent")}]})
        return httpx.Response(404)

    async def client(db):
        conn = await messages.integrations.get(db, "messages")
        if conn.mode != "live":
            return None
        return httpx.AsyncClient(base_url="https://indicus.test/api/v1", transport=httpx.MockTransport(handler))

    monkeypatch.setattr(messages, "_client", client)
    return state


async def _messages_live(client, world, **config):
    await login(client, world["users"]["admin"])
    r = await client.put("/api/v1/settings/integrations/messages",
                         json={"mode": "live", "config": {"order": "whatsapp,sms", **config}, "secret": KEY})
    assert r.status_code == 200, r.text


async def _messages_off(client, world):
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/integrations/messages", json={"mode": "off", "config": {}})


async def _warned_case(client, world, track: str, seed: int) -> str:
    """A camera case approved in the warning period: a warning to the owner."""
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/policies", json={"warning_period_end": "2099-12-31"})
    try:
        c = await ingest(client, world["cam1"], track=track, seed=seed)
        await login(client, world["users"]["z1"])
        await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": PLATE})
        d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
        r = await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
            "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
        assert r.json()["status"] == "warning_issued", r.text
    finally:
        await login(client, world["users"]["admin"])
        await client.put("/api/v1/settings/policies", json={"warning_period_end": None})
    async with SessionLocal() as db:
        w = (await db.execute(select(Warning).where(Warning.case_id == uuid.UUID(c["case_id"])))).scalar_one()
        return w.number


async def _outbox_for(number: str) -> OutboxMessage:
    async with SessionLocal() as db:
        rows = (await db.execute(select(OutboxMessage).where(OutboxMessage.kind == "sms"))).scalars().all()
        return next(m for m in rows if (m.facts or {}).get("number") == number)


async def test_a_warning_goes_through_indicus_once_named_only_at_sending(client, world, registry, indicus):
    number = await _warned_case(client, world, "msg1", 70)
    m = await _outbox_for(number)
    assert "{owner}" in m.body and "Asha" not in m.body and "{plate}" in m.body  # nothing personal is stored

    # Off: held, with the reason.
    await _messages_off(client, world)
    held = (await client.post("/api/v1/settings/outbox/dispatch")).json()
    assert held["sent"] == 0 and indicus["sent"] == []
    assert "Messages connection" in (await _outbox_for(number)).status_note

    await _messages_live(client, world, wa_warning="traffic_warning", language="hi", dlt_warning="1107000000000000001")
    try:
        out = (await client.post("/api/v1/settings/outbox/dispatch")).json()
        assert out["sent"] >= 1
        sent = next(s for s in indicus["sent"] if s["ref"] == f"harsadak:{m.id}")
        assert sent["to"] == "+91" + OWNER_MOBILE and "Asha Test" in sent["text"] and PLATE in sent["text"]
        assert sent["order"] == ["whatsapp", "sms"] and sent["purpose"] == "transactional"
        assert sent["whatsapp_template"] == {"name": "traffic_warning", "language": "hi", "params": [
            "Asha Test", PLATE, number, m.facts["offence"], m.facts["place"], m.facts["when"]]}
        assert sent["sms_template"]["id"] == "1107000000000000001"

        after = await _outbox_for(number)
        assert after.status == "sent" and after.channel == "whatsapp" and after.delivery == "sent"
        # Sent once: a second round sends nothing more for it.
        await client.post("/api/v1/settings/outbox/dispatch")
        assert sum(1 for s in indicus["sent"] if s["ref"] == f"harsadak:{m.id}") == 1

        # The receipt moves it on, and the warning says so too.
        indicus["receipts"][f"harsadak:{m.id}"] = "delivered"
        async with SessionLocal() as db:
            await messages.follow_receipts(db)
        assert (await _outbox_for(number)).delivery == "delivered"
        async with SessionLocal() as db:
            assert (await db.execute(select(Warning).where(Warning.number == number))).scalar_one().delivery == "delivered"

        # The outbox screen shows the number and the state, never who or what.
        listing = (await client.get("/api/v1/settings/outbox")).text
        assert number in listing and OWNER_MOBILE not in listing and "Asha" not in listing
    finally:
        await _messages_off(client, world)


async def test_what_can_never_go_is_said_once_and_not_retried(client, world, indicus, registry):
    # A sample-registry vehicle has no real mobile.
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/policies", json={"warning_period_end": "2099-12-31"})
    c = await ingest(client, world["cam1"], track="msg2", seed=71)
    await login(client, world["users"]["z1"])
    await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": "JH01XX0001"})
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/policies", json={"warning_period_end": None})
    await _messages_live(client, world)
    try:
        await client.post("/api/v1/settings/outbox/dispatch")
        async with SessionLocal() as db:
            w = (await db.execute(select(Warning).where(Warning.case_id == uuid.UUID(c["case_id"])))).scalar_one()
        m = await _outbox_for(w.number)
        assert m.status == "failed" and "mobile" in m.status_note and indicus["sent"] == []
    finally:
        await _messages_off(client, world)


async def test_a_demonstration_challan_is_never_sent(client, world, registry, indicus):
    c = await ingest(client, world["cam1"], track="msg3", seed=72)
    await login(client, world["users"]["z1"])
    await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": PLATE})
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    assert r.json()["challan"]["number"].startswith("HS-DEMO")
    await _messages_live(client, world)
    try:
        await client.post("/api/v1/settings/outbox/dispatch")
        m = await _outbox_for(r.json()["challan"]["number"])
        assert m.status == "failed" and "demonstration" in m.status_note.lower()
        assert not any(s["ref"] == f"harsadak:{m.id}" for s in indicus["sent"])
    finally:
        await _messages_off(client, world)


async def test_the_helpline_answers_only_with_both_numbers_or_a_verified_mobile(client, world, registry):
    number = await _warned_case(client, world, "msg4", 73)
    await login(client, world["users"]["admin"])
    made = (await client.post("/api/v1/settings/integrations/helpline/key")).json()
    key = made["key"]
    assert made["address"].endswith("/api/v1/helpline")
    assert key not in (await client.get("/api/v1/settings/integrations")).text
    client.cookies.clear()

    h = {"X-Api-Key": key}
    assert (await client.get("/api/v1/helpline/notices", params={"phone": OWNER_MOBILE})).status_code == 401
    assert (await client.get("/api/v1/helpline/notices", params={"phone": OWNER_MOBILE},
                             headers={"X-Api-Key": "hl_wrong"})).status_code == 401

    mine = await client.get("/api/v1/helpline/notices", params={"phone": "+91" + OWNER_MOBILE}, headers=h)
    assert mine.status_code == 200
    rows = mine.json()["notices"]
    assert any(r["number"] == number and r["fine_inr"] == 0 and "Warning" in r["kind"] for r in rows)
    assert "Asha" not in mine.text and OWNER_MOBILE not in mine.text and "Test address" not in mine.text
    other = (await client.get("/api/v1/helpline/notices", params={"phone": "9876500999"}, headers=h)).json()
    assert other["notices"] == []

    one = await client.get(f"/api/v1/helpline/notices/{number}", params={"vehicle": "jh 01 tt 4321"}, headers=h)
    assert one.status_code == 200 and one.json()["number"] == number
    wrong = await client.get(f"/api/v1/helpline/notices/{number}", params={"vehicle": "JH01XX0001"}, headers=h)
    assert wrong.status_code == 404

    # Switched off: nothing answers, even with the key.
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/integrations/helpline", json={"mode": "off", "config": {}})
    client.cookies.clear()
    assert (await client.get(f"/api/v1/helpline/notices/{number}", params={"vehicle": PLATE},
                             headers=h)).status_code == 503


async def test_a_silent_camera_alerts_the_officers_who_asked(client, world):
    await login(client, world["users"]["admin"])
    officers = {o["username"]: o for o in (await client.get("/api/v1/officers")).json()}
    sup = officers[world["users"]["sup"]]
    z2 = officers[world["users"]["z2"]]
    # Alerts need a mobile first; the number comes back only as its last 4 digits.
    assert (await client.patch(f"/api/v1/officers/{sup['id']}", json={"camera_alerts": True})).status_code == 409
    r = await client.patch(f"/api/v1/officers/{sup['id']}", json={"phone": "98765 00002", "camera_alerts": True})
    assert r.status_code == 200 and r.json()["phone_hint"].endswith("0002") and "9876500002" not in r.text
    await client.patch(f"/api/v1/officers/{z2['id']}", json={"phone": "9876500003", "camera_alerts": True})

    async with SessionLocal() as db:
        cam = await db.get(Camera, world["cam1"])
        cam.last_seen_at, cam.health = datetime.now(UTC) - timedelta(minutes=20), {}
        await db.commit()
        await live.check_silence(db)
        alerts = (await db.execute(select(OutboxMessage).where(OutboxMessage.target_type == "alert"))).scalars().all()
        mine = [a for a in alerts if (a.facts or {}).get("camera") == world["cam1"]]
        # The district supervisor covers zone 1; the zone 2 reviewer does not.
        assert [a.target_id for a in mine] == [sup["id"]]
        assert "stopped sending video" in mine[0].body
        # Once per silence.
        await live.check_silence(db)
        again = (await db.execute(select(OutboxMessage).where(OutboxMessage.target_type == "alert"))).scalars().all()
        assert len([a for a in again if (a.facts or {}).get("camera") == world["cam1"]]) == 1
        cam = await db.get(Camera, world["cam1"])
        assert cam.health["alerted"] is True
