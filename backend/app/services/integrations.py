"""Connections to government systems and services.

Each connection is described here: what it is for, which modes it has, and which
fields the state must supply. "live" for a government system can only work once the
state has an agreement with the system's owner (NIC, MoRTH, the Smart City SPV) and
the access details; until then the test says so plainly instead of pretending.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import audit, crypto
from app.models import FeatureSetting, Integration, Officer


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    hint: str = ""


@dataclass(frozen=True)
class Connector:
    key: str
    name: str
    owner: str
    purpose: str
    modes: tuple[str, ...]
    default_mode: str
    fields: tuple[Field, ...] = ()
    secret_label: str | None = None
    #: What a state needs to obtain before "live" can work.
    needs: str = ""
    accepts_file: bool = False


CONNECTORS: dict[str, Connector] = {c.key: c for c in [
    Connector("vahan", "Vehicle registration (VAHAN)", "MoRTH / NIC",
              "Looks up the registered vehicle and owner for a number plate.",
              ("sample", "live"), "sample",
              (Field("base_url", "API address", "Given by NIC with the access agreement"),
               Field("client_id", "Client ID")),
              "API key", "A data-sharing agreement with MoRTH/NIC for VAHAN, through the state Transport Department."),
    Connector("echallan", "e-Challan (NIC)", "MoRTH / NIC",
              "Hands approved challans to the national e-Challan system, where they are served and paid. "
              "File: a daily file an officer uploads to the NIC portal (no owner details in it: NIC takes them "
              "from VAHAN). Live: NIC's API, once NIC gives the state its specification.",
              ("off", "file", "live"), "off",
              (Field("base_url", "API address", "Live only"), Field("state_code", "State code", "e.g. JH"),
               Field("department_code", "Department code"),
               Field("code_no_helmet", "NIC offence code: no helmet", "As configured for the state in NIC e-Challan"),
               Field("code_triple_riding", "NIC offence code: triple riding"),
               Field("code_wrong_side", "NIC offence code: wrong side"),
               Field("code_red_light", "NIC offence code: red light"),
               Field("code_stop_line", "NIC offence code: stop line"),
               Field("code_no_seatbelt", "NIC offence code: no seatbelt"),
               Field("code_phone_use", "NIC offence code: phone while driving"),
               Field("code_no_parking", "NIC offence code: no parking")),
              "API key", "Onboarding with NIC as an approved e-Challan source for the state."),
    Connector("iccc", "City CCTV control centre (ICCC / ITMS)", "Smart City SPV / Police",
              "Brings video from existing city cameras to the detection service.",
              ("off", "live"), "off",
              (Field("vms_url", "Video management system address", "RTSP or the VMS's API"),
               Field("username", "Username")),
              "Password", "Permission from the Smart City SPV or Police to read camera feeds or recordings."),
    Connector("irad", "Crash data (IRAD / eDAR)", "MoRTH / IIT Madras",
              "Crash locations, used to weight the patrol plan towards black spots.",
              ("off", "file", "live"), "file",
              (Field("base_url", "API address"),), "API key",
              "IRAD API access through the state Police. Until then, load an IRAD export as a CSV file.",
              accepts_file=True),
    Connector("messages", "Messages: WhatsApp and SMS (Indicus Chat & Messaging)", "IndicusAI",
              "Sends warnings and challan notices to vehicle owners, updates to people who reported, and camera "
              "alerts to supervisors, through the WhatsApp and SMS numbers set up in Indicus Chat & Messaging. "
              "Opt-outs, delivery receipts and the message log are kept there.",
              ("off", "live"), "off",
              (Field("order", "Channels, in order", "whatsapp,sms: WhatsApp first, SMS if WhatsApp cannot take it"),
               Field("language", "WhatsApp template language", "e.g. hi"),
               Field("wa_warning", "WhatsApp template: warning",
                     "Values in order: owner, vehicle, number, offence, place, when"),
               Field("wa_challan", "WhatsApp template: challan",
                     "Values in order: owner, vehicle, number, offence, place, when, fine"),
               Field("wa_cancelled", "WhatsApp template: challan cancelled", "Values in order: owner, vehicle, number"),
               Field("wa_report", "WhatsApp template: report update", "Values in order: reference, what happened"),
               Field("wa_alert", "WhatsApp template: camera alert", "Values in order: camera, place, since"),
               Field("wa_system", "WhatsApp template: server alert", "Values in order: problem, what was found, since"),
               Field("dlt_warning", "DLT template ID: warning"),
               Field("dlt_challan", "DLT template ID: challan"),
               Field("dlt_cancelled", "DLT template ID: challan cancelled"),
               Field("dlt_report", "DLT template ID: report update"),
               Field("dlt_alert", "DLT template ID: camera alert"),
               Field("dlt_system", "DLT template ID: server alert")),
              "Indicus API key that may send messages",
              "In Indicus: WhatsApp and SMS connected under Chat & Messaging (Connect → Channels), the WhatsApp "
              "templates approved by Meta, the SMS sender ID and templates registered on DLT in the department's "
              "name, and an API key with the Campaign operator role (it holds message:send). The Indicus address "
              "and workspace are taken from the Indicus connection above."),
    Connector("helpline", "Helpline bot (Indicus Chat & Messaging)", "IndicusAI",
              "Lets the Indicus Chat & Messaging bot answer owners and citizens on WhatsApp and chat: their "
              "warnings and challans, and what happened to a report. It sees no owner names, addresses or numbers.",
              ("off", "live"), "off", (), None,
              "In Indicus: Chat & Messaging → Connect a system → Traffic department, with this application's "
              "helpline address and the key made here."),
    Connector("maps", "Map server (state's own)", "State IT department / NIC",
              "Draws the small map of the place on each challan and case. Only the state's own server is used, "
              "so case locations never go to Google or another outside map service.",
              ("off", "live"), "off",
              (Field("tile_url", "Tile address or .mbtiles file",
                     "https://maps.example.gov.in/{z}/{x}/{y}.png, or /data/jharkhand.mbtiles on this server"),
               Field("attribution", "Map credit", "e.g. © OpenStreetMap contributors")),
              "API key (only if the server needs one)",
              "A tile server run by the state (OpenStreetMap data for Jharkhand, or Bhuvan / Survey of India "
              "tiles), or an .mbtiles file of the state copied to this server. Until then a plain grid is drawn."),
    Connector("indicus", "Indicus AI platform", "IndicusAI",
              "Agent work: wording notices in Hindi and English, summaries, and later voice calls in Indian languages.",
              ("off", "live"), "off",
              (Field("base_url", "Indicus address", "e.g. https://indicus-ai.com"), Field("workspace_id", "Workspace ID"),
               Field("notice_agent_id", "Notice agent ID"),
               Field("image_doc_type", "Image check document type", "traffic_frame (set up by Test)")),
              "API key", "An Indicus workspace and API key. For the AI second look, Indicus's document engine "
                         "set to a model that reads images, with keeping files switched off. "
                         "Officers never sign in to Indicus."),
]}

FEATURES: dict[str, tuple[str, str, bool]] = {
    "two_step_sign_in": ("Two-step sign-in for every officer",
                         "A code from an authenticator app after the password. Officers without it are asked to "
                         "set it up before they can work. Switch on before real officers use the system.", False),
    "citizen_reports": ("Citizen reports", "The public page where people send photos and videos. Warnings only.", True),
    "patrol_plan": ("Random patrol plan", "Daily random posting of mobile cameras for supervisors.", True),
    "indicus_notices": ("Notices worded by Indicus",
                        "Indicus writes owner messages; without it the standard wording is used.", True),
    "photo_forensics": ("Forensic check of citizen photos",
                        "Indicus Forensic AI looks for signs a photo was edited or AI-made, before an officer acts. "
                        "No AI model is used, so it costs no model budget.", True),
    "ai_image_check": ("AI second look at each case",
                       "Indicus looks at the blurred, cropped frame: helmets, riders, plate. Advice to the officer "
                       "only. Helmet candidates it clears never reach the queue.", True),
}


async def get(db: AsyncSession, key: str) -> Integration:
    row = await db.get(Integration, key)
    if row is None:
        c = CONNECTORS[key]
        row = Integration(key=key, mode=c.default_mode, config={})
        # Phase 0 keeps Indicus details in the environment too; they count until set here.
        if key == "indicus" and settings.indicus_base_url:
            row.mode = "live"
            row.config = {"base_url": settings.indicus_base_url, "workspace_id": settings.indicus_workspace_id,
                          "notice_agent_id": settings.indicus_notice_agent_id}
            row.secret_encrypted = crypto.encrypt_json({"secret": settings.indicus_api_key})
    return row


def secret(row: Integration) -> str:
    return crypto.decrypt_json(row.secret_encrypted)["secret"] if row.secret_encrypted else ""


def view(row: Integration) -> dict[str, Any]:
    c = CONNECTORS[row.key]
    return {"key": c.key, "name": c.name, "owner": c.owner, "purpose": c.purpose, "modes": list(c.modes),
            "mode": row.mode, "fields": [{"key": f.key, "label": f.label, "hint": f.hint} for f in c.fields],
            "config": {f.key: row.config.get(f.key, "") for f in c.fields}, "secret_label": c.secret_label,
            # Never the secret itself, not even masked: only whether one is set.
            "secret_set": bool(row.secret_encrypted), "needs": c.needs, "accepts_file": c.accepts_file,
            "last_test_at": row.last_test_at.isoformat() if row.last_test_at else None,
            "last_test_ok": row.last_test_ok, "last_test_message": row.last_test_message}


async def save(db: AsyncSession, actor: Officer, key: str, *, mode: str, config: dict[str, str],
               secret_value: str | None) -> Integration:
    c = CONNECTORS[key]
    if mode not in c.modes:
        raise ValueError("That mode is not available for this connection.")
    row = await get(db, key)
    allowed = {f.key for f in c.fields}
    row.mode = mode
    row.config = {k: str(v).strip()[:300] for k, v in config.items() if k in allowed}
    if key == "indicus":
        import re

        ws_id = row.config.get("workspace_id", "")
        if ws_id and not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", ws_id.lower()):
            raise ValueError("The workspace ID should look like 9c4bf380-9ae0-4456-b7ac-4a188a6849ed (36 characters).")
        if not re.fullmatch(r"[a-z0-9_]{1,40}", row.config.get("image_doc_type") or "traffic_frame"):
            raise ValueError("The image check type is a short name like traffic_frame (small letters, digits, _).")
    if key == "maps" and mode == "live":
        from app.services import challan_map

        challan_map.check_source(row.config.get("tile_url", ""))  # MapSourceError is a ValueError
    if secret_value and key in ("indicus", "messages"):
        import re

        secret_value = secret_value.strip()
        if not re.fullmatch(r"[a-z]+_[0-9a-f]{8}\.[A-Za-z0-9_-]{20,}", secret_value):
            raise ValueError("That is not an Indicus API key (they look like agp_1a2b3c4d.xxxx). "
                             "If the browser filled this box in by itself, clear it and paste the key.")
    if key == "helpline":
        secret_value = None  # made by "Make a key", never typed
        if mode == "live" and not row.secret_encrypted:
            raise ValueError("Make a key first.")
    if secret_value:
        row.secret_encrypted = crypto.encrypt_json({"secret": secret_value})
    row.updated_by_id = actor.id
    db.add(row)
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="integration.updated",
                       record_type="integration", record_id=key,
                       detail={"mode": mode, "fields": sorted(row.config), "secret_changed": bool(secret_value),
                               "officer": actor.full_name})
    await db.commit()
    return row


async def test(db: AsyncSession, actor: Officer, key: str) -> Integration:
    row = await get(db, key)
    c = CONNECTORS[key]
    ok, msg = False, ""
    if row.mode in ("off",):
        ok, msg = False, "Switched off."
    elif row.mode == "sample":
        ok, msg = True, "Using the built-in sample records. No real data."
    elif row.mode == "file":
        ok, msg = True, "Load a file below. No live connection is used."
    elif key == "maps":
        from app.models import Camera
        from app.services import challan_map  # the map around one surveyed camera

        url = row.config.get("tile_url", "")
        cam = (await db.execute(select(Camera).where(Camera.surveyed_at.is_not(None)).limit(1))).scalar_one_or_none()
        at = {"lat": cam.lat, "lon": cam.lon} if cam else {"lat": 23.3441, "lon": 85.3096}
        try:
            challan_map.check_source(url)
            png, note = await challan_map.picture({**at, "accuracy_m": 0}, url, secret(row))
            ok, msg = note.startswith("Map:"), (f"Map squares received. {note}" if note.startswith("Map:") else note)
        except challan_map.MapSourceError as e:
            ok, msg = False, str(e)
    elif key == "indicus":
        url = row.config.get("base_url", "").rstrip("/")
        if not url or not row.secret_encrypted:
            ok, msg = False, "Enter the address and API key."
        else:
            try:
                async with httpx.AsyncClient(timeout=8) as http:
                    r = await http.get(f"{url}/health")
                ok, msg = r.status_code == 200, f"Indicus answered {r.status_code}."
                if ok and await feature_on(db, "photo_forensics"):
                    async with httpx.AsyncClient(timeout=8, headers={
                            "Authorization": f"Bearer {secret(row)}",
                            "X-Workspace-Id": row.config.get("workspace_id", "")}) as http:
                        f = await http.get(f"{url}{settings.indicus_api_prefix}/forensics/detectors")
                    if f.status_code != 200:
                        why = f.text[:160].replace("\n", " ")
                        ok, msg = False, (f"Indicus answered, but Forensic AI is not open to this key ({f.status_code}: {why}). "
                                          "Turn on Forensic AI for the workspace, or switch the forensic check off.")
                if ok and await feature_on(db, "ai_image_check"):
                    from app.services import image_check  # no model is called: this only defines the type

                    key = image_check.doc_type(row)
                    try:
                        client = image_check._client(row)
                        if await client.doc_type_exists(key):
                            msg += f" Image check type '{key}' is there."
                        else:
                            await image_check.set_up(row, client)
                            msg += f" Image check type '{key}' is set up."
                    except httpx.HTTPStatusError as e:
                        ok = False
                        msg = (f"Indicus answered, but the image check type '{key}' is missing and this key may not "
                               "create it. Run the setup snippet (uv run python -m scripts.indicus_setup) in Indicus "
                               "as an admin." if e.response.status_code == 403 else
                               f"Indicus answered, but the image check type could not be checked ({e.response.status_code}).")
                    except Exception as e:  # noqa: BLE001
                        ok, msg = False, f"Indicus answered, but the image check type could not be set up ({type(e).__name__})."
            except httpx.HTTPError as e:
                ok, msg = False, f"Could not reach Indicus ({type(e).__name__})."
    elif key == "messages":
        base = await get(db, "indicus")
        url = (base.config.get("base_url") or "").rstrip("/")
        if not url or not row.secret_encrypted:
            ok, msg = False, "Set up the Indicus connection above, and enter an Indicus key that may send messages."
        else:
            try:
                async with httpx.AsyncClient(timeout=8, headers={
                        "Authorization": f"Bearer {secret(row)}",
                        "X-Workspace-Id": base.config.get("workspace_id", "")}) as http:
                    # Reads the message log under a reference nobody uses: sends nothing.
                    r = await http.get(f"{url}{settings.indicus_api_prefix}/channels/sent",
                                       params={"ref": "harsadak:connection-test"})
                if r.status_code == 200:
                    ok, msg = True, ("Indicus accepts this key for messages. Nothing was sent. Check that WhatsApp "
                                     "and SMS are connected in Indicus (Connect → Channels).")
                elif r.status_code == 403:
                    ok, msg = False, "Indicus answered, but this key may not send messages: give it the Campaign operator role."
                elif r.status_code == 404:
                    ok, msg = False, "This Indicus does not have the messages API yet (POST /channels/send). Update Indicus."
                else:
                    ok, msg = False, f"Indicus answered {r.status_code}."
            except httpx.HTTPError as e:
                ok, msg = False, f"Could not reach Indicus ({type(e).__name__})."
    elif key == "helpline":
        ok = bool(row.secret_encrypted)
        msg = ("A key is set. Give Indicus this application's helpline address and the key (Chat & Messaging → "
               "Connect a system → Traffic department)." if ok else "Make a key first.")
    else:
        # No government API is called until the state has the agreement and the
        # client for it has been built and tested against NIC's sandbox.
        ok, msg = False, f"Live connection not available yet. Needed first: {c.needs}"
    row.last_test_at, row.last_test_ok, row.last_test_message = datetime.now(UTC), ok, msg[:300]
    db.add(row)
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="integration.tested",
                       record_type="integration", record_id=key, detail={"ok": ok, "officer": actor.full_name})
    await db.commit()
    return row


async def feature_on(db: AsyncSession, key: str) -> bool:
    row = await db.get(FeatureSetting, key)
    return FEATURES[key][2] if row is None else row.enabled


async def set_feature(db: AsyncSession, actor: Officer, key: str, enabled: bool) -> None:
    if key not in FEATURES:
        raise ValueError("Unknown module.")
    if key == "two_step_sign_in" and enabled and not actor.totp_enabled:
        raise ValueError("Set up your own two-step sign-in first (Your account), so you are not locked out.")
    row = await db.get(FeatureSetting, key) or FeatureSetting(key=key, enabled=enabled)
    row.enabled, row.updated_by_id = enabled, actor.id
    db.add(row)
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="feature.updated",
                       record_type="feature", record_id=key, detail={"enabled": enabled, "officer": actor.full_name})
    await db.commit()
