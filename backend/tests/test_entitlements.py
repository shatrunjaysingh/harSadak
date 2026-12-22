"""Accounts and settings: nobody gains more than they have, nobody reaches outside
their area, and secrets never come back out."""

from __future__ import annotations

from tests.conftest import PASSWORD, ingest, login


async def new_officer(client, role, path, username):
    return await client.post("/api/v1/officers", json={"username": username, "full_name": "New Person",
                                                       "designation": "SI", "badge_no": "X1", "role": role,
                                                       "jurisdiction_path": path})


async def test_admin_manages_only_their_area_and_rank(client, world):
    s = world["s"].lower()
    await login(client, world["users"]["dadmin"])
    ok = await new_officer(client, "reviewer", world["z1"], f"new.{s}")
    assert ok.status_code == 201 and len(ok.json()["temporary_password"]) >= 16
    # Above their rank, outside their area, and state-only roles are refused.
    assert (await new_officer(client, "state_admin", world["dist"], f"x1.{s}")).status_code == 409
    assert (await new_officer(client, "reviewer", "JH", f"x2.{s}")).status_code == 409
    # Cannot change themselves.
    me = (await client.get("/api/v1/auth/me")).json()
    assert (await client.patch(f"/api/v1/officers/{me['id']}", json={"role": "viewer"})).status_code == 409
    # A reviewer cannot manage accounts at all.
    await login(client, world["users"]["z1"])
    assert (await new_officer(client, "viewer", world["z1"], f"x3.{s}")).status_code == 403


async def test_new_account_must_change_password_and_reset_ends_sessions(client, world):
    s = world["s"].lower()
    await login(client, world["users"]["dadmin"])
    made = (await new_officer(client, "reviewer", world["z2"], f"fresh.{s}")).json()
    client.cookies.clear()
    r = await client.post("/api/v1/auth/login", json={"username": f"fresh.{s}", "password": made["temporary_password"]})
    assert r.json()["must_change_password"]
    assert (await client.get("/api/v1/cases")).status_code == 403
    weak = await client.post("/api/v1/auth/password", json={"current": made["temporary_password"], "new": "password"})
    assert weak.status_code == 422
    good = await client.post("/api/v1/auth/password", json={"current": made["temporary_password"],
                                                            "new": "a long sentence for the test"})
    assert good.status_code == 200
    assert (await client.get("/api/v1/cases")).status_code == 200
    officer_cookie = dict(client.cookies)

    await login(client, world["users"]["dadmin"])
    assert (await client.post(f"/api/v1/officers/{made['id']}/reset-password")).status_code == 200
    client.cookies.clear()
    client.cookies.update(officer_cookie)
    assert (await client.get("/api/v1/cases")).status_code == 401  # the old session is gone


async def test_permissions_are_listed_and_enforced(client, world):
    await login(client, world["users"]["auditor"])
    me = (await client.get("/api/v1/auth/me")).json()
    assert "audit:read" in me["permissions"] and "case:decide" not in me["permissions"]
    assert (await client.get("/api/v1/audit/log")).status_code == 200
    c = await ingest(client, world["cam1"], track="aud", seed=40)
    d = (await client.get(f"/api/v1/cases/{c['case_id']}")).json()
    r = await client.post(f"/api/v1/cases/{c['case_id']}/plate", json={"plate": "JH01XX0001"})
    assert r.status_code == 409 and d["id"]
    assert (await client.get("/api/v1/settings/integrations")).status_code == 403


async def test_integration_secrets_never_come_back(client, world):
    await login(client, world["users"]["admin"])
    r = await client.put("/api/v1/settings/integrations/sms", json={
        "mode": "live", "config": {"sender_id": "HRSDAK", "nonsense": "dropped"}, "secret": "super-secret-key-123"})
    assert r.status_code == 200
    body = r.text + (await client.get("/api/v1/settings/integrations")).text
    assert "super-secret-key-123" not in body and "nonsense" not in body
    assert r.json()["secret_set"] is True
    t = (await client.post("/api/v1/settings/integrations/vahan/test")).json()
    assert t["last_test_ok"] is True and "sample" in t["last_test_message"].lower()
    await client.put("/api/v1/settings/integrations/sms", json={"mode": "off", "config": {}})
