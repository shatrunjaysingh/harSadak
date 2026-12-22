"""The daily random plan for mobile cameras.

Random, but not guessable: the draw is seeded with a server secret plus the date and
area, so the same plan comes back all day for the officers who need it, and nobody
outside can work it out from public data. Higher-risk sites come up more often.
"""

from __future__ import annotations

import hashlib
import hmac
import random
from datetime import date

from app.config import settings
from app.models import PatrolSite

SHIFTS = [("Morning", "07:00-10:00"), ("Midday", "11:00-14:00"), ("Afternoon", "15:00-18:00"),
          ("Evening", "18:00-21:00"), ("Night", "21:00-23:30")]


def _rng(day: date, area: str) -> random.Random:
    seed = hmac.new(settings.session_secret.encode(), f"patrol:{day.isoformat()}:{area}".encode(),
                    hashlib.sha256).hexdigest()
    return random.Random(int(seed, 16))


def plan(sites: list[PatrolSite], day: date, area: str, teams: int) -> list[dict]:
    if not sites:
        return []
    out = []
    # Each team gets a shift; sites drawn by weight without repeats where possible.
    for t in range(teams):
        rng = _rng(day, f"{area}:{t}")
        shift = SHIFTS[rng.randrange(len(SHIFTS))]
        pool = [s for s in sites if s.id not in {o["site_id"] for o in out}] or sites
        site = rng.choices(pool, weights=[max(0.1, s.weight) for s in pool])[0]
        minutes = rng.choice([45, 60, 90])
        out.append({"team": t + 1, "shift": shift[0], "window": shift[1], "stay_minutes": minutes,
                    "site_id": site.id, "site": site.name, "area": site.jurisdiction_path, "note": site.note,
                    "lat": site.lat, "lon": site.lon})
    return out
