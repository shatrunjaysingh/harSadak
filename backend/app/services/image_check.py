"""The AI second look: one cropped, face-blurred frame per case, read by Indicus's
Document Extraction Engine (the one its invoice bot uses) on the model the state's
Indicus workspace chose for it.

What it may do, fixed here:

* Advise. The officer sees what the model saw (riders, helmets, the plate it read)
  next to the evidence. A plate it reads is a suggestion the officer must accept,
  and it is then checked against VAHAN like any other.
* Clear a *candidate*. The camera software sends every two-wheeler it is unsure
  about (helmet) and cars facing it (seatbelt, phone in hand: nothing local can see
  into a cabin); a candidate the model clearly says is fine is closed as
  "ai_cleared" and never reaches an officer. Nobody is fined or warned by that,
  and cleared cases stay listed for spot checks.
* Never approve, fine or warn. Only an officer does, in cases.decide.

What it sends: the region around the vehicle only, already blurred, as a JPEG
without metadata. No name, owner, phone or address ever goes out; the plate is in
the picture, which is why the model must run where the state's data may go.
"""

from __future__ import annotations

import io
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import audit
from app.models import Case
from app.services import evidence_store, indicus_client, integrations, vehicle_registry

log = logging.getLogger(__name__)

CANDIDATE = "ai_pending"   # a helmet candidate waiting for the second look
CLEARED = "ai_cleared"     # the second look found nothing: closed, never shown as a case
MAX_SIDE = 768

DOC_TYPE = "traffic_frame"

#: The document type HarSadak defines in Indicus's document engine (the engine the
#: invoice bot reads with). Every field comes back with a confidence.
TYPE = {
    "key": DOC_TYPE,
    "label": "Traffic camera frame",
    "instructions": (
        "This is one frame from a road traffic camera, cropped to one vehicle. Faces are blurred on purpose. "
        "Report only what is clearly visible. Leave a field empty when you cannot see it clearly: never guess, "
        "and never guess characters of a number plate. Do not describe people."
    ),
    "fields": [
        {"key": "two_wheeler", "label": "Two-wheeler", "type": "bool",
         "description": "Is the main vehicle a motorcycle or scooter?"},
        {"key": "riders", "label": "People on the two-wheeler", "type": "number",
         "description": "How many people are sitting on the two-wheeler, the rider included."},
        {"key": "riders_without_helmet", "label": "Riders without a helmet", "type": "number",
         "description": "How many of them have no helmet on the head. Empty if heads are not visible."},
        {"key": "wrong_side", "label": "Going the wrong way", "type": "bool",
         "description": "Only if the road markings or other traffic clearly show it moves against the traffic."},
        {"key": "driver_seatbelt", "label": "Driver wearing a seatbelt", "type": "bool",
         "description": "Car, truck or bus seen from the front: is the belt across the driver's chest clearly visible? "
                        "Empty if the windscreen does not show it clearly (glare, tint, angle)."},
        {"key": "phone_in_hand", "label": "Driver holding a phone", "type": "bool",
         "description": "Is the driver (or rider) clearly holding a phone to the ear or looking at one in the hand? "
                        "Empty if unclear."},
        {"key": "plate", "label": "Registration number", "type": "text",
         "description": "The number plate exactly as visible, e.g. JH05AB1234. Empty if any character is unclear."},
        {"key": "note", "label": "What is visible", "type": "text",
         "description": "One short sentence about the vehicle and what makes the answer certain or not."},
    ],
}

SURE = 0.6        # below this a field counts as "could not see"
PLATE_SURE = 0.8  # a suggested plate must be read with more certainty


def doc_type(row: Any) -> str:
    return (row.config.get("image_doc_type") or DOC_TYPE).strip()


def _client(row: Any) -> indicus_client.IndicusClient:
    return indicus_client.IndicusClient(settings.model_copy(update={
        "indicus_base_url": row.config.get("base_url", ""), "indicus_workspace_id": row.config.get("workspace_id", ""),
        "indicus_api_key": integrations.secret(row)}))


async def set_up(row: Any, client: indicus_client.IndicusClient | None = None) -> None:
    await (client or _client(row)).save_doc_type({**TYPE, "key": doc_type(row)})


async def available(db: AsyncSession) -> tuple[bool, Any]:
    if not await integrations.feature_on(db, "ai_image_check"):
        return False, None
    row = await integrations.get(db, "indicus")
    ok = row.mode == "live" and bool(row.config.get("base_url")) and bool(row.secret_encrypted)
    return ok, row


def crop(jpeg: bytes, boxes: list[dict[str, Any]]) -> bytes:
    """The vehicle and its riders with a margin, re-encoded (no EXIF), at most MAX_SIDE."""
    img = Image.open(io.BytesIO(jpeg)).convert("RGB")
    w, h = img.size
    pts = [b["box"] for b in boxes if isinstance(b.get("box"), (list, tuple)) and len(b["box"]) == 4]
    if pts:
        x1, y1 = min(p[0] for p in pts), min(p[1] for p in pts)
        x2, y2 = max(p[2] for p in pts), max(p[3] for p in pts)
        mx, my = (x2 - x1) * 0.25 + 16, (y2 - y1) * 0.25 + 16
        img = img.crop((max(0, int(x1 - mx)), max(0, int(y1 - my)), min(w, int(x2 + mx)), min(h, int(y2 + my))))
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


