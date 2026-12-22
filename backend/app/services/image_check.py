"""The AI second look: one cropped, face-blurred frame per case, sent through Indicus
to whichever vision model the state chose there.

What it may do, fixed here:

* Advise. The officer sees what the model saw (riders, helmets, the plate it read)
  next to the evidence. A plate it reads is a suggestion the officer must accept,
  and it is then checked against VAHAN like any other.
* Clear a helmet *candidate*. The camera software sends every two-wheeler it is
  unsure about; a candidate the model clearly says is fine is closed as
  "ai_cleared" and never reaches an officer. Nobody is fined or warned by that,
  and cleared cases stay listed for spot checks.
* Never approve, fine or warn. Only an officer does, in cases.decide.

What it sends: the region around the vehicle only, already blurred, as a JPEG
without metadata. No name, owner, phone or address ever goes out; the plate is in
the picture, which is why the model must run where the state's data may go.
"""

from __future__ import annotations

import io
import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any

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

PROMPT = (
    "You are checking one traffic camera image for an officer. Faces are blurred on purpose. "
    "Read the attached image file {file}. The camera software suspects: {suspected}. "
    "Answer with one JSON object and nothing else:\n"
    '{{"two_wheeler": true|false, "riders": <number of people on the two-wheeler, or null>, '
    '"riders_without_helmet": <number, or null>, "wrong_side": true|false|null, '
    '"plate": "<registration number exactly as visible, or empty>", "plate_readable": true|false, '
    '"violation_seen": "yes"|"no"|"unsure", "note": "<one short sentence on what you see>"}}\n'
    "Rules: say unsure rather than guess; never guess plate characters; do not describe people."
)

SUSPECTED = {
    "no_helmet": "a rider without a helmet",
    "triple_riding": "more than two people on a two-wheeler",
    "wrong_side": "a vehicle going the wrong way",
}


async def available(db: AsyncSession) -> tuple[bool, Any]:
    if not await integrations.feature_on(db, "ai_image_check"):
        return False, None
    row = await integrations.get(db, "indicus")
    ok = row.mode == "live" and bool(row.config.get("vision_agent_id")) and bool(row.secret_encrypted)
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


_JSON = re.compile(r"\{.*\}", re.DOTALL)


def parse(text: str) -> dict[str, Any] | None:
    """The model's answer, kept to the fields above with their types checked."""
    m = _JSON.search(text or "")
    if not m:
        return None
    try:
        raw = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None

    def num(v: Any) -> int | None:
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 10 else None

    def flag(v: Any) -> bool | None:
        return v if isinstance(v, bool) else None

    seen = raw.get("violation_seen")
    plate = vehicle_registry.normalise(str(raw.get("plate") or ""))
    readable = raw.get("plate_readable") is True and vehicle_registry.looks_valid(plate)
    return {
        "two_wheeler": flag(raw.get("two_wheeler")),
        "riders": num(raw.get("riders")),
        "riders_without_helmet": num(raw.get("riders_without_helmet")),
        "wrong_side": flag(raw.get("wrong_side")),
        "plate": plate if readable else "",
        "plate_readable": readable,
        "violation_seen": seen if seen in ("yes", "no", "unsure") else "unsure",
        "note": str(raw.get("note") or "")[:200],
    }


def outcome(violation: str, a: dict[str, Any]) -> str:
    """yes / no / unsure, from the answer's facts rather than its summary alone."""
    if violation == "no_helmet" and a["riders_without_helmet"] is not None:
        return "yes" if a["riders_without_helmet"] > 0 else "no"
    if violation == "triple_riding" and a["riders"] is not None:
        return "yes" if a["riders"] >= 3 else "no"
    if violation == "wrong_side" and a["wrong_side"] is not None:
        return "yes" if a["wrong_side"] else "no"
    return a["violation_seen"]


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
        client = client or indicus_client.IndicusClient(settings.model_copy(update={
            "indicus_base_url": row.config.get("base_url", ""), "indicus_workspace_id": row.config.get("workspace_id", ""),
            "indicus_api_key": integrations.secret(row)}))
        att = await client.upload(name, image, "image/jpeg")
        run = await client.run_agent(row.config["vision_agent_id"],
                                     PROMPT.format(file=name, suspected=SUSPECTED.get(case.violation, case.violation)),
                                     attachment_ids=[att], wait_s=90)
        answer = parse(run.output_text) if run.status == "completed" else None
        if answer:
            record = {**record, "status": "done", "run_id": run.run_id, "answer": answer,
                      "outcome": outcome(case.violation, answer)}
        else:
            record["error"] = "no usable answer"
            record["run_id"] = run.run_id
    except Exception as e:  # noqa: BLE001 - the officer still sees the case
        log.warning("AI image check failed for %s: %s", case.number, type(e).__name__)
        record["error"] = type(e).__name__

    case.ai_check = record
    if case.status == CANDIDATE:
        case.status = CLEARED if record.get("outcome") == "no" else "needs_plate"
    await audit.record(
        db, actor_type="service", actor_id="indicus", action="case.ai_checked", record_type="case",
        record_id=str(case.id),
        detail={"case": case.number, "outcome": record.get("outcome", record["status"]), "status": case.status},
    )
    await db.commit()
    return case


async def check_in_background(case_id: uuid.UUID) -> None:
    from app.db import SessionLocal

    async with SessionLocal() as db:
        await check(db, case_id)
