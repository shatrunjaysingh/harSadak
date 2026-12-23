"""Messages to people, sent through Indicus Chat & Messaging.

Everything that goes to a person waits in the outbox (models/workflow.py), written in
the same transaction as the decision that caused it. This module delivers it:

    warning   to the vehicle owner          no fine; from a camera case or a citizen report
    challan   to the vehicle owner          the e-challan notice, or its cancellation
    report    to the person who reported    what happened to their report
    alert     to a supervisor               a camera in their area stopped sending video
              to a state administrator      a server problem (services/server_health.py)

Indicus sends it on the workspace's own WhatsApp number, falling back to SMS, and
keeps the opt-outs, the message log and the delivery receipts. Each message carries
our reference (harsadak:<outbox id>), so a retry after a timeout never sends twice.

Personal details are read only here, at the moment of sending: the mobile number and
the owner's name are decrypted, put in the message and handed to Indicus, and never
stored anywhere else or logged. A demonstration challan is never sent, and neither
is a message whose mobile number is not a real one (the sample registry's are not).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import crypto
from app.models import Challan, CitizenReport, Officer, OutboxMessage, VehicleLookup, Warning
from app.services import integrations, notices

log = logging.getLogger(__name__)

PERSON_KINDS = ("sms", "whatsapp")
MAX_TRIES = 6
#: How long delivery receipts are followed after a message went.
FOLLOW_RECEIPTS = timedelta(days=2)
FINAL = ("delivered", "read", "failed")


class NotSendable(Exception):
    """This message can never go (no mobile, a demonstration challan). Said once, not retried."""


def ref(m: OutboxMessage) -> str:
    return f"harsadak:{m.id}"


def backoff(attempts: int) -> timedelta:
    return timedelta(minutes=min(2 ** attempts, 240))


# --- who it goes to -------------------------------------------------------------------

async def _owner_of_case(db: AsyncSession, case_id: uuid.UUID) -> dict[str, Any]:
    lk = (await db.execute(select(VehicleLookup).where(VehicleLookup.case_id == case_id)
                           .order_by(VehicleLookup.looked_up_at.desc()).limit(1))).scalar_one_or_none()
    if lk is None or not lk.owner_encrypted:
        raise NotSendable("The registry gave no owner for this vehicle.")
    return {**crypto.decrypt_json(lk.owner_encrypted), "plate": lk.plate}


async def recipient(db: AsyncSession, m: OutboxMessage) -> dict[str, str]:
    """{phone, owner, plate} for this message. Raises NotSendable when there is none."""
    target = uuid.UUID(m.target_id)
    if m.target_type == "warning":
        w = await db.get(Warning, target)
        if w is None:
            raise NotSendable("The warning is gone.")
        if w.case_id:
            who = await _owner_of_case(db, w.case_id)
        else:
            rep = await db.get(CitizenReport, w.report_id)
            if rep is None or not rep.owner_encrypted:
                raise NotSendable("The registry gave no owner for this vehicle.")
            who = {**crypto.decrypt_json(rep.owner_encrypted), "plate": rep.plate or ""}
    elif m.target_type == "challan":
        ch = await db.get(Challan, target)
        if ch is None:
            raise NotSendable("The challan is gone.")
        if ch.demo:
            raise NotSendable("A demonstration challan is never sent to anybody.")
        who = await _owner_of_case(db, ch.case_id)
    elif m.target_type == "report":
        rep = await db.get(CitizenReport, target)
        if rep is None or not rep.reporter_contact_encrypted:
            raise NotSendable("The reporter left no mobile number.")
        who = {"mobile": crypto.decrypt_json(rep.reporter_contact_encrypted).get("contact", ""), "owner": "", "plate": ""}
    elif m.target_type == "alert":
        o = await db.get(Officer, target)
        if o is None or not o.active or not o.phone_encrypted:
            raise NotSendable("The officer has no mobile for alerts, or is no longer active.")
        who = {"mobile": crypto.decrypt_json(o.phone_encrypted).get("phone", ""), "owner": o.full_name, "plate": ""}
    else:
        raise NotSendable(f"Unknown message type {m.target_type}.")
    phone = crypto.phone_digits(who.get("mobile"))
    if not phone:
        raise NotSendable("No real mobile number on record.")
    return {"phone": phone, "owner": str(who.get("owner") or "").strip() or "Vahan malik", "plate": who.get("plate") or ""}


# --- what it says ---------------------------------------------------------------------

def _template_key(m: OutboxMessage) -> str:
    if m.target_type == "challan" and (m.facts or {}).get("cancelled"):
        return "cancelled"
    if m.target_type == "alert" and (m.facts or {}).get("check"):
        return "system"
    return m.target_type


def _params(m: OutboxMessage, who: dict[str, str]) -> list[str]:
    f = m.facts or {}
    key = _template_key(m)
    if key == "warning":
        return [who["owner"], who["plate"], f.get("number", ""), f.get("offence", ""), f.get("place", ""), f.get("when", "")]
    if key == "challan":
        return [who["owner"], who["plate"], f.get("number", ""), f.get("offence", ""), f.get("place", ""),
                f.get("when", ""), f.get("fine", "")]
    if key == "cancelled":
        return [who["owner"], who["plate"], f.get("number", "")]
    if key == "report":
        return [f.get("reference", ""), f.get("outcome", "")]
    if key == "system":
        return [("OK: " if f.get("back") else "") + f.get("problem", ""), f.get("detail", ""), f.get("since", "")]
    return [f.get("camera", ""), f.get("place", ""), f.get("since", "")]


def payload(m: OutboxMessage, who: dict[str, str], cfg: dict[str, str]) -> dict[str, Any]:
    text = notices.fill(m.body or "", owner=who["owner"], plate=who["plate"])
    key = _template_key(m)
    out: dict[str, Any] = {
        "to": who["phone"],
        "text": text[:1000],
        "order": [c.strip() for c in (cfg.get("order") or "whatsapp,sms").split(",") if c.strip()],
        "purpose": "transactional",
        "ref": ref(m),
    }
    if cfg.get(f"wa_{key}"):
        out["whatsapp_template"] = {"name": cfg[f"wa_{key}"], "language": cfg.get("language") or "hi",
                                    "params": [str(p)[:200] for p in _params(m, who)]}
    if cfg.get(f"dlt_{key}"):
        out["sms_template"] = {"id": cfg[f"dlt_{key}"], "values": [str(p)[:200] for p in _params(m, who)]}
    return out


# --- Indicus --------------------------------------------------------------------------

async def _client(db: AsyncSession) -> httpx.AsyncClient | None:
    conn = await integrations.get(db, "messages")
    base = await integrations.get(db, "indicus")
    url = (base.config.get("base_url") or "").rstrip("/")
    if conn.mode != "live" or not conn.secret_encrypted or not url:
        return None
    return httpx.AsyncClient(
        base_url=url + settings.indicus_api_prefix, timeout=20,
        headers={"Authorization": f"Bearer {integrations.secret(conn)}",
                 "X-Workspace-Id": base.config.get("workspace_id", "")})


async def deliver(db: AsyncSession, now: datetime | None = None) -> dict[str, int]:
    """Send what is due. Never raises: each message's row says what happened."""
    now = now or datetime.now(UTC)
    counts = {"sent": 0, "held": 0, "failed": 0, "waiting": 0}
    rows = list((await db.execute(
        select(OutboxMessage).where(OutboxMessage.kind.in_(PERSON_KINDS), OutboxMessage.status.in_(("queued", "held")),
                                    or_(OutboxMessage.next_try_at.is_(None), OutboxMessage.next_try_at <= now))
        .order_by(OutboxMessage.created_at).limit(200))).scalars())
    if not rows:
        return counts
    conn = await integrations.get(db, "messages")
    http = await _client(db)
    try:
        for m in rows:
            if http is None:
                m.status = "held"
                m.status_note = ("Waiting for the Messages connection (Settings → Connections)." if conn.mode != "live"
                                 else "Messages is live but the Indicus address or key is missing.")
                counts["held"] += 1
                continue
            try:
                who = await recipient(db, m)
            except NotSendable as e:
                m.status, m.status_note, m.next_try_at = "failed", str(e)[:300], None
                counts["failed"] += 1
                continue
            m.attempts += 1
            try:
                r = await http.post("/channels/send", json=payload(m, who, conn.config))
                if r.status_code == 429:
                    m.status, m.next_try_at = "held", now + timedelta(hours=1)
                    m.status_note = "Indicus's daily message limit was reached; trying again later."
                    counts["held"] += 1
                    continue
                if r.status_code in (401, 403):
                    m.status, m.next_try_at = "held", now + timedelta(minutes=30)
                    m.status_note = "Indicus refused the key: it needs the Campaign operator role (message:send)."
                    counts["held"] += 1
                    continue
                r.raise_for_status()
                out = r.json()
            except (httpx.HTTPError, ValueError) as e:
                m.status, m.next_try_at = "held", now + backoff(m.attempts)
                m.status_note = f"Could not reach Indicus ({type(e).__name__}); trying again."
                counts["held"] += 1
                continue
            if out.get("sent"):
                m.status, m.channel, m.delivery = "sent", out.get("channel") or None, "sent"
                m.sent_at, m.next_try_at = now, None
                m.status_note = "Sent by " + {"whatsapp": "WhatsApp", "sms": "SMS"}.get(out.get("channel"), "Indicus") + "."
                counts["sent"] += 1
            elif m.attempts >= MAX_TRIES:
                m.status, m.next_try_at = "failed", None
                m.status_note = f"Not sent after {m.attempts} tries: {str(out.get('detail'))[:220]}"
                counts["failed"] += 1
            else:
                # Not connected, opted out, refused: said in the note, tried again later.
                m.status, m.next_try_at = "held", now + backoff(m.attempts)
                m.status_note = f"Not sent yet: {str(out.get('detail'))[:240]}"
                counts["waiting"] += 1
            if m.target_type == "warning" and m.status == "sent":
                w = await db.get(Warning, uuid.UUID(m.target_id))
                if w is not None:
                    w.delivery = "sent"
    finally:
        if http is not None:
            await http.aclose()
    await db.commit()
    return counts


