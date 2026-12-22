"""The words sent to a vehicle owner: a challan notice or a citizen-report warning.

Texts carry placeholders ({owner}, {plate}); the real values are filled in only at
the moment of sending, here, never by an AI model. When Indicus is connected, an
Indicus agent may write the wording from facts that contain nothing personal.
"""

from __future__ import annotations

import logging
import re

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import indicus_client, integrations

log = logging.getLogger(__name__)

PLACEHOLDERS = ("{owner}", "{plate}")

WARNING = (
    "{owner} ji, aapke vahan {plate} ko {when} {place} par {offence_hi} karte dekha gaya. "
    "Yeh chetavani hai, challan nahi. Kripya surakshit chalaayein. "
    "/ Your vehicle {plate} was seen {offence_en} at {place} on {when}. This is a warning, not a fine. "
    "Ref {number}. - {product}"
)

CHALLAN = (
    "{owner} ji, aapke vahan {plate} ka e-challan {number} jaari hua hai: {offence_hi}, {place}, {when}. "
    "Jurmana Rs {fine}. / e-Challan {number} for vehicle {plate}: {offence_en} at {place} on {when}. "
    "Fine Rs {fine}. - {product}"
)

_PERSONAL = re.compile(r"\b[6-9]\d{9}\b|@")  # a phone number or an email address


def template(kind: str, **facts: str) -> str:
    base = WARNING if kind == "warning" else CHALLAN
    # Fill every fact now except the personal ones, which stay as placeholders.
    return base.format(owner="{owner}", plate="{plate}", product=settings.product_name, **facts)


async def draft(db: AsyncSession, kind: str, **facts: str) -> tuple[str, str]:
    """Returns (text, source). Falls back to the template on any problem."""
    text = template(kind, **facts)
    if not await integrations.feature_on(db, "indicus_notices"):
        return text, "template"
    row = await integrations.get(db, "indicus")
    agent = row.config.get("notice_agent_id")
    if row.mode != "live" or not agent or not row.secret_encrypted:
        return text, "template"
    prompt = (
        f"Write a short SMS (under 320 characters) in Hindi then English for a traffic {kind}. "
        "Use exactly the placeholders {owner} and {plate} where the owner's name and the vehicle number go. "
        f"Facts: {facts}. Polite, plain words. Say clearly whether it is a warning or a fine."
    )
    try:
        client = indicus_client.IndicusClient(settings.model_copy(update={
            "indicus_base_url": row.config.get("base_url", ""), "indicus_workspace_id": row.config.get("workspace_id", ""),
            "indicus_api_key": integrations.secret(row)}))
        run = await client.run_agent(agent, prompt)
        out = run.output_text.strip()
        if run.status == "completed" and all(p in out for p in PLACEHOLDERS) and not _PERSONAL.search(out):
            return out[:480], "indicus"
    except Exception as e:  # noqa: BLE001 - the template is always good enough
        log.warning("Indicus notice draft failed: %s", type(e).__name__)
    return text, "template"


def fill(text: str, *, owner: str, plate: str) -> str:
    """Only ever called when actually sending."""
    return text.replace("{owner}", owner).replace("{plate}", plate)
