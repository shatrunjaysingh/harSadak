"""Red light, stop line, no parking, seatbelt and phone use."""

from __future__ import annotations

from sqlalchemy import select

from app.core.offences import OFFENCES
from app.db import SessionLocal
from app.models import AuditEntry
from app.services import challan_pdf
from tests.conftest import ingest, login
from tests.test_image_check import FakeIndicus, ai_on, answer  # noqa: F401 - the fixture

SAMPLE_PLATE = "JH01XX0002"


async def test_junction_markings_are_checked_and_audited(client, world):
    await login(client, world["users"]["dadmin"])
    cam = world["cam1"]
    line = {"line": [[0.1, 0.6], [0.9, 0.6]], "towards": [0, 1]}
    # A stop line without the signal lamp cannot judge red: refused.
    r = await client.put(f"/api/v1/cameras/{cam}/zones", json={"stop_line": line})
    assert r.status_code == 422 and "signal" in r.json()["detail"]
    r = await client.put(f"/api/v1/cameras/{cam}/zones", json={
        "stop_line": line, "signal": [[0.95, 0.1], [0.9, 0.02]],
        "no_parking": [[[0.0, 0.7], [0.2, 0.7], [0.2, 1.0]]], "no_parking_minutes": 3})
    assert r.status_code == 200, r.text
    z = r.json()["zones"]
    assert z["signal"] == [[0.9, 0.02], [0.95, 0.1]] and z["no_parking_minutes"] == 3
    # Longer than a 10-minute piece of video could ever show: refused.
    assert (await client.put(f"/api/v1/cameras/{cam}/zones", json={"no_parking_minutes": 15})).status_code == 422
    # Another zone's camera is out of reach; a moving camera has no junction.
    await login(client, world["users"]["z2"])
    assert (await client.put(f"/api/v1/cameras/{cam}/zones", json={})).status_code in (403, 404)
    await login(client, world["users"]["dadmin"])
    assert (await client.put(f"/api/v1/cameras/{world['mobile']}/zones", json={})).status_code == 409
    async with SessionLocal() as db:
        e = (await db.execute(select(AuditEntry).where(AuditEntry.action == "camera.zones_set",
                                                       AuditEntry.record_id == cam))).scalars().first()
    assert e and e.detail["no_parking_zones"] == 1 and e.detail["signal"] is True


async def test_red_light_challan_shows_both_frames(client, world, monkeypatch):
    seen = {}
    real = challan_pdf.render

    def spy(**k):
        seen.update(k)
        return real(**k)

    monkeypatch.setattr(challan_pdf, "render", spy)
    for frame, seed in (("before the stop line", 80), ("past the stop line", 81)):
        c = await ingest(client, world["cam1"], track="rl1", video="rl.mp4", seed=seed, violation="red_light",
                         conf=0.9, extra={"signal": "red", "red_for_s": 2.4, "frame": frame})
    await login(client, world["users"]["z1"])
    cid = c["case_id"]
    d = (await client.get(f"/api/v1/cases/{cid}")).json()
    assert len(d["evidence_hashes"]) >= 2
    await client.post(f"/api/v1/cases/{cid}/plate", json={"plate": SAMPLE_PLATE})
    d = (await client.get(f"/api/v1/cases/{cid}")).json()
    r = await client.post(f"/api/v1/cases/{cid}/decision", json={
        "decision": "approve", "vehicle_match_confirmed": True, "evidence_seen": d["evidence_hashes"]})
    assert r.status_code == 200, r.text
    pdf = (await client.get(f"/api/v1/challans/{r.json()['challan']['id']}/pdf")).content
    assert pdf.startswith(b"%PDF") and seen["offence"] == OFFENCES["red_light"]
    assert seen["frame_caption"] == "1. Before the stop line, signal red for 2.4 s."
    assert [c for _, _, c in seen["more_frames"]] == ["2. Past the stop line, signal still red."]
    assert seen["frame"] != seen["more_frames"][0][0]


async def test_seatbelt_candidate_cleared_kept_or_turned_into_phone_use(client, world, ai_on):  # noqa: F811
    await login(client, world["users"]["z1"])
    cabin = {"two_wheeler": ("false", 0.95)}
    FakeIndicus.answer = answer(**cabin, driver_seatbelt=("true", 0.9), phone_in_hand=("false", 0.9))
    ok = await ingest(client, world["cam1"], track="sb1", seed=90, violation="no_seatbelt", conf=0.3,
                      extra={"candidate": True, "cabin": True})
    FakeIndicus.answer = answer(**cabin, driver_seatbelt=("false", 0.9))
    bare = await ingest(client, world["cam1"], track="sb2", seed=91, violation="no_seatbelt", conf=0.3,
                        extra={"candidate": True, "cabin": True})
    FakeIndicus.answer = answer(**cabin, driver_seatbelt=("true", 0.9), phone_in_hand=("true", 0.9))
    phone = await ingest(client, world["cam1"], track="sb3", seed=92, violation="no_seatbelt", conf=0.3,
                         extra={"candidate": True, "cabin": True})
    FakeIndicus.answer = answer(**cabin)  # glare: neither seen
    unsure = await ingest(client, world["cam1"], track="sb4", seed=93, violation="no_seatbelt", conf=0.3,
                          extra={"candidate": True, "cabin": True})
    get = lambda c: client.get(f"/api/v1/cases/{c['case_id']}")
    assert (await get(ok)).json()["status"] == "ai_cleared"
    d = (await get(bare)).json()
    assert d["status"] == "needs_plate" and d["violation"] == "no_seatbelt"
    d = (await get(phone)).json()
    assert d["status"] == "needs_plate" and d["violation"] == "phone_use"
    assert d["ai_check"]["changed_from"] == "no_seatbelt"
    assert (await get(unsure)).json()["status"] == "needs_plate"  # an officer looks


def test_every_offence_fits_the_challan_record():
    from app.models import Challan

    for o in OFFENCES.values():
        assert len(o.section) <= Challan.mv_act_section.type.length and len(o.label) <= Challan.offence.type.length


async def test_crew_can_mark_the_new_offences(client, world):
    from app.services import fleet

    assert {"red_light", "no_seatbelt", "phone_use", "no_parking"} <= set(fleet.VIOLATIONS)
    assert all(v in OFFENCES or v == "other" for v in fleet.VIOLATIONS)
