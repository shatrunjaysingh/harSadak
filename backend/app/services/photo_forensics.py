"""Forensic AI on citizen photos: signs that a photo was edited or made by an AI image
generator, before an officer acts on it.

Indicus Forensic AI (POST /forensics/check) runs plain detectors (file metadata, AI
generator marks, content credentials, re-compression), no AI model, so a check
spends no model budget.

Why it sees the *original*: those signs live in the file's metadata and compression,
and HarSadak removes both when it blurs faces. So the original upload goes to
Indicus straight from memory, after the report is saved, and is then dropped:
HarSadak never stores it. From the answer only the verdict is kept: level, score
and the titles of what was found. The file's own metadata (camera, software,
place, times) is not kept, because it can identify the person who took the photo.

A sign is not proof. Phone apps and WhatsApp re-compress photos too, so the
officer is shown it as something to weigh, and the report is never closed by it.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import audit
from app.models import CitizenReport
from app.services import indicus_client, integrations

log = logging.getLogger(__name__)

LEVELS = ("clear", "low", "medium", "high")


async def available(db: AsyncSession) -> tuple[bool, Any]:
    if not await integrations.feature_on(db, "photo_forensics"):
        return False, None
    row = await integrations.get(db, "indicus")
    return row.mode == "live" and bool(row.config.get("base_url")) and bool(row.secret_encrypted), row


def _client(row: Any) -> indicus_client.IndicusClient:
    return indicus_client.IndicusClient(settings.model_copy(update={
        "indicus_base_url": row.config.get("base_url", ""), "indicus_workspace_id": row.config.get("workspace_id", ""),
        "indicus_api_key": integrations.secret(row)}))


def verdict(case: dict[str, Any]) -> dict[str, Any]:
    """What HarSadak keeps of Forensic AI's answer. Nothing from the file itself."""
    report = case.get("report") if isinstance(case.get("report"), dict) else {}
    level = case.get("level") if case.get("level") in LEVELS else "unchecked"
    found = [
        {"title": str(f.get("title", ""))[:120], "severity": str(f.get("severity", ""))[:12]}
        for f in (report.get("findings") or []) if isinstance(f, dict)
    ][:8]
    score = case.get("score")
    return {"level": level, "score": score if isinstance(score, int) and 0 <= score <= 99 else None,
            "found": found, "forensic_case_id": str(case.get("id") or "")[:40]}


async def check(db: AsyncSession, report_id: uuid.UUID, originals: list[tuple[bytes, str]], *,
                client: indicus_client.IndicusClient | None = None) -> None:
    rep = await db.get(CitizenReport, report_id)
    if rep is None:
        return
    at = datetime.now(UTC).isoformat()
    if rep.media_kind == "video":
        rep.forensics = {"status": "not_checked", "reason": "video", "at": at}
        await db.commit()
        return
    ok, row = await available(db)
    if not ok:
        rep.forensics = {"status": "not_checked", "reason": "not_connected", "at": at}
        await db.commit()
        return
    photos: list[dict[str, Any]] = []
    try:
        client = client or _client(row)
        for i, (data, mime) in enumerate(originals):
            ext = "png" if mime == "image/png" else "jpg"
            photos.append(verdict(await client.forensic_check(f"report-{rep.reference}-{i + 1}.{ext}", data, mime)))
        worst = max((LEVELS.index(p["level"]) for p in photos if p["level"] in LEVELS), default=None)
        rep.forensics = {"status": "done", "at": at, "photos": photos,
                         "level": LEVELS[worst] if worst is not None else "unchecked"}
    except Exception as e:  # noqa: BLE001 - the officer still sees the report
        log.warning("Forensic check failed for %s: %s", rep.reference, type(e).__name__)
        rep.forensics = {"status": "failed", "at": at, "error": type(e).__name__}
    await audit.record(db, actor_type="service", actor_id="indicus", action="report.forensics_checked",
                       record_type="report", record_id=str(rep.id),
                       detail={"report": rep.reference, "level": rep.forensics.get("level", rep.forensics["status"])})
    await db.commit()


async def check_in_background(report_id: uuid.UUID, originals: list[tuple[bytes, str]]) -> None:
    from app.db import SessionLocal

    async with SessionLocal() as db:
        await check(db, report_id, originals)
    originals.clear()  # the only copy of the originals: let it go
