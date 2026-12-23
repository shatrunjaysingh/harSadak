"""Is the server itself all right? Checked every 5 minutes; a change is sent by SMS or
WhatsApp (through Indicus) to the state administrators who keep a mobile on record,
and again every 24 hours while it lasts.

    disk       free space where the evidence is kept
    backup     the nightly encrypted backup finished in the last 26 hours
    restore    the monthly restore drill (deploy/restore-drill.sh) passed in the last 35 days
    sending    messages to people are going out (not stuck, not failing)
    nic_files  NIC hand-over files are uploaded, and NIC's numbers come back
    payments   NIC's payment report is recorded at least monthly
    manager    the camera manager is asking for its cameras (it does every minute)
    audit      the audit log's hash chain is unbroken (checked daily)

Every change of state is in the audit log. Nothing personal is in any alert.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import audit
from app.models import AuditEntry, Camera, Challan, NicBatch, Officer, OutboxMessage, Policy

log = logging.getLogger(__name__)

KEY = "server_health"
EVERY_S = 300
REPEAT = timedelta(hours=24)
LABELS = {
    "disk": "Disk space", "backup": "Backup", "restore": "Restore drill", "sending": "Messages to people", "nic_files": "NIC hand-over files",
    "payments": "NIC payment report", "manager": "Camera manager", "audit": "Audit log",
    "fonts": "Challan notice fonts",
}


def _age(at: datetime | None, now: datetime) -> str:
    if at is None:
        return "never"
    h = (now - at).total_seconds() / 3600
    return f"{h:.0f} hours ago" if h < 48 else f"{h / 24:.0f} days ago"


async def _last(db: AsyncSession, action: str) -> datetime | None:
    return (await db.execute(select(func.max(AuditEntry.at)).where(AuditEntry.action == action))).scalar()


async def checks(db: AsyncSession, now: datetime, state: dict[str, Any]) -> dict[str, tuple[bool | None, str]]:
    """{check: (ok, what was found)}; ok None means it does not apply here."""
    out: dict[str, tuple[bool | None, str]] = {}

    # disk
    try:
        settings.evidence_dir.mkdir(parents=True, exist_ok=True)
        u = shutil.disk_usage(settings.evidence_dir)
        free_gb, share = u.free / 1e9, u.free / u.total
        ok = free_gb >= settings.disk_min_free_gb and share >= 0.10
        out["disk"] = (ok, f"{free_gb:.0f} GB free ({share:.0%})")
    except OSError as e:
        out["disk"] = (False, f"cannot read the evidence folder: {type(e).__name__}")

    # backup
    if settings.backup_dir is None:
        out["backup"] = (None, "no backup folder set (development)")
    else:
        f = settings.backup_dir / "last-ok.json"
        try:
            info = json.loads(f.read_text())
            at = datetime.fromisoformat(info["at"])
            out["backup"] = (now - at <= timedelta(hours=26), f"last finished {_age(at, now)}")
        except (OSError, ValueError, KeyError):
            out["backup"] = (False, "no backup has finished yet")
        # A backup nobody has restored is a hope, not a backup.
        try:
            d = json.loads((settings.backup_dir / "last-drill.json").read_text())
            at = datetime.fromisoformat(d["at"])
            if not d.get("ok"):
                out["restore"] = (False, f"the last drill failed ({_age(at, now)}): run deploy/restore-drill.sh by hand to see why")
            else:
                out["restore"] = (now - at <= timedelta(days=35), f"last passed {_age(at, now)}")
        except (OSError, ValueError, KeyError):
            out["restore"] = (False, "no restore drill has passed yet")

    # sending
    stuck = (await db.execute(select(func.count()).select_from(OutboxMessage).where(
        OutboxMessage.kind.in_(("sms", "whatsapp")), OutboxMessage.status == "queued",
        OutboxMessage.created_at < now - timedelta(hours=1)))).scalar() or 0
    failed = (await db.execute(select(func.count()).select_from(OutboxMessage).where(
        OutboxMessage.kind.in_(("sms", "whatsapp")), OutboxMessage.status == "failed",
        OutboxMessage.created_at >= now - timedelta(days=1)))).scalar() or 0
    out["sending"] = (stuck == 0 and failed < 10, f"{stuck} waiting over an hour, {failed} failed today")

    # NIC files
    old_ready = (await db.execute(select(func.count()).select_from(NicBatch).where(
        NicBatch.status == "ready", NicBatch.made_at < now - timedelta(days=3)))).scalar() or 0
    no_numbers = (await db.execute(select(func.count()).select_from(NicBatch).where(
        NicBatch.status == "uploaded", NicBatch.uploaded_at < now - timedelta(days=7)))).scalar() or 0
    out["nic_files"] = (old_ready == 0 and no_numbers == 0,
                        f"{old_ready} files not uploaded after 3 days, {no_numbers} without NIC's numbers after 7 days")

    # payments
    real_old = (await db.execute(select(func.count()).select_from(Challan).where(
        Challan.demo.is_(False), Challan.issued_at < now - timedelta(days=35)))).scalar() or 0
    if not real_old:
        out["payments"] = (None, "no real challan older than 35 days")
    else:
        last = await _last(db, "nic.payments_recorded")
        out["payments"] = (last is not None and now - last <= timedelta(days=35), f"last recorded {_age(last, now)}")

    # camera manager
    streamed = (await db.execute(select(func.count()).select_from(Camera).where(
        Camera.enabled.is_(True), (Camera.stream_encrypted.is_not(None)) | (Camera.ingest == "depot")))).scalar() or 0
    if not streamed:
        out["manager"] = (None, "no camera for it to run")
    else:
        last = await _last(db, "camera.manager_read")
        out["manager"] = (last is not None and now - last <= timedelta(minutes=10),
                          f"last asked {_age(last, now) if last and now - last > timedelta(hours=1) else 'recently' if last else 'never'}")

    # the owner's notice in Hindi (and Santali) needs its fonts on this server
    from app.services import notice

    gone = notice.missing()
    out["fonts"] = (not gone, "Hindi and Latin fonts found" if not gone
                    else "fonts missing: install the fonts-noto-core package")

    # audit chain, once a day
    a = state.get("audit") or {}
    checked = datetime.fromisoformat(a["checked_at"]) if a.get("checked_at") else None
    if checked and now - checked < timedelta(days=1):
        out["audit"] = (a.get("ok"), a.get("detail", ""))
    else:
        c = await audit.verify_chain(db)
        out["audit"] = (c.ok, f"{c.entries} entries checked" if c.ok
                        else f"{c.entries} entries checked, broken at entry {c.first_bad_seq}")
        state["audit_checked_at"] = now.isoformat()
    return out


async def _recipients(db: AsyncSession) -> list[Officer]:
    rows = (await db.execute(select(Officer).where(Officer.active.is_(True), Officer.phone_encrypted.is_not(None)))).scalars()
    return [o for o in rows if "/" not in o.jurisdiction_path and o.role in ("state_admin", "admin")]


async def run(db: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    """One round of checks. Returns the stored state: {check: {ok, detail, since, alerted_at}}."""
    from app.services import messages, workflow

    now = now or datetime.now(UTC)
    row = await db.get(Policy, KEY) or Policy(key=KEY, value={})
    state: dict[str, Any] = dict(row.value.get("v") or {})
    scratch: dict[str, Any] = dict(state)
    found = await checks(db, now, scratch)
    when = now.astimezone(messages.notices_ist()).strftime("%d %b %H:%M")
    people = None
    for key, (ok, detail) in found.items():
        before = state.get(key) or {}
        entry = {**before, "ok": ok, "detail": detail}
        if key == "audit" and scratch.get("audit_checked_at"):
            entry["checked_at"] = scratch["audit_checked_at"]
        changed = before.get("ok") != ok
        if changed:
            entry["since"] = now.isoformat()
            if ok is not None:
                await audit.record(db, actor_type="service", actor_id="server-health",
                                   action="server.problem" if ok is False else "server.recovered",
                                   record_type="server", record_id=key, detail={"check": key, "found": detail})
        due = ok is False and (changed or not before.get("alerted_at")
                               or now - datetime.fromisoformat(before["alerted_at"]) >= REPEAT)
        back = ok is True and changed and before.get("ok") is False
        if due or back:
            people = people if people is not None else await _recipients(db)
            for o in people:
                text = (f"{settings.product_name} server: {LABELS[key]} is OK again ({detail})." if back else
                        f"{settings.product_name} server problem: {LABELS[key]}. {detail} (since {when}). Please check.")
                m = workflow.queue(db, "sms", "alert", str(o.id), text)
                m.facts = {"check": key, "problem": LABELS[key], "detail": detail, "since": when, "back": back}
            entry["alerted_at"] = now.isoformat() if due else None
        state[key] = entry
    row.value = {"v": state}
    db.add(row)
    await db.commit()
    return state


async def run_forever(session_factory) -> None:
    while True:
        try:
            async with session_factory() as db:
                await run(db)
        except Exception as e:  # noqa: BLE001 - the watch must not die
            log.warning("server health check failed: %s", type(e).__name__)
        await asyncio.sleep(EVERY_S)
