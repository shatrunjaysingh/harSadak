"""Account management. Three rules, the same as Indicus's member management:

1. You manage only accounts inside your own area, and you can only place an account
   inside your own area.
2. You cannot grant a role ranked above your own, or touch an account ranked above you.
3. You cannot change your own role, area or status: someone else must.

Every change is in the audit chain and ends the account's existing sessions.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, crypto, rbac, scope
from app.core.security import hash_password
from app.models import Jurisdiction, Officer
from app.services import passwords

USERNAME = re.compile(r"^[a-z][a-z0-9._-]{2,40}$")


class OfficerError(ValueError):
    pass


def _check_can_manage(actor: Officer, target: Officer) -> None:
    if actor.id == target.id:
        raise OfficerError("You cannot change your own account here. Ask another administrator.")
    if not scope.covers(actor.jurisdiction_path, target.jurisdiction_path):
        raise LookupError("not found")  # outside the area: does not exist, as everywhere else
    if rbac.rank(target.role) > rbac.rank(actor.role):
        raise OfficerError("That account is ranked above yours.")


async def _check_grant(db: AsyncSession, actor: Officer, role: str, path: str) -> None:
    try:
        r = rbac.Role(role)
    except ValueError:
        raise OfficerError("Unknown role.")
    if rbac.rank(role) > rbac.rank(actor.role):
        raise OfficerError("You cannot give a role ranked above your own.")
    if not scope.covers(actor.jurisdiction_path, path):
        raise OfficerError("You can only place accounts inside your own area.")
    area = await db.get(Jurisdiction, path)
    if area is None:
        raise OfficerError("Unknown area.")
    if r in rbac.STATE_ONLY and area.level != "state":
        raise OfficerError("A state administrator must be assigned to the whole state.")


async def visible(db: AsyncSession, actor: Officer, area: str | None) -> list[Officer]:
    q = (select(Officer).where(scope.visible(Officer.jurisdiction_path, actor.jurisdiction_path, area))
         .order_by(Officer.jurisdiction_path, Officer.full_name))
    return list((await db.execute(q)).scalars())


async def get(db: AsyncSession, actor: Officer, officer_id: uuid.UUID) -> Officer:
    o = await db.get(Officer, officer_id)
    if o is None or not scope.covers(actor.jurisdiction_path, o.jurisdiction_path):
        raise LookupError("not found")
    return o


async def create(db: AsyncSession, actor: Officer, *, username: str, full_name: str, designation: str,
                 badge_no: str, role: str, jurisdiction_path: str) -> tuple[Officer, str]:
    username = username.strip().lower()
    if not USERNAME.match(username):
        raise OfficerError("Usernames are 3-40 lower-case letters, digits, dots or dashes, starting with a letter.")
    await _check_grant(db, actor, role, jurisdiction_path)
    if (await db.execute(select(func.count()).select_from(Officer).where(Officer.username == username))).scalar_one():
        raise OfficerError("That username is taken.")
    temp = passwords.temporary()
    o = Officer(username=username, full_name=full_name.strip(), designation=designation.strip(),
                badge_no=badge_no.strip(), role=role, jurisdiction_path=jurisdiction_path,
                password_hash=hash_password(temp), must_change_password=True, created_by_id=actor.id)
    db.add(o)
    await db.flush()
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="officer.created",
                       record_type="officer", record_id=str(o.id),
                       detail={"username": username, "role": role, "area": jurisdiction_path, "officer": actor.full_name})
    await db.commit()
    return o, temp


async def update(db: AsyncSession, actor: Officer, target: Officer, *, role: str | None = None,
                 jurisdiction_path: str | None = None, active: bool | None = None, full_name: str | None = None,
                 designation: str | None = None, badge_no: str | None = None, phone: str | None = None,
                 camera_alerts: bool | None = None) -> Officer:
    _check_can_manage(actor, target)
    changes: dict = {}
    if phone is not None:
        if phone.strip() and not crypto.phone_digits(phone):
            raise OfficerError("That is not a mobile number (10 digits, or with +91).")
        target.phone_encrypted = crypto.encrypt_json({"phone": crypto.phone_digits(phone)}) if phone.strip() else None
        target.phone_hint = crypto.phone_hint(phone) if phone.strip() else None
        changes["phone"] = True  # the number itself is never copied into the log
        if not phone.strip():
            target.camera_alerts = False
    if camera_alerts is not None and camera_alerts != target.camera_alerts:
        if camera_alerts and not target.phone_encrypted:
            raise OfficerError("Add a mobile number first.")
        changes["camera_alerts"] = [target.camera_alerts, camera_alerts]
        target.camera_alerts = camera_alerts
    if role is not None or jurisdiction_path is not None:
        new_role, new_path = role or target.role, jurisdiction_path or target.jurisdiction_path
        await _check_grant(db, actor, new_role, new_path)
        if new_role != target.role:
            changes["role"] = [target.role, new_role]
        if new_path != target.jurisdiction_path:
            changes["area"] = [target.jurisdiction_path, new_path]
        target.role, target.jurisdiction_path = new_role, new_path
    if active is not None and active != target.active:
        changes["active"] = [target.active, active]
        target.active = active
    for field, value in (("full_name", full_name), ("designation", designation), ("badge_no", badge_no)):
        if value is not None and value.strip() and value.strip() != getattr(target, field):
            changes[field] = True  # names are not copied into the log
            setattr(target, field, value.strip())
    if not changes:
        return target
    if {"role", "area", "active"} & changes.keys():
        target.session_version += 1
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="officer.updated",
                       record_type="officer", record_id=str(target.id),
                       detail={"username": target.username, "changes": changes, "officer": actor.full_name})
    await db.commit()
    return target


async def reset_password(db: AsyncSession, actor: Officer, target: Officer) -> str:
    _check_can_manage(actor, target)
    temp = passwords.temporary()
    target.password_hash = hash_password(temp)
    target.must_change_password = True
    target.session_version += 1
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="officer.password_reset",
                       record_type="officer", record_id=str(target.id),
                       detail={"username": target.username, "officer": actor.full_name})
    await db.commit()
    return temp


async def reset_two_step(db: AsyncSession, actor: Officer, target: Officer) -> None:
    """For an officer who lost their phone. They set it up again at their next sign-in."""
    _check_can_manage(actor, target)
    target.totp_enabled, target.totp_secret_encrypted, target.totp_pending_encrypted = False, None, None
    target.recovery_codes, target.totp_last_step = None, None
    target.session_version += 1
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="officer.two_step_reset",
                       record_type="officer", record_id=str(target.id),
                       detail={"username": target.username, "officer": actor.full_name})
    await db.commit()
