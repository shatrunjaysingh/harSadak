"""Officer sign-in. Officers sign in here only, never to Indicus."""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentOfficer, DbSession
from app.config import settings
from app.core import audit
from app.core.security import check_password, make_session_token
from app.models import Officer

router = APIRouter(prefix="/auth", tags=["auth"])

_FAILS: dict[str, list[float]] = defaultdict(list)
MAX_FAILS, WINDOW_S = 5, 15 * 60


def reset_for_tests() -> None:
    _FAILS.clear()


class LoginIn(BaseModel):
    username: str
    password: str


def officer_out(o: Officer) -> dict[str, Any]:
    return {"id": str(o.id), "username": o.username, "full_name": o.full_name, "designation": o.designation,
            "badge_no": o.badge_no, "role": o.role, "jurisdiction_path": o.jurisdiction_path}


@router.get("/config")
async def auth_config() -> dict[str, Any]:
    return {"product_name": settings.product_name, "demo_mode": settings.demo_mode}


@router.post("/login")
async def login(body: LoginIn, response: Response, db: DbSession) -> dict[str, Any]:
    name = body.username.strip().lower()
    now = time.monotonic()
    _FAILS[name] = [t for t in _FAILS[name] if now - t < WINDOW_S]
    if len(_FAILS[name]) >= MAX_FAILS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts. Try again in 15 minutes.")
    officer = (await db.execute(select(Officer).where(Officer.username == name))).scalar_one_or_none()
    if officer is None or not officer.active or not check_password(body.password, officer.password_hash):
        _FAILS[name].append(now)
        await audit.record(db, actor_type="system", actor_id="auth", action="officer.login_failed",
                           record_type="officer", record_id=name)
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password.")
    _FAILS.pop(name, None)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="officer.login",
                       record_type="officer", record_id=str(officer.id), detail={"username": name})
    await db.commit()
    response.set_cookie(settings.session_cookie, make_session_token(str(officer.id)), httponly=True,
                        samesite="strict", secure=settings.cookie_secure, max_age=settings.session_hours * 3600,
                        path="/")
    return officer_out(officer)


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(settings.session_cookie, path="/")
    return {"ok": True}


@router.get("/me")
async def me(officer: CurrentOfficer) -> dict[str, Any]:
    return officer_out(officer)
