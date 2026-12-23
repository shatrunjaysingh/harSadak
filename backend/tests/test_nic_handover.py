"""NIC e-Challan by file: what goes in it, what never does, and the numbers coming back."""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile

from app.config import settings
from app.db import SessionLocal
from app.models import Camera
from tests.conftest import login
from tests.test_workflow import PLATE, approve


async def test_approved_challans_go_to_nic_in_a_file_without_owner_details(client, world, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    async with SessionLocal() as db:
        (await db.get(Camera, world["cam1"])).device_approval_ref = "JH/TR/167A/2027/04"
        await db.commit()
    _, first = await approve(client, world, "nic1", 70)
    _, second = await approve(client, world, "nic2", 71)
    assert first["challan"]["number"].startswith("HS-CH")

    await login(client, world["users"]["admin"])
    try:
        assert (await client.post("/api/v1/settings/echallan/batches")).status_code == 409  # still off
        await client.put("/api/v1/settings/integrations/echallan", json={"mode": "file", "config": {"state_code": "JH"}})
        r = await client.post("/api/v1/settings/echallan/batches")
        assert r.status_code == 409 and "offence code" in r.text  # the state's NIC codes are needed
        await client.put("/api/v1/settings/integrations/echallan", json={"mode": "file", "config": {
            "state_code": "JH", "code_no_helmet": "194D", "code_triple_riding": "128", "code_wrong_side": "184"}})
        b = (await client.post("/api/v1/settings/echallan/batches")).json()
        assert b["rows"] >= 2 and b["status"] == "ready"

        f = await client.get(f"/api/v1/settings/echallan/batches/{b['id']}/file")
        assert f.status_code == 200 and hashlib.sha256(f.content).hexdigest() == b["sha256"]
        z = zipfile.ZipFile(io.BytesIO(f.content))
        root = b["number"]
        rows = list(csv.DictReader(io.StringIO(z.read(f"{root}/manifest.csv").decode())))
        mine = {r["our_challan_no"]: r for r in rows}
        row = mine[first["challan"]["number"]]
        assert row["action"] == "issue" and row["vehicle_no"] == PLATE and row["device_approval"].startswith("JH/TR")
        assert row["evidence_files"] and row["evidence_sha256"]
        # Every file is fingerprinted, and none of it is the owner.
        sums = dict(line.split("  ")[::-1] for line in z.read(f"{root}/SHA256SUMS").decode().splitlines())
        for name in z.namelist():
            if not name.endswith("SHA256SUMS"):
                assert hashlib.sha256(z.read(name)).hexdigest() == sums[name.removeprefix(f"{root}/")]
        assert b"Sample Owner" not in f.content and b"owner" not in z.read(f"{root}/manifest.csv").lower()
        # Nothing goes twice.
        assert (await client.post("/api/v1/settings/echallan/batches")).status_code == 409

        assert (await client.post(f"/api/v1/settings/echallan/batches/{b['id']}/numbers",
                                  json={"csv": "x"})).status_code == 409  # upload first
        up = await client.post(f"/api/v1/settings/echallan/batches/{b['id']}/uploaded")
        assert up.json()["status"] == "uploaded"
        nic = f"our_challan_no,nic_challan_no\n{first['challan']['number']},JH12345678\nHS-CH-NOPE,JH0\n"
        n = (await client.post(f"/api/v1/settings/echallan/batches/{b['id']}/numbers", json={"csv": nic})).json()
        assert n["recorded"] == 1 and n["not_in_this_file"] == ["HS-CH-NOPE"]

        # Cancelled on appeal after it reached NIC: the next file withdraws it.
        client.cookies.clear()
        await client.post("/api/v1/public/challans/appeal", json={
            "number": second["challan"]["number"], "plate": PLATE, "reason_code": "sold", "statement": "Sold"})
        await login(client, world["users"]["z1b"])
        ap = next(x for x in (await client.get("/api/v1/appeals")).json() if x["challan"] == second["challan"]["number"])
        await client.post(f"/api/v1/appeals/{ap['id']}/decision", json={"decision": "cancelled", "note": "Sale deed seen"})
        await login(client, world["users"]["admin"])
        b2 = (await client.post("/api/v1/settings/echallan/batches")).json()
        z2 = zipfile.ZipFile(io.BytesIO((await client.get(f"/api/v1/settings/echallan/batches/{b2['id']}/file")).content))
        rows2 = list(csv.DictReader(io.StringIO(z2.read(f"{b2['number']}/manifest.csv").decode())))
        assert [(r["action"], r["our_challan_no"]) for r in rows2] == [("withdraw", second["challan"]["number"])]
    finally:
        await client.put("/api/v1/settings/integrations/echallan", json={"mode": "off", "config": {}})
