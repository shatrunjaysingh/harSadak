"""Request dependencies: the database session, the logged-in officer, the ingest token."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import ingest_token_ok, read_session_token
from app.db import get_db
from app.models import Officer

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def current_officer(request: Request, db: DbSession) -> Officer:
    token = request.cookies.get(settings.session_cookie)
    sub = read_session_token(token) if token else None
    if sub is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    try:
        officer = await db.get(Officer, uuid.UUID(sub))
    except ValueError:
        officer = None
    if officer is None or not officer.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account is not active.")
    return officer


CurrentOfficer = Annotated[Officer, Depends(current_officer)]


def require_role(*roles: str):
    async def check(officer: CurrentOfficer) -> Officer:
        if officer.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this.")
        return officer

    return check


async def ingest_service(authorization: Annotated[str | None, Header()] = None) -> str:
    if not ingest_token_ok((authorization or "").removeprefix("Bearer ").strip()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid ingest token.")
    return "vision"
