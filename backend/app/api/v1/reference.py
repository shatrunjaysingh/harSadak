from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentOfficer, DbSession
from app.core import scope
from app.core.offences import OFFENCES, REJECT_REASONS
from app.models import Jurisdiction

router = APIRouter(tags=["reference"])


@router.get("/reference")
async def reference(_: CurrentOfficer) -> dict[str, Any]:
    return {"offences": {k: {"label": o.label, "label_hi": o.label_hi, "section": o.section,
                             "fine_inr": o.fine_inr} for k, o in OFFENCES.items()},
            "reject_reasons": REJECT_REASONS}


@router.get("/jurisdictions")
async def jurisdictions(db: DbSession, officer: CurrentOfficer) -> list[dict[str, Any]]:
    """The areas inside the officer's own: what the area filter offers."""
    q = select(Jurisdiction).where(scope.visible(Jurisdiction.path, officer.jurisdiction_path)).order_by(Jurisdiction.path)
    return [{"path": j.path, "name": j.name, "level": j.level} for j in (await db.execute(q)).scalars()]

