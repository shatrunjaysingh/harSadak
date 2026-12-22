"""Forensic AI on citizen photos: the original is checked, then dropped, and only the
verdict is kept; never the file's own metadata."""

from __future__ import annotations

import pytest

from app.api.v1 import reports as report_routes
from app.services import indicus_client
from tests.conftest import login
from tests.test_reports import send


class FakeForensics:
    """Indicus Forensic AI, without the network."""

    seen: list[bytes] = []
    level = "medium"

    def __init__(self, *a, **k) -> None:
        pass

    async def forensic_check(self, filename, data, content_type):
        FakeForensics.seen.append(data)
        return {"id": "fx-1", "level": FakeForensics.level, "score": 55, "summary": "Edited with SomePhoneMaker app",
                "report": {"meta": {"make": "SomePhoneMaker", "gps": "23.34,85.30"},
                           "findings": [{"title": "Saved again after editing", "severity": "medium",
                                         "detail": "Software tag: SomePhoneMaker Editor", "evidence": "23.34,85.30"}]}}


@pytest.fixture
async def indicus_live(client, world, monkeypatch):
    monkeypatch.setattr(indicus_client, "IndicusClient", FakeForensics)
    FakeForensics.seen = []
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/integrations/indicus", json={
        "mode": "live", "config": {"base_url": "http://indicus.test", "workspace_id": "00000000-0000-4000-8000-000000000001"}, "secret": "agp_00000000.test-key-not-real-xxxxxxxx"})
    client.cookies.clear()
    yield
    await login(client, world["users"]["admin"])
    await client.put("/api/v1/settings/integrations/indicus", json={"mode": "off", "config": {}})


async def detail_of(client, world, ref):
    await login(client, world["users"]["z1"])
    rid = next(x["id"] for x in (await client.get("/api/v1/reports")).json() if x["reference"] == ref)
    return await client.get(f"/api/v1/reports/{rid}")


async def test_original_is_checked_and_only_the_verdict_is_kept(client, world, indicus_live):
    report_routes.reset_for_tests()
    r = await send(client, world["z1"])
    assert r.status_code == 201
    # Forensic AI got the original: its EXIF is still in it (the stored frame has none).
    assert FakeForensics.seen and b"SomePhoneMaker" in FakeForensics.seen[0]
    d = await detail_of(client, world, r.json()["reference"])
    f = d.json()["forensics"]
    assert f["status"] == "done" and f["level"] == "medium"
    assert f["photos"][0]["found"] == [{"title": "Saved again after editing", "severity": "medium"}]
    # Nothing from the file's own metadata reaches the officer or the database.
    assert "SomePhoneMaker" not in d.text and "23.34" not in d.text


async def test_without_indicus_reports_still_work_and_say_so(client, world):
    report_routes.reset_for_tests()
    r = await send(client, world["z1"])
    assert r.status_code == 201
    f = (await detail_of(client, world, r.json()["reference"])).json()["forensics"]
    assert f == {**f, "status": "not_checked", "reason": "not_connected"}
