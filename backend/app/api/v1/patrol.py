from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentOfficer, DbSession, require
from app.core.rbac import Permission
from app.core import audit, scope
from app.models import PatrolSite
from app.services import integrations, patrol

router = APIRouter(prefix="/patrol", tags=["patrol"], dependencies=[Depends(require(Permission.PATROL_READ))])


@router.get("/plan")
async def daily_plan(db: DbSession, officer: CurrentOfficer, day: date | None = None, area: str | None = None,
                     teams: int = 3) -> dict[str, Any]:
    """Confidential: only supervisors see it, and every view is recorded."""
    if not await integrations.feature_on(db, "patrol_plan"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The patrol plan is switched off.")
    day = day or date.today()
    if abs((day - date.today()).days) > 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Plans are shown for yesterday, today and tomorrow only.")
    path = area if area and scope.covers(officer.jurisdiction_path, area) else officer.jurisdiction_path
    sites = list((await db.execute(select(PatrolSite).where(
        scope.visible(PatrolSite.jurisdiction_path, officer.jurisdiction_path, area))
        .order_by(PatrolSite.name))).scalars())
    rows = patrol.plan(sites, day, path, max(1, min(teams, 10)))
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="patrol.plan_viewed",
                       record_type="patrol", record_id=f"{path}:{day.isoformat()}",
                       detail={"officer": officer.full_name, "badge": officer.badge_no})
    await db.commit()
    for r in rows:
        r["site_id"] = str(r["site_id"])
    return {"day": day.isoformat(), "area": path, "sites": len(sites), "plan": rows}
