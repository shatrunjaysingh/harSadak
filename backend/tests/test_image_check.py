"""The AI second look: advice only, and it can only ever close a helmet *candidate*."""

from __future__ import annotations

import json

import pytest

from app.services import image_check, indicus_client
from tests.conftest import ingest, login


class FakeIndicus:
    """Stands in for Indicus: no network, no API key spent."""

    answer: dict = {}
    sent: list[bytes] = []
    prompts: list[str] = []

    def __init__(self, *a, **k) -> None:
        pass

    async def upload(self, filename, data, content_type):
        FakeIndicus.sent.append(data)
        return "att-1"

    async def run_agent(self, agent_id, text, payload=None, *, wait_s=120, attachment_ids=None):
        FakeIndicus.prompts.append(text)
        assert attachment_ids == ["att-1"]
        return indicus_client.RunResult("run-1", "completed", "Here: " + json.dumps(FakeIndicus.answer), None)


@pytest.fixture
async def ai_on(client, world, monkeypatch):
    monkeypatch.setattr(indicus_client, "IndicusClient", FakeIndicus)
    FakeIndicus.sent, FakeIndicus.prompts = [], []
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/integrations/indicus", json={
        "mode": "live", "config": {"base_url": "http://indicus.test", "workspace_id": "w", "vision_agent_id": "vis"},
        "secret": "test-key-not-real"})
    yield
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/integrations/indicus", json={"mode": "off", "config": {}})


def answer(**k):
    base = {"two_wheeler": True, "riders": 2, "riders_without_helmet": 0, "wrong_side": None,
            "plate": "", "plate_readable": False, "violation_seen": "no", "note": "Two riders, both helmeted."}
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
    # The model saw a cropped JPEG, and nothing but the picture and the question.
    assert FakeIndicus.sent[0][:2] == b"\xff\xd8" and "JH" not in FakeIndicus.prompts[0]
    assert (await client.post(f"/api/v1/cases/{c['case_id']}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})).status_code == 409
    r = await client.post(f"/api/v1/cases/{c['case_id']}/reopen")
    assert r.json()["status"] == "needs_plate"


async def test_seen_violation_goes_to_officer_with_a_suggested_plate_only(client, world, ai_on):
    FakeIndicus.answer = answer(riders_without_helmet=1, violation_seen="yes", plate="jh 01 xx 0006",
                                plate_readable=True)
    c = await ingest(client, world["cam1"], track="ai2", seed=61, violation="no_helmet", conf=0.4,
                     extra={"candidate": True})
    await login(client, world["users"]["z1"])
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    assert d["status"] == "needs_plate"  # not approved, not even plate-checked
    assert d["ai_check"]["answer"]["plate"] == "JH01XX0006" and d["plate"] is None


async def test_ai_never_closes_a_normal_case(client, world, ai_on):
    FakeIndicus.answer = answer(riders=2, violation_seen="no")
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
    assert image_check.parse("no json here") is None
    a = image_check.parse('{"riders": "three", "riders_without_helmet": 99, "plate": "ABC", '
                          '"plate_readable": true, "violation_seen": "definitely"}')
    assert a["riders"] is None and a["riders_without_helmet"] is None
    assert a["plate"] == "" and a["plate_readable"] is False and a["violation_seen"] == "unsure"
