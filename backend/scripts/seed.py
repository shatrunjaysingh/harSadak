"""Development data: areas, demo cameras and officer accounts.

All data here is invented. Passwords are generated on first run and written to
backend/.dev-credentials (git-ignored, readable by you only), never printed.

    uv run python -m scripts.seed
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
import secrets
from pathlib import Path

from sqlalchemy import select

from app.core.security import hash_password
from app.db import SessionLocal
from app.models import Camera, Jurisdiction, Officer, PatrolSite

CREDENTIALS = Path(__file__).resolve().parents[1] / ".dev-credentials"

AREAS = [
    ("JH", "Jharkhand", "state"),
    ("JH/RNC", "Ranchi district", "district"),
    ("JH/RNC/Z1", "Ranchi Zone 1 (city centre)", "zone"),
    ("JH/RNC/Z2", "Ranchi Zone 2 (Kanke Road)", "zone"),
    ("JH/ESB", "East Singhbhum (Jamshedpur)", "district"),
    ("JH/ESB/Z1", "Jamshedpur Zone 1 (Bistupur, Sakchi)", "zone"),
    ("JH/ESB/Z2", "Jamshedpur Zone 2 (Mango, Jugsalai)", "zone"),
    # Second phase. Until then a fair control area for measuring the first two.
    ("JH/DHN", "Dhanbad district", "district"),
    ("JH/DHN/Z1", "Dhanbad Zone 1", "zone"),
]

# Rough circles around each area's main places, so "use my location" works in the
# demo. Approximate: the state loads real police-station outlines (GeoJSON) under
# Administration -> Pilot and control areas.
GEO = {
    "JH/RNC": {"points": [[23.3441, 85.3096]], "radius_km": 30},
    "JH/RNC/Z1": {"points": [[23.3640, 85.3260], [23.3560, 85.3340]], "radius_km": 3},   # Main Road, Lalpur
    "JH/RNC/Z2": {"points": [[23.4040, 85.3210], [23.4300, 85.3150]], "radius_km": 3},   # Kanke Road
    "JH/ESB": {"points": [[22.8046, 86.2029]], "radius_km": 25},
    "JH/ESB/Z1": {"points": [[22.7970, 86.1830], [22.8060, 86.2030]], "radius_km": 2.5},  # Bistupur, Sakchi
    "JH/ESB/Z2": {"points": [[22.8340, 86.2150], [22.7760, 86.1780]], "radius_km": 2.5},  # Mango, Jugsalai
    "JH/DHN": {"points": [[23.7957, 86.4304]], "radius_km": 25},
    "JH/DHN/Z1": {"points": [[23.7957, 86.4304]], "radius_km": 4},
}

# Lanes are drawn on a 1920x1080 frame: traffic in the left half should move down the
# image (towards the camera), in the right half up (away). Adjust per real camera.
TWO_WAY = [
    {"polygon": [[0, 300], [960, 300], [960, 1080], [0, 1080]], "direction": [0, 1]},
    {"polygon": [[960, 300], [1920, 300], [1920, 1080], [960, 1080]], "direction": [0, -1]},
]

CAMERAS = [
    ("DEMO-RNC-Z1-01", "Demo roadside camera 1", "Ranchi Zone 1, demo location A", "JH/RNC/Z1"),
    ("DEMO-RNC-Z2-01", "Demo roadside camera 2", "Ranchi Zone 2, demo location B", "JH/RNC/Z2"),
    ("DEMO-DHN-Z1-01", "Demo roadside camera 3", "Dhanbad Zone 1, demo location C", "JH/DHN/Z1"),
    ("DEMO-ESB-Z1-01", "Demo roadside camera 4", "Jamshedpur Zone 1, demo location D", "JH/ESB/Z1"),
    ("DEMO-ESB-Z2-01", "Demo roadside camera 5", "Jamshedpur Zone 2, demo location E", "JH/ESB/Z2"),
]

# Demo survey positions (lat, lon, road, facing). Invented: a real camera is surveyed
# by an officer standing at it, in Administration -> Cameras.
SURVEY = {
    "DEMO-RNC-Z1-01": (23.36412, 85.32601, "Main Road (demo)", 180),
    "DEMO-RNC-Z2-01": (23.40391, 85.32085, "Kanke Road (demo)", 0),
    "DEMO-DHN-Z1-01": (23.79571, 86.43042, "Bank More road (demo)", 90),
    "DEMO-ESB-Z1-01": (22.79702, 86.18301, "Bistupur main road (demo)", 270),
    "DEMO-ESB-Z2-01": (22.83398, 86.21502, "Mango bridge road (demo)", 200),
}
# A demo patrol vehicle camera: no fixed position, GPS on every frame.
MOBILE = ("DEMO-ESB-MU-01", "Demo patrol vehicle camera", "Jamshedpur Zone 1, mobile unit", "JH/ESB/Z1")

# Invented demo sites. Real ones come from the traffic police and IRAD black spots.
SITES = [
    ("Demo site: market junction", "JH/RNC/Z1", 3.0, "Many two-wheelers, crashes in the evening"),
    ("Demo site: college gate", "JH/RNC/Z1", 2.0, "Triple riding reported"),
    ("Demo site: railway overbridge", "JH/RNC/Z1", 1.5, "Wrong-side riding on the slip road"),
    ("Demo site: bypass entry", "JH/RNC/Z2", 3.0, "Black spot: high speed, no helmets"),
    ("Demo site: bus stand", "JH/RNC/Z2", 1.0, ""),
    ("Demo site: hospital road", "JH/RNC/Z2", 1.5, ""),
    ("Demo site: coal road crossing", "JH/DHN/Z1", 3.0, "Heavy vehicles and two-wheelers mixed"),
    ("Demo site: main road crossing", "JH/ESB/Z1", 3.0, "Office and college traffic, many two-wheelers"),
    ("Demo site: market roundabout", "JH/ESB/Z1", 2.0, "Triple riding in the evening"),
    ("Demo site: river bridge", "JH/ESB/Z2", 3.0, "High speed, no helmets"),
    ("Demo site: highway service road", "JH/ESB/Z2", 2.0, "Wrong-side riding"),
]

OFFICERS = [
    ("reviewer.rnc1", "Demo Reviewer One", "Sub-Inspector (Traffic)", "DEMO-101", "reviewer", "JH/RNC/Z1"),
    ("reviewer.rnc2", "Demo Reviewer Two", "Sub-Inspector (Traffic)", "DEMO-102", "reviewer", "JH/RNC/Z2"),
    ("supervisor.rnc", "Demo Supervisor", "DSP (Traffic), Ranchi", "DEMO-201", "supervisor", "JH/RNC"),
    ("reviewer.dhn1", "Demo Reviewer Three", "Sub-Inspector (Traffic)", "DEMO-103", "reviewer", "JH/DHN/Z1"),
    ("supervisor.dhn", "Demo Supervisor Dhanbad", "DSP (Traffic), Dhanbad", "DEMO-202", "supervisor", "JH/DHN"),
    ("admin.state", "Demo State Admin", "Transport Department", "DEMO-301", "state_admin", "JH"),
    ("admin.rnc", "Demo District Admin", "Traffic Police, Ranchi", "DEMO-302", "admin", "JH/RNC"),
    ("reviewer.rnc1b", "Demo Reviewer Four", "Sub-Inspector (Traffic)", "DEMO-104", "reviewer", "JH/RNC/Z1"),
    ("auditor.state", "Demo Auditor", "Accountant General's office", "DEMO-401", "auditor", "JH"),
    ("reviewer.esb1", "Demo Reviewer Five", "Sub-Inspector (Traffic)", "DEMO-105", "reviewer", "JH/ESB/Z1"),
    ("reviewer.esb2", "Demo Reviewer Six", "Sub-Inspector (Traffic)", "DEMO-106", "reviewer", "JH/ESB/Z2"),
    ("supervisor.esb", "Demo Supervisor Jamshedpur", "DSP (Traffic), Jamshedpur", "DEMO-203", "supervisor", "JH/ESB"),
    ("admin.esb", "Demo District Admin Jamshedpur", "Traffic Police, Jamshedpur", "DEMO-303", "admin", "JH/ESB"),
]


async def main() -> None:
    created: list[tuple[str, str]] = []
    async with SessionLocal() as db:
        for path, name, level in AREAS:
            j = await db.get(Jurisdiction, path)
            if j is None:
                j = Jurisdiction(path=path, name=name, level=level)
                db.add(j)
            if j.geo is None and path in GEO:
                j.geo = {**GEO[path], "approximate": True}
        for cid, name, place, path in CAMERAS:
            cam = await db.get(Camera, cid)
            if cam is None:
                cam = Camera(id=cid, name=name, place=place, jurisdiction_path=path, kind="demo", lanes=TWO_WAY)
                db.add(cam)
            if cam.surveyed_at is None and cid in SURVEY:
                cam.lat, cam.lon, cam.road, cam.heading_deg = SURVEY[cid]
                cam.location_accuracy_m, cam.surveyed_at = 5.0, datetime.now(UTC)
                cam.location_note = "Demo position, not surveyed on the ground"
        if await db.get(Camera, MOBILE[0]) is None:
            db.add(Camera(id=MOBILE[0], name=MOBILE[1], place=MOBILE[2], jurisdiction_path=MOBILE[3], kind="vehicle",
                          lanes=[]))
        await db.flush()
        # Demo frames recorded before the location register: give them their camera's demo position.
        from app.models import Detection
        from app.services import location
        for det in (await db.execute(select(Detection).where(Detection.location.is_(None)))).scalars():
            cam = await db.get(Camera, det.camera_id)
            det.location = {**location.for_frame(cam, det.observed_at, None), "backfilled": True}
        have = set((await db.execute(select(PatrolSite.name))).scalars())
        for name, path, weight, note in SITES:
            if name not in have:
                db.add(PatrolSite(name=name, jurisdiction_path=path, weight=weight, note=note))
        for username, full, desig, badge, role, path in OFFICERS:
            exists = (await db.execute(select(Officer).where(Officer.username == username))).scalar_one_or_none()
            if exists is None:
                pw = secrets.token_urlsafe(12)
                db.add(Officer(username=username, full_name=full, designation=desig, badge_no=badge, role=role,
                               jurisdiction_path=path, password_hash=hash_password(pw)))
                created.append((username, pw))
        await db.commit()
    if created:
        with CREDENTIALS.open("a") as f:
            os.chmod(CREDENTIALS, 0o600)
            for u, p in created:
                f.write(f"{u}\t{p}\n")
    print(f"Seeded. {len(created)} new accounts; passwords are in {CREDENTIALS.name} (git-ignored).")


if __name__ == "__main__":
    asyncio.run(main())