def parse(read: dict[str, Any]) -> dict[str, Any] | None:
    """The engine's read, kept to our fields, with anything uncertain set to None."""
    if read.get("status") != "done":
        return None
    fields = read.get("fields")
    if not isinstance(fields, dict):
        return None

    def get(key: str, sure: float = SURE) -> str | None:
        f = fields.get(key)
        if not isinstance(f, dict) or not f.get("value") or f.get("ok") is False:
            return None
        try:
            return str(f["value"]) if float(f.get("confidence", 0)) >= sure else None
        except (TypeError, ValueError):
            return None

    def num(key: str) -> int | None:
        v = get(key)
        try:
            n = float(v) if v is not None else None
        except ValueError:
            return None
        return int(n) if n is not None and n.is_integer() and 0 <= n <= 10 else None

    def flag(key: str) -> bool | None:
        v = get(key)
        return None if v is None else v == "true"

    plate = vehicle_registry.normalise(get("plate", PLATE_SURE) or "")
    readable = vehicle_registry.looks_valid(plate)
    return {
        "two_wheeler": flag("two_wheeler"),
        "riders": num("riders"),
        "riders_without_helmet": num("riders_without_helmet"),
        "wrong_side": flag("wrong_side"),
        "driver_seatbelt": flag("driver_seatbelt"),
        "phone_in_hand": flag("phone_in_hand"),
        "plate": plate if readable else "",
        "plate_readable": readable,
        "note": (get("note", 0) or "")[:200],
    }


def outcome(violation: str, a: dict[str, Any]) -> str:
    """yes / no / unsure, from the answer's facts rather than its summary alone."""
    if violation == "no_helmet" and a["riders_without_helmet"] is not None:
        return "yes" if a["riders_without_helmet"] > 0 else "no"
    if violation == "triple_riding" and a["riders"] is not None:
        return "yes" if a["riders"] >= 3 else "no"
    if violation == "wrong_side" and a["wrong_side"] is not None:
        return "yes" if a["wrong_side"] else "no"
    if violation == "no_seatbelt":
        if a.get("driver_seatbelt") is False:
            return "yes"
        if a.get("phone_in_hand"):
            return "phone"  # belted, but on the phone: the case becomes phone use
        if a.get("driver_seatbelt") is True and a.get("phone_in_hand") is False:
            return "no"
    if violation == "phone_use" and a.get("phone_in_hand") is not None:
        return "yes" if a["phone_in_hand"] else "no"
    return "unsure"


async def check(db: AsyncSession, case_id: uuid.UUID, *, client: indicus_client.IndicusClient | None = None) -> Case | None:
    """Run the second look for one case and record it. Safe to call when switched off."""
    case = await db.get(Case, case_id, populate_existing=True)
    if case is None or case.ai_check is not None and case.ai_check.get("status") == "done":
        return case
    ok, row = await available(db)
    if not ok:
        if case.status == CANDIDATE:  # nothing to filter with: an officer looks instead
            case.status = "needs_plate"
            case.ai_check = {"status": "unavailable", "at": datetime.now(UTC).isoformat()}
            await db.commit()
        return case

    best = max(case.detections, key=lambda d: d.confidence)
    image = crop(evidence_store.read(best.frame), best.boxes)
    name = f"case-{case.number}.jpg"
    record: dict[str, Any] = {"status": "failed", "at": datetime.now(UTC).isoformat(), "source": "indicus"}
    try:
        client = client or _client(row)
        try:
            read = await client.extract(doc_type(row), name, image, "image/jpeg", ref=case.number)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 404:  # 404: the type is not set up in this workspace yet
                raise
            await set_up(row, client)
            read = await client.extract(doc_type(row), name, image, "image/jpeg", ref=case.number)
        answer = parse(read)
        record["extraction_id"] = read.get("id")
        record["model"] = read.get("model")
        if answer:
            record = {**record, "status": "done", "answer": answer, "outcome": outcome(case.violation, answer)}
        else:
            record["error"] = read.get("error") or "no usable answer"
    except Exception as e:  # noqa: BLE001 - the officer still sees the case
        log.warning("AI image check failed for %s: %s", case.number, type(e).__name__)
        record["error"] = type(e).__name__

    if record.get("outcome") == "phone" and case.violation == "no_seatbelt":
        # The second look saw a phone, not a missing belt: an officer judges it as phone use.
        record["outcome"], record["changed_from"] = "yes", "no_seatbelt"
        case.violation = "phone_use"
        for d in case.detections:
            d.violation = "phone_use"
    case.ai_check = record
    if case.status == CANDIDATE:
        case.status = CLEARED if record.get("outcome") == "no" else "needs_plate"
    await audit.record(
        db, actor_type="service", actor_id="indicus", action="case.ai_checked", record_type="case",
        record_id=str(case.id),
        detail={"case": case.number, "outcome": record.get("outcome", record["status"]), "status": case.status,
                "violation": case.violation, **({"changed_from": record["changed_from"]} if record.get("changed_from") else {})},
    )
    await db.commit()
    return case


async def check_in_background(case_id: uuid.UUID) -> None:
    from app.db import SessionLocal

    async with SessionLocal() as db:
        await check(db, case_id)
