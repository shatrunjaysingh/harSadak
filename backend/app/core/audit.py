"""The audit chain.

Every action that changes a case writes one AuditEntry **in the same transaction** as
the change. If the entry cannot be written, the transaction fails and the action with
it: there is no path that acts without a record.

Each entry stores the hash of the one before it, so changing or removing an entry
breaks every hash after it, and `verify_chain` finds where. On Postgres a trigger also
refuses UPDATE and DELETE on the table (migration 0001). A database superuser can still
drop the trigger, so in a later phase the latest hash is also sent to the state on a
schedule, where it cannot be rewritten.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEntry

GENESIS = "0" * 64
_CHAIN_LOCK = 7_400_211  # one advisory lock serialises the chain across processes


def _utc(at: datetime) -> datetime:
    return at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)


def entry_hash(*, prev_hash: str, at: datetime, actor_type: str, actor_id: str, action: str,
               record_type: str, record_id: str, detail: dict[str, Any]) -> str:
    body = json.dumps(
        {"prev": prev_hash, "at": _utc(at).isoformat(timespec="microseconds"), "actor_type": actor_type,
         "actor_id": actor_id, "action": action, "record_type": record_type, "record_id": record_id,
         "detail": detail},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str,
    )
    return hashlib.sha256(body.encode()).hexdigest()


async def record(db: AsyncSession, *, actor_type: str, actor_id: str, action: str, record_type: str,
                 record_id: str, detail: dict[str, Any] | None = None) -> AuditEntry:
    """Add an entry to the caller's transaction. The caller commits both together."""
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _CHAIN_LOCK})
    prev = (await db.execute(select(AuditEntry.hash).order_by(AuditEntry.seq.desc()).limit(1))).scalar()
    prev = prev or GENESIS
    # Round-trip through JSON now, so the hash covers exactly what is stored.
    detail = json.loads(json.dumps(detail or {}, default=str))
    at = datetime.now(UTC)
    fields = dict(actor_type=actor_type, actor_id=str(actor_id), action=action,
                  record_type=record_type, record_id=str(record_id), detail=detail)
    entry = AuditEntry(at=at, prev_hash=prev, hash=entry_hash(prev_hash=prev, at=at, **fields), **fields)
    db.add(entry)
    await db.flush()
    return entry


@dataclass
class ChainCheck:
    ok: bool
    entries: int
    first_bad_seq: int | None
    latest_hash: str


async def verify_chain(db: AsyncSession) -> ChainCheck:
    prev, count = GENESIS, 0
    for e in (await db.execute(select(AuditEntry).order_by(AuditEntry.seq))).scalars():
        count += 1
        expected = entry_hash(prev_hash=prev, at=e.at, actor_type=e.actor_type, actor_id=e.actor_id,
                              action=e.action, record_type=e.record_type, record_id=e.record_id,
                              detail=e.detail)
        if e.prev_hash != prev or e.hash != expected:
            return ChainCheck(False, count, e.seq, prev)
        prev = e.hash
    return ChainCheck(True, count, None, prev)