async def follow_receipts(db: AsyncSession, now: datetime | None = None) -> int:
    """Moves sent messages on to delivered, read or failed, from Indicus's receipts."""
    now = now or datetime.now(UTC)
    rows = list((await db.execute(
        select(OutboxMessage).where(OutboxMessage.kind.in_(PERSON_KINDS), OutboxMessage.status == "sent",
                                    or_(OutboxMessage.delivery.is_(None), OutboxMessage.delivery.not_in(FINAL)),
                                    OutboxMessage.sent_at >= now - FOLLOW_RECEIPTS).limit(200))).scalars())
    if not rows:
        return 0
    http = await _client(db)
    if http is None:
        return 0
    moved = 0
    try:
        for m in rows:
            try:
                r = await http.get("/channels/sent", params={"ref": ref(m)})
                r.raise_for_status()
                got = [x for x in r.json().get("messages", []) if x.get("status") in ("sent", *FINAL)]
            except (httpx.HTTPError, ValueError):
                continue
            best = next((x for x in got if x.get("channel") == m.channel), got[0] if got else None)
            if best and best["status"] != m.delivery:
                m.delivery, moved = best["status"], moved + 1
                if m.target_type == "warning":
                    w = await db.get(Warning, uuid.UUID(m.target_id))
                    if w is not None:
                        w.delivery = best["status"]
    finally:
        await http.aclose()
    await db.commit()
    return moved


