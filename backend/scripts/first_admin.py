"""Creates the state's first administrator on a new installation, and its state area.

    sudo -u traffic --preserve-env .venv/bin/python -m scripts.first_admin \
        --state JH --state-name Jharkhand --username admin.jh --name "..." --designation "..." --badge "..."

The password is typed twice at the terminal (never on the command line, never in a
file). The account must change it and turn on two-step sign-in at first sign-in. Every
other officer, area and camera is then created from the app, by this administrator.
Refuses to run if any administrator exists already.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select

from app.core import audit
from app.core.security import hash_password
from app.db import SessionLocal
from app.models import Jurisdiction, Officer


async def main(a: argparse.Namespace, password: str) -> None:
    async with SessionLocal() as db:
        if (await db.execute(select(Officer).where(Officer.role == "state_admin"))).first():
            sys.exit("An administrator exists already: create further accounts from the app.")
        if await db.get(Jurisdiction, a.state) is None:
            db.add(Jurisdiction(path=a.state, name=a.state_name, level="state"))
        o = Officer(username=a.username, full_name=a.name, designation=a.designation, badge_no=a.badge, role="state_admin",
                    jurisdiction_path=a.state, password_hash=hash_password(password), must_change_password=True)
        db.add(o)
        await db.flush()
        await audit.record(db, actor_type="system", actor_id="first_admin script", action="officer.created",
                           record_type="officer", record_id=str(o.id), detail={"role": "state_admin", "area": a.state})
        await db.commit()
    print(f"Created {a.username}, administrator for {a.state_name}. Sign in at the web app; you will be asked to "
          "change the password and turn on two-step sign-in.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", required=True, help="state area code, e.g. JH")
    ap.add_argument("--state-name", required=True)
    ap.add_argument("--username", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--designation", required=True)
    ap.add_argument("--badge", required=True)
    args = ap.parse_args()
    pw = getpass.getpass("Password (12+ characters): ")
    if len(pw) < 12 or pw != getpass.getpass("Again: "):
        sys.exit("Passwords too short or not the same.")
    asyncio.run(main(args, pw))
