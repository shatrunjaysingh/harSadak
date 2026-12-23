"""Rewards for citizen reports that became a challan which stood.

Off until a state-level administrator turns it on, records the government order that
sets the scheme, and sets the amount: the amount is the state's decision, so there is
no default. Rewards only arise from challans made from citizen reports, so that must
be on too (services/citizen_challans.py).

When a reward is earned (`sweep`, run daily before the retention rules):
  * the challan was made from a report whose reporter left a mobile number;
  * the challan was not cancelled, and has no open appeal;
  * either it was paid (`when: "paid"`), or `hold_days` have passed since it was issued
    (`when: "stood"`), long enough for an appeal;
  * the same mobile has not reached `monthly_cap` rewards this month (IST). A report
    over the cap earns nothing, and is not counted again next month.

Then the reporter is told through the usual "your report" message and claims it on the
report status page, with the reference and key they were given, by giving a UPI ID.
Nothing is asked of anybody whose report earned nothing.

Money never moves here. A state administrator makes a payment list (`make_batch`) for
the treasury or the bank, which pays it; they then record the payment reference
(`mark_paid`), the reporter is told, and the UPI ID is wiped. Making the list, which
shows UPI IDs, is recorded in the audit log with who did it. A reward whose challan is
cancelled before it is paid is void; one not claimed in `claim_days` lapses.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import audit, crypto
from app.models import Appeal, Case, Challan, CitizenReport, Officer, Reward

KEY = "citizen_rewards"
DEFAULT: dict[str, Any] = {"on": False, "order_ref": "", "amount_inr": 0, "when": "stood", "hold_days": 30,
                           "monthly_cap": 5, "claim_days": 90}
IST = timezone(timedelta(hours=5, minutes=30))
UPI = re.compile(r"^[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z][a-zA-Z0-9.\-]{1,32}$")


class RewardError(ValueError):
    pass


async def rules(db: AsyncSession) -> dict[str, Any]:
    from app.services import workflow

    return {**DEFAULT, **(await workflow.policy(db, KEY, {}) or {})}


async def set_rules(db: AsyncSession, officer: Officer, *, on: bool, order_ref: str, amount_inr: int, when: str,
                    hold_days: int, monthly_cap: int, claim_days: int) -> dict[str, Any]:
    from app.services import citizen_challans, workflow

    if "/" in officer.jurisdiction_path:
        raise RewardError("Only a state-level administrator can change this.")
    ref = order_ref.strip()
    if on:
        if len(ref) < 6:
            raise RewardError("Record the government order that sets up the reward scheme (number and date) first.")
        if not (await citizen_challans.rules(db))["on"]:
            raise RewardError("Rewards come only from challans made from citizen reports. Turn those on first.")
    if not 0 <= amount_inr <= 10_000 or (on and amount_inr < 1):
        raise RewardError("Set the amount the state has decided, from ₹1 to ₹10,000.")
    if when not in ("stood", "paid"):
        raise RewardError("Choose when a reward is earned: when the challan stood, or when it was paid.")
    if not 7 <= hold_days <= 180:
        raise RewardError("Wait 7 to 180 days for appeals before a challan counts as stood.")
    if not 1 <= monthly_cap <= 100:
        raise RewardError("Allow 1 to 100 rewards per mobile number each month.")
    if not 30 <= claim_days <= 365:
        raise RewardError("Give 30 to 365 days to claim a reward.")
    value = {"on": on, "order_ref": ref[:200], "amount_inr": amount_inr, "when": when, "hold_days": hold_days,
             "monthly_cap": monthly_cap, "claim_days": claim_days}
    await workflow.set_policy(db, officer, KEY, value)
    return value


def _month_start(now: datetime) -> datetime:
    local = now.astimezone(IST)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def _tell(db: AsyncSession, rep: CitizenReport, en: str, hi: str) -> None:
    from app.services import workflow

    if rep.reporter_contact_encrypted:
        workflow.queue(db, "sms", "report", str(rep.id),
                       f"Aapki report {rep.reference}: {hi}. / Your report {rep.reference}: {en}. - {settings.product_name}",
                       facts={"reference": rep.reference, "outcome": en})


async def sweep(db: AsyncSession, now: datetime | None = None) -> dict[str, int]:
    """Earn, void and lapse rewards. Safe to run any number of times."""
    now = now or datetime.now(UTC)
    r = await rules(db)
    out = {"earned": 0, "over_cap": 0, "void": 0, "lapsed": 0}

    # A challan cancelled before the reward was paid: no reward.
    for rw, ch in (await db.execute(select(Reward, Challan).join(Challan, Challan.id == Reward.challan_id).where(
            Reward.status.in_(("earned", "claimed")), Challan.status != "issued"))).all():
        rw.status, rw.void_reason, rw.upi_encrypted = "void", "challan cancelled", None
        out["void"] += 1
    # Not claimed in time.
    for rw in (await db.execute(select(Reward).where(
            Reward.status == "earned", Reward.earned_at < now - timedelta(days=r["claim_days"])))).scalars():
        rw.status = "lapsed"
        out["lapsed"] += 1

    if r["on"] and r["amount_inr"] > 0:
        already = select(Reward.report_id)
        open_appeal = select(Appeal.challan_id).where(Appeal.status == "open")
        q = (select(CitizenReport, Challan).join(Case, Case.report_id == CitizenReport.id)
             .join(Challan, Challan.case_id == Case.id)
             .where(CitizenReport.reporter_phone_hash.is_not(None), CitizenReport.id.not_in(already),
                    Challan.status == "issued", Challan.demo.is_(False), Challan.id.not_in(open_appeal))
             .order_by(Challan.issued_at))
        q = q.where(Challan.paid_at.is_not(None)) if r["when"] == "paid" else \
            q.where(Challan.issued_at < now - timedelta(days=r["hold_days"]))
        since = _month_start(now)
        for rep, ch in (await db.execute(q)).all():
            n = (await db.execute(select(func.count()).select_from(Reward).where(
                Reward.reporter_phone_hash == rep.reporter_phone_hash, Reward.earned_at >= since,
                Reward.status.not_in(("over_cap", "void"))))).scalar_one()
            over = n >= r["monthly_cap"]
            db.add(Reward(report_id=rep.id, challan_id=ch.id, reporter_phone_hash=rep.reporter_phone_hash,
                          amount_inr=0 if over else r["amount_inr"], status="over_cap" if over else "earned",
                          earned_at=now))
            await db.flush()
            if over:
                out["over_cap"] += 1
                continue
            out["earned"] += 1
            amount = f"₹{r['amount_inr']:,}"
            _tell(db, rep, f"a reward of {amount} is ready. Open the report status page with your reference and key to claim it",
                  f"{amount} ka puraskar taiyar hai. Report status page par reference aur key se claim karein")
    if any(out.values()):
        await audit.record(db, actor_type="system", actor_id="rewards", action="rewards.swept",
                           record_type="feature", record_id=KEY, detail={"changes": out})
    await db.commit()
    return out


# --- the reporter ---------------------------------------------------------------------

async def for_report(db: AsyncSession, rep: CitizenReport) -> dict[str, Any] | None:
    """What the reporter may see about their reward: never the UPI ID back."""
    rw = (await db.execute(select(Reward).where(Reward.report_id == rep.id))).scalar_one_or_none()
    if rw is None or rw.status == "over_cap":
        return None
    r = await rules(db)
    return {"status": rw.status, "amount_inr": rw.amount_inr,
            "claim_by": (rw.earned_at + timedelta(days=r["claim_days"])).date().isoformat() if rw.status == "earned" else None,
            "paid_at": rw.paid_at.date().isoformat() if rw.paid_at else None}


async def claim(db: AsyncSession, rep: CitizenReport, upi: str) -> dict[str, Any]:
    rw = (await db.execute(select(Reward).where(Reward.report_id == rep.id))).scalar_one_or_none()
    if rw is None or rw.status != "earned":
        raise RewardError("There is no reward to claim on this report.")
    upi = upi.strip()
    if not UPI.match(upi):
        raise RewardError("Enter a UPI ID like name@bank.")
    rw.upi_encrypted, rw.status, rw.claimed_at = crypto.encrypt_json({"upi": upi}), "claimed", datetime.now(UTC)
    await audit.record(db, actor_type="public", actor_id="reporter", action="reward.claimed", record_type="report",
                       record_id=str(rep.id), detail={"report": rep.reference})
    await db.commit()
    return await for_report(db, rep)


# --- the state's payment ----------------------------------------------------------------

async def summary(db: AsyncSession) -> dict[str, Any]:
    rows = (await db.execute(select(Reward.status, func.count(), func.coalesce(func.sum(Reward.amount_inr), 0))
                             .group_by(Reward.status))).all()
    batches = (await db.execute(select(Reward.batch, func.count(), func.sum(Reward.amount_inr), func.max(Reward.paid_at))
                                .where(Reward.batch.is_not(None)).group_by(Reward.batch)
                                .order_by(Reward.batch.desc()).limit(24))).all()
    return {"rules": await rules(db),
            "by_status": {s: {"count": n, "inr": int(t)} for s, n, t in rows},
            "batches": [{"batch": b, "rewards": n, "inr": int(t or 0), "paid_at": p.date().isoformat() if p else None}
                        for b, n, t, p in batches]}


def _state_admin(officer: Officer) -> None:
    if "/" in officer.jurisdiction_path:
        raise RewardError("Only a state-level administrator handles reward payments.")


async def make_batch(db: AsyncSession, officer: Officer) -> tuple[str, str]:
    """A payment list of every claimed reward whose challan still stands: (batch, csv)."""
    _state_admin(officer)
    rows = (await db.execute(select(Reward, CitizenReport, Challan)
                             .join(CitizenReport, CitizenReport.id == Reward.report_id)
                             .join(Challan, Challan.id == Reward.challan_id)
                             .where(Reward.status == "claimed").order_by(Reward.claimed_at))).all()
    rows = [x for x in rows if x[2].status == "issued"]
    if not rows:
        raise RewardError("No claimed rewards are waiting for payment.")
    now = datetime.now(UTC)
    batch = f"RW-{now.astimezone(IST):%Y%m%d-%H%M%S}"
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["payment_ref", "report", "upi_id", "amount_inr", "earned_on"])
    total = 0
    for rw, rep, _ch in rows:
        rw.status, rw.batch = "in_batch", batch
        total += rw.amount_inr
        w.writerow([f"{batch}-{rep.reference}", rep.reference, crypto.decrypt_json(rw.upi_encrypted)["upi"],
                    rw.amount_inr, rw.earned_at.astimezone(IST).date().isoformat()])
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="rewards.batch_made",
                       record_type="feature", record_id=KEY,
                       detail={"changes": {"batch": batch, "rewards": len(rows), "inr": total}, **audit.who(officer)})
    await db.commit()
    return batch, buf.getvalue()


async def mark_paid(db: AsyncSession, officer: Officer, batch: str, paid_ref: str) -> int:
    _state_admin(officer)
    ref = paid_ref.strip()
    if len(ref) < 4:
        raise RewardError("Enter the treasury or bank reference for the payment.")
    rows = (await db.execute(select(Reward, CitizenReport).join(CitizenReport, CitizenReport.id == Reward.report_id)
                             .where(Reward.batch == batch, Reward.status == "in_batch"))).all()
    if not rows:
        raise RewardError("That list has nothing waiting to be marked paid.")
    now = datetime.now(UTC)
    for rw, rep in rows:
        rw.status, rw.paid_at, rw.paid_ref, rw.upi_encrypted = "paid", now, ref[:64], None
        amount = f"₹{rw.amount_inr:,}"
        _tell(db, rep, f"your reward of {amount} has been paid to your UPI ID. Thank you",
              f"aapka {amount} ka puraskar aapke UPI ID par bhej diya gaya hai. Dhanyavaad")
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="rewards.paid",
                       record_type="feature", record_id=KEY,
                       detail={"changes": {"batch": batch, "rewards": len(rows), "paid_ref": ref[:64]}, **audit.who(officer)})
    await db.commit()
    return len(rows)


def holds_contact() -> Any:
    """Report ids whose reporter must still be reachable: a reward not yet paid or closed."""
    return select(Reward.report_id).where(Reward.status.in_(("earned", "claimed", "in_batch")))
