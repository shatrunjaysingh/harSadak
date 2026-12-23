"""Checks a restored copy (deploy/restore-drill.sh runs it). Exit 0 only if all pass.

    python -m scripts.verify_restore <restored database URL> <restored evidence folder> [<live database URL>]

  * the restored audit log's hash chain is unbroken;
  * every evidence file the restored database lists (and has not erased under the
    retention rules) is in the restored folder and matches its SHA-256;
  * with the live database given: the restored chain's last entry is in the live chain
    with the same hash, so the copy is the live history up to the moment of the backup,
    not some other one.

Prints a JSON summary with counts only: nothing personal.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core import audit
from app.models import AuditEntry, Case, Challan, CitizenReport, EvidenceFile


def _async(url: str) -> str:
    return url.replace("postgresql://", "postgresql+asyncpg://", 1) if url.startswith("postgresql://") else url


async def verify(restored_url: str, evidence: Path, live_url: str | None = None) -> dict:
    out: dict = {"ok": False, "problems": []}
    eng = create_async_engine(_async(restored_url))
    try:
        async with async_sessionmaker(eng)() as db:
            chain = await audit.verify_chain(db)
            out["audit"] = {"ok": chain.ok, "entries": chain.entries, "first_bad_seq": chain.first_bad_seq}
            if not chain.ok:
                out["problems"].append(f"audit chain broken at entry {chain.first_bad_seq}")
            last = (await db.execute(select(AuditEntry.seq, AuditEntry.hash).order_by(AuditEntry.seq.desc()).limit(1))).first()
            out["counts"] = {name: (await db.execute(select(func.count()).select_from(model))).scalar_one()
                             for name, model in (("cases", Case), ("challans", Challan), ("reports", CitizenReport),
                                                 ("evidence_files", EvidenceFile))}
            files = {"checked": 0, "missing": 0, "changed": 0, "erased": 0}
            for ev in (await db.execute(select(EvidenceFile))).scalars():
                if ev.erased_at is not None:
                    files["erased"] += 1
                    continue
                p = evidence / ev.path
                if not p.is_file():
                    files["missing"] += 1
                elif hashlib.sha256(p.read_bytes()).hexdigest() != ev.sha256:
                    files["changed"] += 1
                files["checked"] += 1
            out["evidence"] = files
            if files["missing"] or files["changed"]:
                out["problems"].append(f"{files['missing']} evidence files missing, {files['changed']} changed")
    finally:
        await eng.dispose()

    if live_url and last is not None:
        live = create_async_engine(_async(live_url))
        try:
            async with async_sessionmaker(live)() as db:
                same = (await db.execute(select(AuditEntry.hash).where(AuditEntry.seq == last.seq))).scalar()
            out["matches_live"] = same == last.hash
            if not out["matches_live"]:
                out["problems"].append(f"the restored history differs from the live one at entry {last.seq}")
        finally:
            await live.dispose()
    out["ok"] = not out["problems"]
    return out


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    result = asyncio.run(verify(sys.argv[1], Path(sys.argv[2]), sys.argv[3] if len(sys.argv) == 4 else None))
    print(json.dumps(result))
    sys.exit(0 if result["ok"] else 1)
