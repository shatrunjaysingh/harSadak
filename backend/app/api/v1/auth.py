"""Officer sign-in. Officers sign in here only, never to Indicus."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentOfficer, DbSession, set_session_cookie
from app.config import settings
from app.core import audit, crypto, rbac, totp
from app.core.security import check_password, hash_password, make_two_step_token, read_two_step_token
from app.models import Officer
from app.services.passwords import PasswordError, check_strength

router = APIRouter(prefix="/auth", tags=["auth"])

_FAILS: dict[str, list[float]] = defaultdict(list)
MAX_FAILS, WINDOW_S = 5, 15 * 60


def reset_for_tests() -> None:
    _FAILS.clear()


class LoginIn(BaseModel):
    username: str
    password: str


def officer_out(o: Officer, two_step_required: bool = False) -> dict[str, Any]:
    return {"id": str(o.id), "username": o.username, "full_name": o.full_name, "designation": o.designation,
            "badge_no": o.badge_no, "role": o.role, "jurisdiction_path": o.jurisdiction_path,
            "permissions": sorted(rbac.permissions(o.role)), "must_change_password": o.must_change_password,
            "two_step": o.totp_enabled, "two_step_required": two_step_required,
            "must_set_up_two_step": two_step_required and not o.totp_enabled,
            "recovery_codes_left": len(o.recovery_codes or [])}


async def _required(db) -> bool:
    from app.services import integrations

    return await integrations.feature_on(db, "two_step_sign_in")


def _limited(key: str) -> None:
    now = time.monotonic()
    _FAILS[key] = [t for t in _FAILS[key] if now - t < WINDOW_S]
    if len(_FAILS[key]) >= MAX_FAILS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts. Try again in 15 minutes.")


@router.get("/config")
async def auth_config() -> dict[str, Any]:
    return {"product_name": settings.product_name, "demo_mode": settings.demo_mode,
            "idle_minutes": settings.idle_minutes}


@router.post("/login")
async def login(body: LoginIn, response: Response, db: DbSession) -> dict[str, Any]:
    name = body.username.strip().lower()
    now = time.monotonic()
    _limited(name)
    officer = (await db.execute(select(Officer).where(Officer.username == name))).scalar_one_or_none()
    if officer is None or not officer.active or not await asyncio.to_thread(check_password, body.password, officer.password_hash):
        _FAILS[name].append(now)
        await audit.record(db, actor_type="system", actor_id="auth", action="officer.login_failed",
                           record_type="officer", record_id=name)
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password.")
    _FAILS.pop(name, None)
    if officer.totp_enabled:
        # The password was right; the session comes only with the code.
        response.set_cookie(settings.two_step_cookie, make_two_step_token(str(officer.id), officer.session_version),
                            httponly=True, samesite="strict", secure=settings.cookie_secure,
                            max_age=settings.two_step_minutes * 60, path=f"{settings.api_v1_prefix}/auth")
        return {"two_step": True}
    return await _sign_in(db, response, officer, "password")


async def _sign_in(db, response: Response, officer: Officer, method: str) -> dict[str, Any]:
    officer.last_login_at = datetime.now(UTC)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="officer.login",
                       record_type="officer", record_id=str(officer.id),
                       detail={"username": officer.username, "method": method})
    await db.commit()
    set_session_cookie(response, officer)
    return officer_out(officer, await _required(db))


class CodeIn(BaseModel):
    code: str


def _use_code(officer: Officer, code: str) -> str | None:
    """'app' or 'recovery' if the code is right (and uses it up), else None."""
    if officer.totp_secret_encrypted:
        step = totp.verify(crypto.decrypt_json(officer.totp_secret_encrypted)["s"], code, officer.totp_last_step)
        if step is not None:
            officer.totp_last_step = step
            return "app"
    h = totp.hash_recovery(code)
    if h in (officer.recovery_codes or []):
        officer.recovery_codes = [c for c in officer.recovery_codes if c != h]
        return "recovery"
    return None


@router.post("/two-step")
async def two_step(body: CodeIn, request: Request, response: Response, db: DbSession) -> dict[str, Any]:
    claims = read_two_step_token(request.cookies.get(settings.two_step_cookie, ""))
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again: the code must follow the password within "
                                                          f"{settings.two_step_minutes} minutes.")
    officer = await db.get(Officer, uuid.UUID(claims[0]))
    if officer is None or not officer.active or officer.session_version != claims[1] or not officer.totp_enabled:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again.")
    key = f"two-step:{officer.id}"
    _limited(key)
    method = _use_code(officer, body.code)
    if method is None:
        _FAILS[key].append(time.monotonic())
        await audit.record(db, actor_type="system", actor_id="auth", action="officer.two_step_failed",
                           record_type="officer", record_id=str(officer.id))
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That code is not right. Use the newest code in the app.")
    _FAILS.pop(key, None)
    response.delete_cookie(settings.two_step_cookie, path=f"{settings.api_v1_prefix}/auth")
    return await _sign_in(db, response, officer, f"password+{method}")


@router.post("/two-step/setup")
async def two_step_setup(db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    """A new secret, kept aside until the officer proves the app has it."""
    import segno

    secret = totp.new_secret()
    officer.totp_pending_encrypted = crypto.encrypt_json({"s": secret})
    await db.commit()
    link = totp.uri(secret, officer.username, settings.product_name)
    svg = segno.make(link, error="m").svg_inline(scale=5, dark="#111", light="#fff")
    return {"secret": secret, "uri": link, "qr_svg": svg}


@router.post("/two-step/enable")
async def two_step_enable(body: CodeIn, response: Response, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    if not officer.totp_pending_encrypted:
        raise HTTPException(status.HTTP_409_CONFLICT, "Start the set-up again.")
    secret = crypto.decrypt_json(officer.totp_pending_encrypted)["s"]
    step = totp.verify(secret, body.code)
    if step is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That code is not right. Check the phone's time "
                                                                  "is set automatically, and use the newest code.")
    codes = totp.recovery_codes()
    officer.totp_secret_encrypted, officer.totp_pending_encrypted = officer.totp_pending_encrypted, None
    officer.totp_enabled, officer.totp_last_step = True, step
    officer.recovery_codes = [totp.hash_recovery(c) for c in codes]
    officer.session_version += 1  # sessions started without the code end
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="officer.two_step_enabled",
                       record_type="officer", record_id=str(officer.id))
    await db.commit()
    set_session_cookie(response, officer)
    return {"recovery_codes": codes, "officer": officer_out(officer, await _required(db))}


@router.post("/two-step/recovery-codes")
async def new_recovery_codes(body: CodeIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    if not officer.totp_enabled or _use_code(officer, body.code) != "app":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a code from the app.")
    codes = totp.recovery_codes()
    officer.recovery_codes = [totp.hash_recovery(c) for c in codes]
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="officer.recovery_codes_renewed",
                       record_type="officer", record_id=str(officer.id))
    await db.commit()
    return {"recovery_codes": codes}


class DisableIn(BaseModel):
    password: str


@router.post("/two-step/disable")
async def two_step_disable(body: DisableIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    if await _required(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step sign-in is required here; it cannot be switched off.")
    if not await asyncio.to_thread(check_password, body.password, officer.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your password is wrong.")
    officer.totp_enabled, officer.totp_secret_encrypted, officer.recovery_codes = False, None, None
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="officer.two_step_disabled",
                       record_type="officer", record_id=str(officer.id))
    await db.commit()
    return officer_out(officer, False)


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(settings.session_cookie, path="/")
    return {"ok": True}


@router.get("/me")
async def me(db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    return officer_out(officer, await _required(db))


class PasswordIn(BaseModel):
    current: str
    new: str


@router.post("/password")
async def change_password(body: PasswordIn, response: Response, db: DbSession,
                          officer: CurrentOfficer) -> dict[str, Any]:
    if not await asyncio.to_thread(check_password, body.current, officer.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your current password is wrong.")
    try:
        check_strength(body.new, officer.username)
    except PasswordError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
    if await asyncio.to_thread(check_password, body.new, officer.password_hash):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a password you have not used here.")
    officer.password_hash = await asyncio.to_thread(hash_password, body.new)
    officer.must_change_password = False
    officer.session_version += 1  # every other session of this account ends
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="officer.password_changed",
                       record_type="officer", record_id=str(officer.id))
    await db.commit()
    set_session_cookie(response, officer)
    return officer_out(officer, await _required(db))
