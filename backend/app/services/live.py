"""Live operation: GPS readings streamed from patrol vehicles, and the heartbeat of
each camera's software, so supervisors see which cameras are working."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import audit
from app.models import Camera, GpsFix, Vehicle
from app.services import location

log = logging.getLogger(__name__)
SILENT_AFTER = timedelta(minutes=5)
BEHIND_S = 15 * 60
MAX_FIXES = 600


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) else None


async def store_fixes(db: AsyncSession, camera: Camera | None, fixes: list[dict[str, Any]], sent_by: str,
                      vehicle: Vehicle | None = None) -> int:
    """Readings for one mobile camera, or for a vehicle (then shared by all its cameras)."""
    if vehicle is None and camera is not None and camera.vehicle_id:
        vehicle = await db.get(Vehicle, camera.vehicle_id)
    if vehicle is None and (camera is None or camera.kind not in location.MOBILE):
        raise ValueError("Only mobile cameras and patrol vehicles send live GPS.")
    n = 0
    now = datetime.now(UTC)
    for f in fixes[:MAX_FIXES]:
        try:
            at = datetime.fromisoformat(str(f["at"]))
        except (KeyError, ValueError):
            continue
        if at.tzinfo is None or abs((now - at).total_seconds()) > 7 * 86400 or not location.valid_point(f.get("lat"), f.get("lon")):
            continue
        db.add(GpsFix(camera_id=None if vehicle else camera.id, vehicle_id=vehicle.id if vehicle else None, at=at, lat=float(f["lat"]), lon=float(f["lon"]),
                      accuracy_m=_num(f.get("accuracy_m")), speed_kmh=_num(f.get("speed_kmh")),
                      heading_deg=_num(f.get("heading_deg")), received_at=now, sent_by=sent_by[:64]))
        n += 1
    last = max((str(f.get("at")) for f in fixes), default=None)
    cams = [camera] if vehicle is None else list((await db.execute(
        select(Camera).where(Camera.vehicle_id == vehicle.id))).scalars())
    for c in cams:
        c.health = {**(c.health or {}), "gps_last_at": last}
    await db.commit()
    return n


async def fix_for(db: AsyncSession, camera: Camera, at: datetime) -> dict[str, Any] | None:
    """The stored reading nearest the frame's time, within location.MAX_GAP_S."""
    gap = timedelta(seconds=location.MAX_GAP_S)
    who = GpsFix.vehicle_id == camera.vehicle_id if camera.vehicle_id else GpsFix.camera_id == camera.id
    rows = (await db.execute(select(GpsFix).where(who, GpsFix.at.between(at - gap, at + gap))
                             .order_by(func.abs(func.extract("epoch", GpsFix.at - at))).limit(1))).scalars().all()
    if not rows:
        return None
    f = rows[0]
    return {"lat": f.lat, "lon": f.lon, "accuracy_m": f.accuracy_m, "at": f.at.isoformat(), "speed_kmh": f.speed_kmh,
            "heading_deg": f.heading_deg, "live": True}


async def heartbeat(db: AsyncSession, camera: Camera, beat: dict[str, Any]) -> None:
    keep = ("status", "backlog_s", "pending_files", "last_frame_at", "last_file", "clock", "errors", "software",
            "source", "stream_ok")
    was = camera.health or {}
    camera.health = {**{k: beat.get(k) for k in keep}, "gps_last_at": was.get("gps_last_at")}
    camera.last_seen_at = datetime.now(UTC)
    if was.get("silent_since"):
        await audit.record(db, actor_type="service", actor_id="camera-health", action="camera.back",
                           record_type="camera", record_id=camera.id, detail={"silent_since": was["silent_since"]})
        if was.get("alerted"):
            from app.services import messages

            await messages.camera_alert(db, camera, back=True, since=datetime.fromisoformat(was["silent_since"]))
    await db.commit()


def state(camera: Camera, now: datetime | None = None) -> dict[str, Any]:
    """ok | behind | clock | gps | silent | never, with a reason a supervisor can act on."""
    now = now or datetime.now(UTC)
    h = camera.health or {}
    if camera.last_seen_at is None:
        return {"state": "never", "reason": "The camera software has never reported."}
    age = now - camera.last_seen_at
    if age > SILENT_AFTER:
        return {"state": "silent", "reason": f"No report for {int(age.total_seconds() // 60)} minutes."}
    if h.get("status") == "stopped":
        return {"state": "silent", "reason": "The camera software was stopped."}
    if h.get("stream_ok") is False:
        return {"state": "silent", "reason": "The software is running but the camera stream is down."}
    if (h.get("backlog_s") or 0) > BEHIND_S:
        return {"state": "behind", "reason": f"{int(h['backlog_s'] // 60)} minutes of video waiting to be processed."}
    off = (h.get("clock") or {}).get("offset_ms")
    if not isinstance(off, (int, float)) or abs(off) > 2000:
        return {"state": "clock", "reason": "Its clock is not checked or is more than 2 s off standard time."}
    if camera.kind in location.MOBILE:
        try:
            gps_age = now - datetime.fromisoformat(str(h.get("gps_last_at")))
        except (TypeError, ValueError):
            gps_age = None
        if gps_age is None or gps_age > SILENT_AFTER:
            return {"state": "gps", "reason": "No live GPS from the vehicle's phone in the last 5 minutes."}
    return {"state": "ok", "reason": "Working."}


async def check_silence(db: AsyncSession, now: datetime | None = None) -> int:
    """Marks cameras that went silent (once per silence), with an audit entry and an
    alert to the officers who asked for one. Returns how many went silent now."""
    now = now or datetime.now(UTC)
    gone = 0
    for cam in (await db.execute(select(Camera).where(Camera.last_seen_at.is_not(None)))).scalars():
        h = dict(cam.health or {})
        if now - cam.last_seen_at > SILENT_AFTER and not h.get("silent_since"):
            gone += 1
            h["silent_since"] = cam.last_seen_at.isoformat()
            n = 0
            # Fixed cameras always; a vehicle's or body camera only while it is streamed
            # (one copied at the depot is silent between visits by design).
            if cam.enabled or cam.kind not in location.MOBILE:
                from app.services import messages

                n = await messages.camera_alert(db, cam, back=False, since=cam.last_seen_at)
            h["alerted"] = n > 0
            cam.health = h
            await audit.record(db, actor_type="service", actor_id="camera-health", action="camera.silent",
                               record_type="camera", record_id=cam.id,
                               detail={"last_seen_at": cam.last_seen_at.isoformat(), "alerts": n})
    await db.commit()
    return gone


async def watch_silence(session_factory, every_s: int = 60) -> None:
    last_purge = datetime.min.replace(tzinfo=UTC)
    while True:
        try:
            async with session_factory() as db:
                now = datetime.now(UTC)
                await check_silence(db, now)
                if now - last_purge > timedelta(hours=1):
                    last_purge = now
                    await db.execute(delete(GpsFix).where(GpsFix.at < now - timedelta(days=settings.gps_keep_days)))
                    await db.commit()
        except Exception as e:  # noqa: BLE001 - the watch must not die
            log.warning("camera silence check failed: %s", type(e).__name__)
        await asyncio.sleep(every_s)
