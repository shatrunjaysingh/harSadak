"""The AI second look: advice only, and it can only ever close a helmet *candidate*."""

from __future__ import annotations

import pytest

from app.services import image_check, indicus_client
from tests.conftest import ingest, login


class FakeIndicus:
    """Stands in for Indicus's document engine: no network, no API key spent."""

    answer: dict = {}
    sent: list[tuple] = []
    types: list[dict] = []
    refuse_types = False

    def __init__(self, *a, **k) -> None:
        pass

    async def extract(self, doc_type, filename, data, content_type, ref=""):
        FakeIndicus.sent.append((doc_type, filename, data, ref))
        fields = {k: {"value": v, "confidence": c, "ok": True} for k, (v, c) in FakeIndicus.answer.items()}
        return {"id": "ext-1", "status": "done", "model": "test-model", "fields": fields}

    async def doc_type_exists(self, key):
        return any(t["key"] == key for t in FakeIndicus.types)

    async def save_doc_type(self, body):
        if FakeIndicus.refuse_types:
            import httpx

            raise httpx.HTTPStatusError("403", request=httpx.Request("PUT", "http://x"),
                                        response=httpx.Response(403))
        FakeIndicus.types.append(body)


@pytest.fixture
async def ai_on(client, world, monkeypatch):
    monkeypatch.setattr(indicus_client, "IndicusClient", FakeIndicus)
    FakeIndicus.sent, FakeIndicus.types, FakeIndicus.refuse_types = [], [], False
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/integrations/indicus", json={
        "mode": "live", "config": {"base_url": "http://indicus.test", "workspace_id": "00000000-0000-4000-8000-000000000001"},
        "secret": "agp_00000000.test-key-not-real-xxxxxxxx"})
    yield
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/integrations/indicus", json={"mode": "off", "config": {}})


def answer(**k):
    """(value, confidence) per field, as the engine returns them (values are text)."""
    base = {"two_wheeler": ("true", 0.95), "riders": ("2", 0.9), "riders_without_helmet": ("0", 0.9),
            "note": ("Two riders, both with helmets.", 0.9)}
    return {**base, **k}


async def test_cleared_candidate_never_reaches_the_queue_but_can_be_reopened(client, world, ai_on):
    FakeIndicus.answer = answer()
    c = await ingest(client, world["cam1"], track="ai1", seed=60, violation="no_helmet", conf=0.4,
                     extra={"candidate": True})
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    assert d["status"] == "ai_cleared" and d["ai_check"]["outcome"] == "no"
    queue = (await client.get("/api/v1/cases?status=needs_plate,ready_for_review")).json()
    assert c["case_id"] not in {x["id"] for x in queue}
    # Indicus got a cropped JPEG and the case number: no owner, no plate typed out.
    doc_type, filename, data, ref = FakeIndicus.sent[0]
    assert doc_type == "traffic_frame" and data[:2] == b"\xff\xd8" and ref.startswith("HS-")
    assert (await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})).status_code == 409
    r = await client.post(f"/api/v1/cases/{c['case_id']}/reopen")
    assert r.json()["status"] == "needs_plate"


async def test_seen_violation_goes_to_officer_with_a_suggested_plate_only(client, world, ai_on):
    FakeIndicus.answer = answer(riders_without_helmet=("1", 0.85), plate=("jh 01 xx 0006", 0.92))
    c = await ingest(client, world["cam1"], track="ai2", seed=61, violation="no_helmet", conf=0.4,
                     extra={"candidate": True})
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    assert d["status"] == "needs_plate"  # not approved, not even plate-checked
    assert d["ai_check"]["answer"]["plate"] == "JH01XX0006" and d["plate"] is None


async def test_ai_never_closes_a_normal_case(client, world, ai_on):
    FakeIndicus.answer = answer(riders=("2", 0.9))
    c = await ingest(client, world["cam1"], track="ai3", seed=62, violation="triple_riding")
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    assert d["status"] == "needs_plate" and d["ai_check"]["outcome"] == "no"  # advice: the officer decides


async def test_without_indicus_candidates_go_to_an_officer(client, world):
    c = await ingest(client, world["cam1"], track="ai4", seed=63, violation="no_helmet", conf=0.4,
                     extra={"candidate": True})
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    assert d["status"] == "needs_plate" and d["ai_check"]["status"] == "unavailable"


def test_answers_are_checked_not_trusted():
    assert image_check.parse({"status": "failed", "error": "x"}) is None
    f = lambda v, c: {"value": v, "confidence": c, "ok": True}
    a = image_check.parse({"status": "done", "fields": {
        "riders": f("three", 0.9), "riders_without_helmet": f("2", 0.4),  # not a number; not sure enough
        "plate": f("JH05AB1234", 0.7), "wrong_side": f("true", 0.95)}})  # plate below its bar
    assert a["riders"] is None and a["riders_without_helmet"] is None
    assert a["plate"] == "" and a["plate_readable"] is False and a["wrong_side"] is True
    assert image_check.outcome("no_helmet", a) == "unsure"


async def test_connection_test_sets_up_the_type_without_calling_a_model(client, world, ai_on, monkeypatch):
    import httpx

    from app.services import integrations

    real = httpx.AsyncClient
    healthy = httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(integrations.httpx, "AsyncClient", lambda **k: real(transport=healthy, **k))
    await login(client, world["users"]["admin"])
    r = (await client.post("/api/v1/settings/integrations/indicus/test")).json()
    assert FakeIndicus.types and FakeIndicus.types[0]["key"] == "traffic_frame" and not FakeIndicus.sent
    assert r["last_test_ok"] and "traffic_frame" in r["last_test_message"]


async def test_connection_test_with_a_key_that_cannot_make_types(client, world, ai_on, monkeypatch):
    import httpx

    from app.services import integrations

    real = httpx.AsyncClient
    healthy = httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(integrations.httpx, "AsyncClient", lambda **k: real(transport=healthy, **k))
    await login(client, world["users"]["admin"])
    FakeIndicus.refuse_types = True
    r = (await client.post("/api/v1/settings/integrations/indicus/test")).json()
    assert not r["last_test_ok"] and "scripts.indicus_setup" in r["last_test_message"]
    FakeIndicus.types = [{"key": "traffic_frame"}]  # an Indicus admin ran the snippet
    r = (await client.post("/api/v1/settings/integrations/indicus/test")).json()
    assert r["last_test_ok"] and "is there" in r["last_test_message"]


async def test_indicus_settings_refuse_autofilled_values(client, world):
    await login(client, world["users"]["admin"])
    base = {"base_url": "https://indicus.test", "workspace_id": "00000000-0000-4000-8000-000000000001"}
    try:
        r = await client.put("/api/v1/settings/integrations/indicus", json={
            "mode": "live", "config": {**base, "workspace_id": "c4bf380-9ae0-4456-b7ac-4a188a6849ed"}})
        assert r.status_code == 422 and "36 characters" in r.text
        r = await client.put("/api/v1/settings/integrations/indicus", json={
            "mode": "live", "config": {**base, "image_doc_type": "admin.state"}})
        assert r.status_code == 422
        r = await client.put("/api/v1/settings/integrations/indicus", json={
            "mode": "live", "config": base, "secret": "my-login-password"})
        assert r.status_code == 422 and "not an Indicus API key" in r.text
    finally:
        await client.put("/api/v1/settings/integrations/indicus", json={"mode": "off", "config": {}})
