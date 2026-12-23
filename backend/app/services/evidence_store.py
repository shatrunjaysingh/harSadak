"""Evidence storage: content-addressed and write-once.

A file is stored under its own SHA-256, so its name proves its content, and storing the
same bytes twice returns the existing record. Nothing here overwrites or deletes a file;
removing footage with no violation will be a separate, audited retention job.

Phase 0 keeps files on local disk. The interface is small so that an S3-compatible store
in the state data centre can replace it.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import EvidenceFile

EXT = {"image/jpeg": ".jpg", "image/png": ".png", "video/mp4": ".mp4", "application/pdf": ".pdf",
       "application/zip": ".zip"}


class EvidenceIntegrityError(IOError):
    pass


def _root() -> Path:
    return Path(settings.evidence_dir)


async def store(db: AsyncSession, data: bytes, *, kind: str, mime: str) -> EvidenceFile:
    if mime not in EXT:
        raise ValueError(f"Evidence type not accepted: {mime}")
    digest = hashlib.sha256(data).hexdigest()
    found = (await db.execute(select(EvidenceFile).where(EvidenceFile.sha256 == digest))).scalar_one_or_none()
    if found is not None and found.erased_at is None:
        return found
    rel = Path(digest[:2]) / f"{digest}{EXT[mime]}"
    path = _root() / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(data)
        os.chmod(tmp, 0o444)
        tmp.replace(path)
    if found is not None:  # the same bytes came again after being erased: a new file, same row
        found.erased_at, found.path = None, str(rel)
        await db.flush()
        return found
    ev = EvidenceFile(sha256=digest, kind=kind, mime=mime, size=len(data), path=str(rel))
    db.add(ev)
    await db.flush()
    return ev


class EvidenceErased(Exception):
    """Deleted under the retention rules."""


def read(ev: EvidenceFile) -> bytes:
    if ev.erased_at is not None:
        raise EvidenceErased(f"Evidence file {ev.id} was deleted under the retention rules on {ev.erased_at:%d %b %Y}.")
    data = (_root() / ev.path).read_bytes()
    if hashlib.sha256(data).hexdigest() != ev.sha256:
        # A changed file is never served as evidence.
        raise EvidenceIntegrityError(f"Evidence file {ev.id} does not match its recorded hash")
    return data


def erase(ev: EvidenceFile, now) -> bool:
    """Deletes the file; the row and its hash stay. True if it was there to delete."""
    if ev.erased_at is not None:
        return False
    p = _root() / ev.path
    try:
        os.chmod(p, 0o644)
        p.unlink()
    except FileNotFoundError:
        pass
    ev.erased_at = now
    return True
