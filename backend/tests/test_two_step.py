"""Two-step sign-in and signing out idle sessions."""

from __future__ import annotations

import time

import jwt

from app.config import settings
from app.core import totp
from tests.conftest import PASSWORD, login


def now_code(secret: str, offset_steps: int = 0) -> str:
    return totp.code_at(secret, int(time.time() // 30) + offset_steps)


def test_codes_match_the_rfc_and_work_once():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238 test key "12345678901234567890"
    assert totp.code_at(secret, 59 // 30) == "287082"
    step = totp.verify(secret, "287082", now=59)
    assert step == 1 and totp.verify(secret, "287082", last_step=step, now=59) is None


async def enable(client, username: str) -> tuple[str, list[str]]:
    await login(client, username)
    s = (await client.post("/api/v1/auth/two-step/setup")).json()
    assert s["uri"].startswith("otpauth://totp/") and "<svg" in s["qr_svg"]
    bad = await client.post("/api/v1/auth/two-step/enable", json={"code": "000000"})
    assert bad.status_code == 422
    r = await client.post("/api/v1/auth/two-step/enable", json={"code": now_code(s["secret"])})
    assert r.status_code == 200, r.text
    return s["secret"], r.json()["recovery_codes"]


async def test_sign_in_needs_the_code_after_the_password(client, world):
    user = world["users"]["z1"]
    secret, recovery = await enable(client, user)
    assert len(recovery) == 8
    client.cookies.clear()
    r = await client.post("/api/v1/auth/login", json={"username": user, "password": PASSWORD})
    assert r.json() == {"two_step": True}
    assert (await client.get("/api/v1/auth/me")).status_code == 401       # no session yet
    assert (await client.post("/api/v1/auth/two-step", json={"code": "123456"})).status_code == 401
    r = await client.post("/api/v1/auth/two-step", json={"code": now_code(secret, 1)})
    assert r.status_code == 200 and r.json()["two_step"] is True
    # a recovery code works once
    client.cookies.clear()
    await client.post("/api/v1/auth/login", json={"username": user, "password": PASSWORD})
    assert (await client.post("/api/v1/auth/two-step", json={"code": recovery[0].upper()})).status_code == 200
    client.cookies.clear()
    await client.post("/api/v1/auth/login", json={"username": user, "password": PASSWORD})
    assert (await client.post("/api/v1/auth/two-step", json={"code": recovery[0]})).status_code == 401
    # an administrator resets it for a lost phone; the officer signs in with the password again
    await login(client, world["users"]["admin"])
    officer = next(o for o in (await client.get("/api/v1/officers")).json() if o["username"] == user)
    assert officer["two_step"] is True
    assert (await client.post(f"/api/v1/officers/{officer['id']}/reset-two-step")).status_code == 200
    await login(client, user)
    assert (await client.get("/api/v1/auth/me")).json()["two_step"] is False


async def test_requiring_two_step_blocks_work_until_set_up(client, world):
    admin = world["users"]["admin"]
    await login(client, admin)
    r = await client.put("/api/v1/settings/features/two_step_sign_in", json={"enabled": True})
    assert r.status_code == 422 and "your own" in r.text          # would lock the admin out
    secret, _ = await enable(client, admin)
    try:
        assert (await client.put("/api/v1/settings/features/two_step_sign_in", json={"enabled": True})).status_code == 200
        await login(client, world["users"]["z2"])
        me = (await client.get("/api/v1/auth/me")).json()
        assert me["must_set_up_two_step"] is True
        assert (await client.get("/api/v1/cases")).status_code == 403
        assert (await client.post("/api/v1/auth/two-step/setup")).status_code == 200  # set-up itself is allowed
    finally:
        client.cookies.clear()
        await client.post("/api/v1/auth/login", json={"username": admin, "password": PASSWORD})
        await client.post("/api/v1/auth/two-step", json={"code": now_code(secret, 1)})
        await client.put("/api/v1/settings/features/two_step_sign_in", json={"enabled": False})


async def test_idle_sessions_end(client, world):
    await login(client, world["users"]["z1b"])
    token = client.cookies.get(settings.session_cookie)
    claims = jwt.decode(token, settings.session_secret, algorithms=["HS256"])
    claims["seen"] = int(time.time()) - settings.idle_minutes * 60 - 5
    client.cookies.set(settings.session_cookie, jwt.encode(claims, settings.session_secret, algorithm="HS256"))
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401 and "without use" in r.text
    # renewed while in use
    await login(client, world["users"]["z1b"])
    claims = jwt.decode(client.cookies.get(settings.session_cookie), settings.session_secret, algorithms=["HS256"])
    claims["seen"] = int(time.time()) - 120
    client.cookies.set(settings.session_cookie, jwt.encode(claims, settings.session_secret, algorithm="HS256"))
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 200 and "session=" in r.headers.get("set-cookie", "")
