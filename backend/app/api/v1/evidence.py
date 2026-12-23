"""Evidence images and challan PDFs. A file is served only when it belongs to a case in
the officer's area; every view is written to the audit chain."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import CurrentOfficer, DbSession
from app.core import audit, scope
from app.models import Case, Challan, Detection, EvidenceFile
from app.services import evidence_store

router = APIRouter(tags=["evidence"])


async def _send(db: DbSession, ev: EvidenceFile, officer: CurrentOfficer, case: Case,
                filename: str | None = None) -> Response:
    try:
        data = evidence_store.read(ev)
    except evidence_store.EvidenceIntegrityError:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "This file failed its integrity check.")
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="evidence.viewed",
                       record_type="case", record_id=str(case.id), detail={"case": case.number, "sha256": ev.sha256, **audit.who(officer)})
    await db.commit()
    headers = {"X-Content-SHA256": ev.sha256, "Cache-Control": "no-store"}
    if filename:
        headers["Content-Disposition"] = f'inline; filename="{filename}"'
    return Response(data, media_type=ev.mime, headers=headers)


@router.get("/evidence/{evidence_id}")
async def get_evidence(evidence_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> Response:
    row = (await db.execute(
        select(EvidenceFile, Case).join(Detection, Detection.frame_evidence_id == EvidenceFile.id)
        .join(Case, Case.id == Detection.case_id)
        .where(EvidenceFile.id == evidence_id, scope.visible(Case.jurisdiction_path, officer.jurisdiction_path))
        .limit(1))).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    return await _send(db, row[0], officer, row[1])


@router.get("/cases/{case_id}/plate-crop")
async def plate_crop(case_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> Response:
    """The camera's crop of the plate, once the review screen may show its read."""
    from app.services import plate_reading

    case = (await db.execute(select(Case).where(
        Case.id == case_id, scope.visible(Case.jurisdiction_path, officer.jurisdiction_path)))).scalar_one_or_none()
    shown = plate_reading.shown(case) if case else None
    if not shown or not shown.get("crop_evidence_id"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    return await _send(db, await db.get(EvidenceFile, uuid.UUID(shown["crop_evidence_id"])), officer, case)


@router.get("/challans/{challan_id}/pdf")
async def challan_pdf(challan_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> Response:
    row = (await db.execute(
        select(Challan, Case).join(Case, Case.id == Challan.case_id)
        .where(Challan.id == challan_id, scope.visible(Case.jurisdiction_path, officer.jurisdiction_path)))).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    ch, case = row
    return await _send(db, ch.pdf, officer, case, filename=f"{ch.number}.pdf")