async def run_forever(session_factory, every_s: int = 60) -> None:
    import asyncio

    while True:
        try:
            async with session_factory() as db:
                await deliver(db)
                await follow_receipts(db)
        except Exception as e:  # noqa: BLE001 - the sender must not die
            log.warning("message delivery round failed: %s", type(e).__name__)
        await asyncio.sleep(every_s)


# --- camera alerts --------------------------------------------------------------------

async def camera_alert(db: AsyncSession, camera, *, back: bool, since: datetime) -> int:
    """Queues an alert to each officer who asked for camera alerts and whose area
    covers the camera. Returns how many were queued."""
    from app.core import scope
    from app.services import workflow

    officers = (await db.execute(select(Officer).where(Officer.active.is_(True), Officer.camera_alerts.is_(True),
                                                       Officer.phone_encrypted.is_not(None)))).scalars().all()
    when = since.astimezone(notices_ist()).strftime("%d %b %H:%M")
    n = 0
    for o in officers:
        if not scope.covers(o.jurisdiction_path, camera.jurisdiction_path):
            continue
        if back:
            body = (f"{camera.id} ({camera.place}) camera phir se video bhej raha hai. / "
                    f"Camera {camera.id} at {camera.place} is sending video again (silent since {when}). - "
                    f"{settings.product_name}")
        else:
            body = (f"{camera.id} ({camera.place}) camera ne {when} se video bhejna band kar diya hai. / "
                    f"Camera {camera.id} at {camera.place} stopped sending video at {when}. "
                    f"Please check it. - {settings.product_name}")
        m = workflow.queue(db, "sms", "alert", str(o.id), body)
        m.facts = {"camera": camera.id, "place": camera.place, "since": when, "back": back}
        n += 1
    return n


def notices_ist():
    from zoneinfo import ZoneInfo

    return ZoneInfo("Asia/Kolkata")
