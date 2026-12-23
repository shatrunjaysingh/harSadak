"""What happens after an officer approves, as on the government slide:

    4 e-Challan  issued through NIC, with evidence     -> outbox "echallan"
    5 Notice     SMS or WhatsApp, own language          -> outbox "sms" / "whatsapp"
    6 Pay or appeal  online, with evidence shown        -> owner lookup, appeals

and the warning period: until the state's chosen date, an approved case sends the
owner a warning instead of a fine.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, crypto, rbac, scope
from app.core.offences import OFFENCES
from app.models import Appeal, Case, Challan, Officer, OutboxMessage, Policy, Warning
from app.services import integrations, notices, vehicle_registry

IST = timezone(timedelta(hours=5, minutes=30))
_WARNING_LOCK = 7400213  # shared with citizen-report warnings: one number series
PAY_URL = "https://echallan.parivahan.gov.in/"

APPEAL_REASONS = {
    "not_my_vehicle": "This is not my vehicle (wrong plate read, or a fake plate)",
    "sold": "I had sold the vehicle before that date",
    "stolen": "The vehicle was stolen at the time",
    "no_violation": "There was no violation",
    "emergency": "Emergency (medical or similar)",
    "other": "Other",
}


class WorkflowError(ValueError):
    pass


# --- policies --------------------------------------------------------------------

async def policy(db: AsyncSession, key: str, default=None):
    row = await db.get(Policy, key)
    return default if row is None else row.value.get("v", default)


async def set_policy(db: AsyncSession, actor: Officer, key: str, value) -> None:
    row = await db.get(Policy, key) or Policy(key=key, value={})
    row.value, row.updated_by_id = {"v": value}, actor.id
    db.add(row)
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="policy.updated",
                       record_type="policy", record_id=key, detail={"value": value, "officer": actor.full_name})
    await db.commit()


async def warning_period_end(db: AsyncSession) -> date | None:
    v = await policy(db, "warning_period_end")
    return date.fromisoformat(v) if v else None


async def in_warning_period(db: AsyncSession, on: datetime) -> bool:
    end = await warning_period_end(db)
    return end is not None and on.astimezone(IST).date() <= end


def _when(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%d %b %Y %H:%M")


# --- outbox --------------------------------------------------------------------------

def queue(db: AsyncSession, kind: str, target_type: str, target_id: str, body: str | None = None,
          language: str = "hi+en", facts: dict | None = None) -> OutboxMessage:
    m = OutboxMessage(kind=kind, target_type=target_type, target_id=target_id, body=body, language=language,
                      facts=facts)
    db.add(m)
    return m


async def dispatch(db: AsyncSession) -> dict[str, int]:
    """Try to deliver everything waiting. A connection that is not live holds the
    message with the reason; nothing is dropped. Messages to people go through
    Indicus (services/messages.py); challans to NIC e-Challan wait for its client."""
    from app.services import messages

    counts = await messages.deliver(db)
    rows = list((await db.execute(select(OutboxMessage).where(OutboxMessage.status.in_(("queued", "held")),
                                                              OutboxMessage.kind == "echallan")
                                  .order_by(OutboxMessage.created_at).limit(500))).scalars())
    needs = {"echallan": "echallan"}
    counts = {"held": counts.get("held", 0) + counts.get("waiting", 0), "sent": counts.get("sent", 0),
              "failed": counts.get("failed", 0)}
    for m in rows:
        conn = await integrations.get(db, needs[m.kind])
        m.attempts += 1
        if conn.mode == "file":
            m.status, m.status_note = "held", "Waiting for the next hand-over file (Administration → Outbox)."
        elif conn.mode != "live":
            m.status, m.status_note = "held", f"Waiting for the {integrations.CONNECTORS[conn.key].name} connection."
        else:
            # NIC has not published an API for other systems; the client is written against
            # the specification NIC gives the state. Until then, use File.
            m.status, m.status_note = "held", ("Live sending needs NIC's API specification, which NIC gives the "
                                               "state. Until then set the connection to File.")
        counts[m.status] += 1
    await db.commit()
    return counts


# --- after approval ----------------------------------------------------------------

async def next_warning_number(db: AsyncSession) -> str:
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _WARNING_LOCK})
    n = (await db.execute(select(func.count()).select_from(Warning))).scalar_one() + 1
    return f"W-{datetime.now(UTC).year}-{n:06d}"


async def camera_warning(db: AsyncSession, case: Case, officer: Officer) -> Warning:
    o = OFFENCES[case.violation]
    body, source = await notices.draft(db, "warning", number="[NUMBER]", offence_hi=o.label_hi,
                                       offence_en=o.label.lower(), place=case.camera.place, when=_when(case.observed_at))
    number = await next_warning_number(db)
    w = Warning(number=number, case_id=case.id, text=body.replace("[NUMBER]", number), issued_by_id=officer.id)
    db.add(w)
    case.status = "warning_issued"
    await db.flush()
    queue(db, "sms", "warning", str(w.id), w.text,
          facts={"number": number, "offence": o.label, "place": case.camera.place, "when": _when(case.observed_at)})
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="warning.generated",
                       record_type="case", record_id=str(case.id),
                       detail={"case": case.number, "warning": number, "wording": source,
                               "reason": "warning_period"})
    return w


async def after_challan(db: AsyncSession, case: Case, challan: Challan) -> None:
    o = OFFENCES[case.violation]
    body, _ = await notices.draft(db, "challan", number=challan.number, offence_hi=o.label_hi,
                                  offence_en=o.label.lower(), place=case.camera.place, when=_when(case.observed_at),
                                  fine=f"{o.fine_inr:,}")
    queue(db, "echallan", "challan", str(challan.id))
    queue(db, "sms", "challan", str(challan.id), body,
          facts={"number": challan.number, "offence": o.label, "place": case.camera.place,
                 "when": _when(case.observed_at), "fine": f"{o.fine_inr:,}"})


# --- owners: see, pay, appeal ------------------------------------------------------

async def find_challan(db: AsyncSession, number: str, plate: str) -> Challan | None:
    """Both the challan number and the vehicle number are needed, so a number alone
    shows nothing to someone who is not the owner."""
    ch = (await db.execute(select(Challan).where(Challan.number == number.strip().upper()))).scalar_one_or_none()
    if ch is None:
        return None
    case = await db.get(Case, ch.case_id)
    if case is None or case.plate != vehicle_registry.normalise(plate):
        return None
    return ch


async def submit_appeal(db: AsyncSession, ch: Challan, reason_code: str, statement: str) -> Appeal:
    if reason_code not in APPEAL_REASONS:
        raise WorkflowError("Choose a reason.")
    if ch.status != "issued":
        raise WorkflowError("This challan is not open for appeal.")
    if (await db.execute(select(Appeal).where(Appeal.challan_id == ch.id))).scalar_one_or_none():
        raise WorkflowError("An appeal has already been made for this challan.")
    a = Appeal(challan_id=ch.id, reason_code=reason_code,
               statement_encrypted=crypto.encrypt_json({"text": statement.strip()[:2000]}) if statement.strip() else None)
    db.add(a)
    await db.flush()
    await audit.record(db, actor_type="public", actor_id="owner", action="appeal.submitted", record_type="case",
                       record_id=str(ch.case_id), detail={"challan": ch.number, "reason": reason_code})
    await db.commit()
    return a


async def appeals_for(db: AsyncSession, officer: Officer, status: str | None = None) -> list[tuple[Appeal, Challan, Case]]:
    q = (select(Appeal, Challan, Case).join(Challan, Challan.id == Appeal.challan_id).join(Case, Case.id == Challan.case_id)
         .where(scope.visible(Case.jurisdiction_path, officer.jurisdiction_path)).order_by(Appeal.created_at.desc()))
    if status:
        q = q.where(Appeal.status == status)
    return [tuple(r) for r in (await db.execute(q)).all()]


async def decide_appeal(db: AsyncSession, officer: Officer, appeal_id: uuid.UUID, decision: str, note: str) -> Appeal:
    rows = [r for r in await appeals_for(db, officer) if r[0].id == appeal_id]
    if not rows:
        raise LookupError("not found")
    a, ch, case = rows[0]
    if not rbac.can(officer.role, rbac.Permission.CASE_DECIDE):
        raise WorkflowError("Your role cannot decide appeals.")
    if a.status != "open":
        raise WorkflowError("This appeal is already decided.")
    if ch.issued_by == officer.id:
        raise WorkflowError("You approved this challan, so another officer must decide the appeal.")
    if decision not in ("upheld", "cancelled"):
        raise WorkflowError("Unknown decision.")
    if not note.strip():
        raise WorkflowError("Write a short reason; the owner is told it.")
    a.status, a.decided_by_id, a.decided_at, a.decision_note = decision, officer.id, datetime.now(UTC), note.strip()[:300]
    if decision == "cancelled":
        ch.status = "cancelled"
        queue(db, "echallan", "challan", str(ch.id))  # tell NIC it is withdrawn
        queue(db, "sms", "challan", str(ch.id),
              f"{{owner}} ji, e-challan {ch.number} (vahan {{plate}}) appeal ke baad radd kar diya gaya hai. / "
              f"e-Challan {ch.number} for vehicle {{plate}} has been cancelled after your appeal.",
              facts={"number": ch.number, "cancelled": True})
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action=f"appeal.{decision}",
                       record_type="case", record_id=str(case.id),
                       detail={"case": case.number, "challan": ch.number, "officer": officer.full_name,
                               "badge": officer.badge_no})
    await db.commit()
    return a
