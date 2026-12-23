"""Administration: government connections and modules. State administrators only."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import CurrentOfficer, DbSession, require
from app.core import audit, scope
from app.core.rbac import Permission
from app.models import Jurisdiction, OutboxMessage
from app.services import data_import, integrations

router = APIRouter(prefix="/settings", tags=["settings"])
integration_admin = [Depends(require(Permission.INTEGRATION_WRITE))]


@router.get("/integrations", dependencies=integration_admin)
async def list_integrations(db: DbSession) -> list[dict[str, Any]]:
    return [integrations.view(await integrations.get(db, k)) for k in integrations.CONNECTORS]


class IntegrationIn(BaseModel):
    mode: str
    config: dict[str, str] = {}
    secret: str | None = Field(None, max_length=500)


def _known(key: str) -> None:
    if key not in integrations.CONNECTORS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown connection.")


@router.put("/integrations/{key}", dependencies=integration_admin)
async def save_integration(key: str, body: IntegrationIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    _known(key)
    try:
        row = await integrations.save(db, officer, key, mode=body.mode, config=body.config, secret_value=body.secret)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
    return integrations.view(row)


@router.post("/integrations/{key}/test", dependencies=integration_admin)
async def test_integration(key: str, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    _known(key)
    return integrations.view(await integrations.test(db, officer, key))


@router.post("/integrations/irad/import", dependencies=integration_admin)
async def import_irad(file: Annotated[UploadFile, File()], db: DbSession, officer: CurrentOfficer) -> dict[str, int]:
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The file is larger than 5 MB.")
    try:
        return await data_import.patrol_sites_from_csv(db, officer, data)
    except data_import.ImportError_ as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


@router.get("/features")
async def list_features(db: DbSession, officer: CurrentOfficer) -> list[dict[str, Any]]:
    """Readable by every officer (the screens hide what is off); changed by state admins."""
    return [{"key": k, "label": label, "description": d, "enabled": await integrations.feature_on(db, k)}
            for k, (label, d, _) in integrations.FEATURES.items()]


class FeatureIn(BaseModel):
    enabled: bool


@router.put("/features/{key}", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def set_feature(key: str, body: FeatureIn, db: DbSession, officer: CurrentOfficer) -> dict[str, bool]:
    if key not in integrations.FEATURES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown module.")
    try:
        await integrations.set_feature(db, officer, key, body.enabled)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
    return {"enabled": body.enabled}


@router.post("/integrations/irad/crash-import", dependencies=integration_admin)
async def import_crashes(file: Annotated[UploadFile, File()], db: DbSession, officer: CurrentOfficer) -> dict[str, int]:
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The file is larger than 5 MB.")
    try:
        return await data_import.crash_stats_from_csv(db, officer, data)
    except data_import.ImportError_ as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


# --- rules -----------------------------------------------------------------------

@router.get("/policies")
async def get_policies(db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import workflow

    end = await workflow.warning_period_end(db)
    return {"warning_period_end": end.isoformat() if end else None,
            "warning_period_active": end is not None and end >= date.today()}


class PoliciesIn(BaseModel):
    warning_period_end: date | None = None


@router.put("/policies", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def set_policies(body: PoliciesIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import workflow

    await workflow.set_policy(db, officer, "warning_period_end",
                              body.warning_period_end.isoformat() if body.warning_period_end else None)
    return await get_policies(db, officer)


# --- server health and retention -----------------------------------------------------

@router.get("/server-health", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def server_health_now(db: DbSession, officer: CurrentOfficer, run: bool = False) -> dict[str, Any]:
    """The last checks (run=true checks again now). State-level administrators only."""
    from app.models import Policy
    from app.services import server_health

    if "/" in officer.jurisdiction_path:
        raise HTTPException(403, "Only a state-level administrator sees the server's health.")
    if run:
        state = await server_health.run(db)
    else:
        row = await db.get(Policy, server_health.KEY)
        state = (row.value.get("v") if row else None) or {}
    people = len(await server_health._recipients(db))
    return {"checks": [{"key": k, "label": server_health.LABELS[k], **state[k]} for k in server_health.LABELS if k in state],
            "recipients": people}


class RetentionIn(BaseModel):
    rejected: int | None = None
    challan: int | None = None
    reports: int | None = None
    contact: int | None = None
    plate_crops: int | None = None
    nic_files: int | None = None


@router.get("/retention", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def get_retention(db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import retention

    return {**await retention.due(db), "minimum": retention.MINIMUM, "default": retention.DEFAULT}


@router.put("/retention", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def set_retention(body: RetentionIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import retention

    try:
        await retention.set_rules(db, officer, body.model_dump(exclude_none=True))
    except retention.RetentionError as e:
        raise HTTPException(422, str(e))
    return {**await retention.due(db), "minimum": retention.MINIMUM, "default": retention.DEFAULT}


class PublicDashboardIn(BaseModel):
    on: bool
    note: str = Field("", max_length=300)


@router.get("/policies/public-dashboard")
async def get_public_dashboard(db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import public_stats

    return await public_stats.rules(db)


@router.put("/policies/public-dashboard", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def set_public_dashboard(body: PublicDashboardIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import public_stats

    try:
        return await public_stats.set_rules(db, officer, on=body.on, note=body.note)
    except PermissionError as e:
        raise HTTPException(403, str(e))


class CitizenChallansIn(BaseModel):
    on: bool
    notification_ref: str = Field("", max_length=200)
    offences: list[str]
    max_age_days: int = 7


@router.get("/policies/citizen-challans")
async def get_citizen_challans(db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import citizen_challans

    return await citizen_challans.rules(db)


@router.put("/policies/citizen-challans", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def set_citizen_challans(body: CitizenChallansIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import citizen_challans

    try:
        return await citizen_challans.set_rules(db, officer, on=body.on, notification_ref=body.notification_ref,
                                                offences=body.offences, max_age_days=body.max_age_days)
    except citizen_challans.CitizenChallanError as e:
        raise HTTPException(422, str(e))


# --- citizen rewards -------------------------------------------------------------------

class RewardsIn(BaseModel):
    on: bool
    order_ref: str = Field("", max_length=200)
    amount_inr: int = 0
    when: str = "stood"
    hold_days: int = 30
    monthly_cap: int = 5
    claim_days: int = 90


@router.get("/rewards", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def rewards_summary(db: DbSession) -> dict[str, Any]:
    from app.services import rewards

    return await rewards.summary(db)


@router.put("/rewards", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def set_rewards(body: RewardsIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import rewards

    try:
        return await rewards.set_rules(db, officer, **body.model_dump())
    except rewards.RewardError as e:
        raise HTTPException(422, str(e))


@router.post("/rewards/batch", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def reward_batch(db: DbSession, officer: CurrentOfficer) -> Response:
    """The payment list for the treasury: holds UPI IDs, so it is not cached and its making is audited."""
    from app.services import rewards

    try:
        batch, data = await rewards.make_batch(db, officer)
    except rewards.RewardError as e:
        raise HTTPException(409, str(e))
    return Response(data, media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{batch}.csv"', "Cache-Control": "no-store", "X-Batch": batch})


class RewardsPaidIn(BaseModel):
    paid_ref: str = Field(max_length=64)


@router.post("/rewards/batch/{batch}/paid", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def reward_batch_paid(batch: str, body: RewardsPaidIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import rewards

    try:
        return {"paid": await rewards.mark_paid(db, officer, batch[:24], body.paid_ref)}
    except rewards.RewardError as e:
        raise HTTPException(409, str(e))


# --- NIC e-Challan hand-over files --------------------------------------------------

def _batch_out(b) -> dict[str, Any]:
    return {"id": str(b.id), "number": b.number, "rows": b.rows, "sha256": b.sha256, "status": b.status,
            "made_at": b.made_at.isoformat(), "uploaded_at": b.uploaded_at.isoformat() if b.uploaded_at else None,
            "numbered": b.numbered}


@router.get("/echallan/batches", dependencies=[Depends(require(Permission.INTEGRATION_WRITE))])
async def nic_batches(db: DbSession) -> dict[str, Any]:
    from app.models import NicBatch
    from app.services import nic_handover

    rows = (await db.execute(select(NicBatch).order_by(NicBatch.made_at.desc()).limit(50))).scalars()
    return {"waiting": len(await nic_handover.waiting(db)), "batches": [_batch_out(b) for b in rows]}


@router.post("/echallan/batches", dependencies=[Depends(require(Permission.INTEGRATION_WRITE))])
async def nic_make_batch(db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import nic_handover

    try:
        return _batch_out(await nic_handover.make_batch(db, officer))
    except nic_handover.HandoverError as e:
        raise HTTPException(409, str(e))


async def _batch(db, batch_id: uuid.UUID):
    from app.models import NicBatch

    b = await db.get(NicBatch, batch_id)
    if b is None:
        raise HTTPException(404, "No such file.")
    return b


@router.get("/echallan/batches/{batch_id}/file", dependencies=[Depends(require(Permission.INTEGRATION_WRITE))])
async def nic_batch_file(batch_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> Response:
    from app.services import nic_handover

    b = await _batch(db, batch_id)
    data = await nic_handover.downloaded(db, b, officer)
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{b.number}.zip"',
                             "Cache-Control": "no-store"})


@router.post("/echallan/batches/{batch_id}/uploaded", dependencies=[Depends(require(Permission.INTEGRATION_WRITE))])
async def nic_batch_uploaded(batch_id: uuid.UUID, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import nic_handover

    try:
        return _batch_out(await nic_handover.mark_uploaded(db, await _batch(db, batch_id), officer))
    except nic_handover.HandoverError as e:
        raise HTTPException(409, str(e))


class NicNumbersIn(BaseModel):
    csv: str = Field(max_length=2_000_000)


@router.post("/echallan/payments", dependencies=[Depends(require(Permission.INTEGRATION_WRITE))])
async def nic_payments(body: NicNumbersIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import nic_handover

    if "/" in officer.jurisdiction_path:
        raise HTTPException(403, "Only a state-level administrator records NIC's payment report.")
    try:
        return await nic_handover.record_payments(db, officer, body.csv)
    except nic_handover.HandoverError as e:
        raise HTTPException(422, str(e))


@router.post("/echallan/batches/{batch_id}/numbers", dependencies=[Depends(require(Permission.INTEGRATION_WRITE))])
async def nic_batch_numbers(batch_id: uuid.UUID, body: NicNumbersIn, db: DbSession,
                            officer: CurrentOfficer) -> dict[str, Any]:
    from app.services import nic_handover

    try:
        return await nic_handover.record_numbers(db, await _batch(db, batch_id), officer, body.csv)
    except nic_handover.HandoverError as e:
        raise HTTPException(409, str(e))


# --- areas: pilot and control, for measuring results ---------------------------------

@router.get("/areas", dependencies=[Depends(require(Permission.OFFICER_READ))])
async def list_areas(db: DbSession, officer: CurrentOfficer) -> list[dict[str, Any]]:
    q = select(Jurisdiction).where(scope.visible(Jurisdiction.path, officer.jurisdiction_path)).order_by(Jurisdiction.path)
    return [{"path": j.path, "name": j.name, "level": j.level, "programme": j.programme,
             "programme_start": j.programme_start.isoformat() if j.programme_start else None,
             "outline": None if not j.geo else "approximate" if j.geo.get("approximate") else "official"}
            for j in (await db.execute(q)).scalars()]


@router.post("/areas/boundaries", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def import_boundaries(file: Annotated[UploadFile, File()], db: DbSession, officer: CurrentOfficer) -> dict[str, int]:
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The file is larger than 10 MB.")
    try:
        return await data_import.boundaries_from_geojson(db, officer, data)
    except data_import.ImportError_ as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


class AreaIn(BaseModel):
    programme: str
    programme_start: date | None = None


@router.put("/areas/{path:path}", dependencies=[Depends(require(Permission.FEATURE_WRITE))])
async def set_area(path: str, body: AreaIn, db: DbSession, officer: CurrentOfficer) -> dict[str, Any]:
    j = await db.get(Jurisdiction, path)
    if j is None or not scope.covers(officer.jurisdiction_path, path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown area.")
    if body.programme not in ("pilot", "control", "none"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose pilot, control or none.")
    if body.programme != "none" and body.programme_start is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give the date the programme starts.")
    j.programme, j.programme_start = body.programme, body.programme_start
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="area.programme_set",
                       record_type="feature", record_id=path,
                       detail={"area": path, "mode": body.programme, "officer": officer.full_name})
    await db.commit()
    return {"path": j.path, "programme": j.programme,
            "programme_start": j.programme_start.isoformat() if j.programme_start else None}


# --- outbox ----------------------------------------------------------------------

@router.get("/outbox", dependencies=integration_admin)
async def outbox(db: DbSession) -> dict[str, Any]:
    rows = (await db.execute(select(OutboxMessage.kind, OutboxMessage.status, func.count())
                             .group_by(OutboxMessage.kind, OutboxMessage.status))).all()
    notes = dict((await db.execute(select(OutboxMessage.kind, func.max(OutboxMessage.status_note))
                                   .group_by(OutboxMessage.kind))).all())
    # The latest messages, without who they went to or what they said.
    recent = (await db.execute(select(OutboxMessage).order_by(OutboxMessage.created_at.desc()).limit(25))).scalars()
    return {"counts": [{"kind": k, "status": s, "count": n} for k, s, n in rows], "notes": notes,
            "recent": [{"id": str(m.id), "kind": m.kind, "about": m.target_type, "number": (m.facts or {}).get("number")
                        or (m.facts or {}).get("reference") or (m.facts or {}).get("camera"),
                        "status": m.status, "channel": m.channel, "delivery": m.delivery, "note": m.status_note,
                        "attempts": m.attempts, "created_at": m.created_at.isoformat(),
                        "sent_at": m.sent_at.isoformat() if m.sent_at else None} for m in recent]}


@router.post("/integrations/helpline/key", dependencies=integration_admin)
async def helpline_key(db: DbSession, officer: CurrentOfficer) -> dict[str, str]:
    """A new key for the Indicus helpline bot, shown once. The old one stops working."""
    from app.api.v1 import helpline
    from app.config import settings as cfg
    from app.core import audit, crypto

    key = helpline.new_key()
    row = await integrations.get(db, "helpline")
    row.mode, row.secret_encrypted, row.updated_by_id = "live", crypto.encrypt_json({"secret": key}), officer.id
    db.add(row)
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="integration.updated",
                       record_type="integration", record_id="helpline",
                       detail={"mode": "live", "secret_changed": True, "officer": officer.full_name})
    await db.commit()
    return {"key": key, "address": f"{cfg.public_api_url.rstrip('/')}{cfg.api_v1_prefix}/helpline"}


@router.post("/outbox/dispatch", dependencies=integration_admin)
async def dispatch(db: DbSession) -> dict[str, int]:
    from app.services import workflow

    return await workflow.dispatch(db)
