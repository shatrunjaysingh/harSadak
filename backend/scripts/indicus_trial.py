"""First live run of Indicus: the AI second look on a few cases, and the Forensic AI
check on a few photos. Each second look is one model call on the state's Indicus
budget, so nothing is sent unless --yes is given, and never more than 20 cases.

    uv run python -m scripts.indicus_trial                       # the plan only; nothing is sent
    uv run python -m scripts.indicus_trial --cases 5 --yes       # five model calls
    uv run python -m scripts.indicus_trial --photo a.jpg --yes   # Forensic AI (no model call)

Cases already decided by an officer are chosen first, so the AI's answer can be
compared with the officer's. What leaves this system: one face-blurred frame cropped
to the vehicle, and the case number. No plate lookup, owner or officer data.
"""

from __future__ import annotations

import argparse
import asyncio
import mimetypes
import time
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db import SessionLocal
from app.models import Case
from app.services import image_check, integrations, photo_forensics

MAX_CASES = 20
APPROVED = {"approved", "challan_issued", "warning_issued"}


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cases", type=int, default=5, help=f"AI second looks to run (model calls), at most {MAX_CASES}")
    ap.add_argument("--area", default="", help="only cases in this area, e.g. JH/ESB")
    ap.add_argument("--photo", type=Path, action="append", default=[], help="a photo for the Forensic AI check")
    ap.add_argument("--yes", action="store_true", help="really send; without it only the plan is shown")
    a = ap.parse_args()
    n = max(0, min(a.cases, MAX_CASES))

    async with SessionLocal() as db:
        row = await integrations.get(db, "indicus")
        ok, _ = await image_check.available(db)
        host = urlparse(row.config.get("base_url", "")).hostname or "not set"
        print(f"Indicus: {row.mode}, {host}, workspace {row.config.get('workspace_id') or 'not set'}, "
              f"key {'set' if row.secret_encrypted else 'not set'}; AI second look {'on' if ok else 'NOT AVAILABLE'}")
        if not ok:
            print("Set it in Administration -> Government connections -> Indicus (mode live, address, workspace, key) "
                  "and keep the 'AI second look' module on. Nothing was sent.")
            return
        q = (select(Case).options(selectinload(Case.detections), selectinload(Case.decisions))
             .where(Case.ai_check.is_(None) | (Case.ai_check["status"].as_string() != "done")))
        if a.area:
            q = q.where(Case.jurisdiction_path.startswith(a.area))
        cases = list((await db.execute(q)).scalars())
        cases.sort(key=lambda c: (not c.decisions, c.observed_at))
        chosen = cases[:n]
        print(f"\nPlan: {len(chosen)} AI second look(s) = {len(chosen)} model call(s); "
              f"{len(a.photo)} Forensic AI check(s) (no model).")
        for c in chosen:
            d = c.decisions[-1].decision if c.decisions else "not decided"
            print(f"  {c.number}  {c.violation:14s} {c.status:16s} officer: {d}")
        if not a.yes:
            print("\nNothing was sent. Add --yes to run this plan.")
            return

        agree = disagree = 0
        for c in chosen:
            t = time.monotonic()
            c2 = await image_check.check(db, c.id)
            r = (c2.ai_check or {}) if c2 else {}
            took = time.monotonic() - t
            line = f"  {c.number}  {r.get('status', '?'):8s} {r.get('outcome', '-'):7s} model {r.get('model') or '-'}  {took:.1f}s"
            if r.get("answer"):
                line += f"  riders {r['answer'].get('riders')}, no helmet {r['answer'].get('riders_without_helmet')}"
            if r.get("error"):
                line += f"  error {r['error']}"
            if c.decisions and r.get("outcome") in ("yes", "no"):
                officer_yes = c.decisions[-1].decision == "approve" or c.status in APPROVED
                same = (r["outcome"] == "yes") == officer_yes
                agree, disagree = agree + same, disagree + (not same)
                line += "  agrees with the officer" if same else "  DISAGREES with the officer"
            print(line)
        if agree + disagree:
            print(f"\nAI and officer agreed on {agree} of {agree + disagree} decided cases.")

        for p in a.photo:
            client = image_check._client(row)
            t = time.monotonic()
            try:
                v = photo_forensics.verdict(await client.forensic_check(
                    p.name, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "image/jpeg"))
                print(f"  {p.name}: {v['level']} (score {v.get('score')}) {[f['title'] for f in v.get('found', [])]}"
                      f"  {time.monotonic() - t:.1f}s")
            except Exception as e:  # noqa: BLE001
                print(f"  {p.name}: failed ({type(e).__name__}: {e})")


if __name__ == "__main__":
    asyncio.run(main())
