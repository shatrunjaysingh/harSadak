"""Request dependencies: the database session, the logged-in officer, the ingest token."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import rbac
from app.core.security import ingest_token_ok, read_session_token
from app.db import get_db
from app.models import Officer

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def current_officer(request: Request, db: DbSession) -> Officer:
    token = request.cookies.get(settings.session_cookie)
    claims = read_session_token(token) if token else None
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    sub, version = claims
    try:
        officer = await db.get(Officer, uuid.UUID(sub))
    except ValueError:
        officer = None
    if officer is None or not officer.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account is not active.")
    if version != officer.session_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has ended. Please sign in again.")
    # A new or reset account does nothing until its owner has chosen a password.
    if officer.must_change_password and not request.url.path.startswith(f"{settings.api_v1_prefix}/auth/"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Choose a new password first.")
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
