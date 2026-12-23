from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import CurrentOfficer, DbSession, require
from app.core import rbac
from app.core.rbac import Permission
from app.models import Officer
from app.services import officers

router = APIRouter(prefix="/officers", tags=["officers"], dependencies=[Depends(require(Permission.OFFICER_READ))])
write = Depends(require(Permission.OFFICER_WRITE))


def out(o: Officer) -> dict[str, Any]:
    return {"id": str(o.id), "username": o.username, "full_name": o.full_name, "designation": o.designation,
            "badge_no": o.badge_no, "role": o.role, "jurisdiction_path": o.jurisdiction_path, "active": o.active,
            "must_change_password": o.must_change_password, "two_step": o.totp_enabled,
            "phone_hint": o.phone_hint, "camera_alerts": o.camera_alerts,
            "last_login_at": o.last_login_at.isoformat() if o.last_login_at else None,
            "created_at": o.created_at.isoformat()}


@router.get("/roles")
async def roles(officer: CurrentOfficer) -> list[dict[str, Any]]:
    """Every role, what it can do, and whether you may give it."""
    mine = rbac.rank(officer.role)
    return [{"role": r.value, "label": rbac.ROLE_LABEL[r], "permissions": sorted(rbac.ROLE_PERMISSIONS[r]),
             "grantable": rbac.can(officer.role, Permission.OFFICER_WRITE) and rbac.ROLE_RANK[r] <= mine,
             "state_only": r in rbac.STATE_ONLY} for r in rbac.Role]


@router.get("")
async def list_officers(db: DbSession, officer: CurrentOfficer, area: str | None = None) -> list[dict[str, Any]]:
    return [out(o) for o in await officers.visible(db, officer, area)]


class OfficerIn(BaseModel):
    username: str = Field(max_length=40)
    full_name: str = Field(min_length=2, max_length=128)
    designation: str = Field(min_length=2, max_length=128)
    badge_no: str = Field(min_length=1, max_length=32)
    role: str
    jurisdiction_path: str


def _errors(fn):
    async def wrapped(*a, **k):
        try:
            return await fn(*a, **k)
        except LookupError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found.")
        except officers.OfficerError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    return wrapped


@router.post("", status_code=201, dependencies=[write])
async def create(body: OfficerIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    @_errors
    async def go():
        o, temp = await officers.create(db, officer, **body.model_dump())
        # Shown once, to the administrator, to hand over in person. Never stored readable.
        return {**out(o), "temporary_password": temp}
    return await go()


class OfficerPatch(BaseModel):
    role: str | None = None
    jurisdiction_path: str | None = None
    active: bool | None = None
    full_name: str | None = Field(None, max_length=128)
    designation: str | None = Field(None, max_length=128)
    badge_no: str | None = Field(None, max_length=32)
    #: Mobile for camera alerts. "" removes it. Stored encrypted; only the last 4 digits come back.
    phone: str | None = Field(None, max_length=20)
    camera_alerts: bool | None = None


@router.patch("/{officer_id}", dependencies=[write])
async def update(officer_id: uuid.UUID, body: OfficerPatch, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    @_errors
    async def go():
        target = await officers.get(db, officer, officer_id)
        return out(await officers.update(db, officer, target, **body.model_dump(exclude_none=True)))
    return await go()


@router.post("/{officer_id}/reset-two-step", dependencies=[write])
async def reset_two_step(officer_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    @_errors
    async def go():
        target = await officers.get(db, officer, officer_id)
        await officers.reset_two_step(db, officer, target)
        return {"ok": True}
    return await go()


@router.post("/{officer_id}/reset-password", dependencies=[write])
async def reset(officer_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    @_errors
    async def go():
        target = await officers.get(db, officer, officer_id)
        return {"temporary_password": await officers.reset_password(db, officer, target)}
    return await go()
