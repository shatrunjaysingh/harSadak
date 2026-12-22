"""Development data: areas, demo cameras and officer accounts.

All data here is invented. Passwords are generated on first run and written to
backend/.dev-credentials (git-ignored, readable by you only), never printed.

    uv run python -m scripts.seed
"""

from __future__ import annotations

import asyncio
import os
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
    ("JH/DHN", "Dhanbad district", "district"),
    ("JH/DHN/Z1", "Dhanbad Zone 1", "zone"),
]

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
]

# Invented demo sites. Real ones come from the traffic police and IRAD black spots.
SITES = [
    ("Demo site: market junction", "JH/RNC/Z1", 3.0, "Many two-wheelers, crashes in the evening"),
    ("Demo site: college gate", "JH/RNC/Z1", 2.0, "Triple riding reported"),
    ("Demo site: railway overbridge", "JH/RNC/Z1", 1.5, "Wrong-side riding on the slip road"),
    ("Demo site: bypass entry", "JH/RNC/Z2", 3.0, "Black spot: high speed, no helmets"),
    ("Demo site: bus stand", "JH/RNC/Z2", 1.0, ""),
    ("Demo site: hospital road", "JH/RNC/Z2", 1.5, ""),
    ("Demo site: coal road crossing", "JH/DHN/Z1", 3.0, "Heavy vehicles and two-wheelers mixed"),
]

OFFICERS = [
    ("reviewer.rnc1", "Demo Reviewer One", "Sub-Inspector (Traffic)", "DEMO-101", "reviewer", "JH/RNC/Z1"),
    ("reviewer.rnc2", "Demo Reviewer Two", "Sub-Inspector (Traffic)", "DEMO-102", "reviewer", "JH/RNC/Z2"),
    ("supervisor.rnc", "Demo Supervisor", "DSP (Traffic), Ranchi", "DEMO-201", "supervisor", "JH/RNC"),
    ("reviewer.dhn1", "Demo Reviewer Three", "Sub-Inspector (Traffic)", "DEMO-103", "reviewer", "JH/DHN/Z1"),
    ("admin.state", "Demo State Admin", "Transport Department", "DEMO-301", "state_admin", "JH"),
    ("admin.rnc", "Demo District Admin", "Traffic Police, Ranchi", "DEMO-302", "admin", "JH/RNC"),
    ("reviewer.rnc1b", "Demo Reviewer Four", "Sub-Inspector (Traffic)", "DEMO-104", "reviewer", "JH/RNC/Z1"),
    ("auditor.state", "Demo Auditor", "Accountant General's office", "DEMO-401", "auditor", "JH"),
]


async def main() -> None:
    created: list[tuple[str, str]] = []
    async with SessionLocal() as db:
        for path, name, level in AREAS:
            if await db.get(Jurisdiction, path) is None:
                db.add(Jurisdiction(path=path, name=name, level=level))
        for cid, name, place, path in CAMERAS:
            if await db.get(Camera, cid) is None:
                db.add(Camera(id=cid, name=name, place=place, jurisdiction_path=path, kind="demo", lanes=TWO_WAY))
        if not (await db.execute(select(PatrolSite).limit(1))).first():
            for name, path, weight, note in SITES:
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
