"""Request dependencies: the database session, the logged-in officer, the ingest token."""

from __future__ import annotations

import uuid
from typing import Annotated

import time

from fastapi import Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import rbac
from app.core.security import ingest_token_ok, make_session_token, read_session_token
from app.db import get_db
from app.models import Officer

DbSession = Annotated[AsyncSession, Depends(get_db)]


def set_session_cookie(response: Response, officer: Officer, started=None) -> None:
    response.set_cookie(settings.session_cookie, make_session_token(str(officer.id), officer.session_version,
                                                                    started=started),
                        httponly=True, samesite="strict", secure=settings.cookie_secure,
                        max_age=settings.session_hours * 3600, path="/")


async def current_officer(request: Request, response: Response, db: DbSession) -> Officer:
    token = request.cookies.get(settings.session_cookie)
    claims = read_session_token(token) if token else None
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    sub, version, seen, started = claims
    idle = time.time() - seen
    if idle > settings.idle_minutes * 60:
        response.delete_cookie(settings.session_cookie, path="/")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            f"Signed out after {settings.idle_minutes} minutes without use. Please sign in again.")
    try:
        officer = await db.get(Officer, uuid.UUID(sub))
    except ValueError:
        officer = None
    if officer is None or not officer.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account is not active.")
    if version != officer.session_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has ended. Please sign in again.")
    # A new or reset account does nothing until its owner has chosen a password.
    on_auth = request.url.path.startswith(f"{settings.api_v1_prefix}/auth/")
    if officer.must_change_password and not on_auth:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Choose a new password first.")
    if not on_auth and not officer.totp_enabled:
        from app.services import integrations

        if await integrations.feature_on(db, "two_step_sign_in"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up two-step sign-in first.")
    if idle > 60:  # renew "last seen" at most once a minute
        set_session_cookie(response, officer, started)
    return officer


CurrentOfficer = Annotated[Officer, Depends(current_officer)]


def require(*perms: rbac.Permission):
    """The Indicus pattern: endpoints ask for permissions, never for role names."""
    async def check(officer: CurrentOfficer) -> Officer:
        if not rbac.can(officer.role, *perms):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this.")
        return officer

    return check


async def ingest_service(authorization: Annotated[str | None, Header()] = None) -> str:
    if not ingest_token_ok((authorization or "").removeprefix("Bearer ").strip()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid ingest token.")
    return "vision"
