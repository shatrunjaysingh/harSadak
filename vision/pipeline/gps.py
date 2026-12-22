"""GPS for mobile cameras: the position at the moment of each evidence frame.

A patrol-vehicle or body camera records video and, beside it, a GPS log. Load the
log with --gps; each frame then gets the reading nearest its time, interpolated
between the two readings around it when both are within MAX_SPAN_S. A frame with no
reading close enough gets none, and the backend will not let its case become a
challan.

Formats:
  CSV  with a header: time (ISO 8601 with offset), lat, lon, accuracy_m, and
       optionally speed_kmh, heading_deg. Most Android "GPS logger" apps export this.
  GPX  <trkpt lat lon><time/> (accuracy from <hdop> x 5 m when present; else unknown).
"""

from __future__ import annotations

import bisect
import csv
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

MAX_SPAN_S = 2.0


@dataclass
class Fix:
    at: datetime
    lat: float
    lon: float
    accuracy_m: float | None
    speed_kmh: float | None = None
    heading_deg: float | None = None


def _num(v: str | None) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


class GpsTrack:
    def __init__(self, fixes: list[Fix]) -> None:
        self.fixes = sorted((f for f in fixes if f.at.tzinfo is not None), key=lambda f: f.at)
        self.times = [f.at.timestamp() for f in self.fixes]

    @staticmethod
    def load(path: Path) -> GpsTrack:
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix.lower() == ".gpx" or text.lstrip().startswith("<"):
            fixes = []
            for m in re.finditer(r"<trkpt[^>]*lat=\"([-\d.]+)\"[^>]*lon=\"([-\d.]+)\"[^>]*>(.*?)</trkpt>", text, re.DOTALL):
                t = re.search(r"<time>([^<]+)</time>", m.group(3))
                hdop = re.search(r"<hdop>([^<]+)</hdop>", m.group(3))
                if t:
                    fixes.append(Fix(datetime.fromisoformat(t.group(1).replace("Z", "+00:00")), float(m.group(1)),
                                     float(m.group(2)), float(hdop.group(1)) * 5 if hdop else None))
            return GpsTrack(fixes)
        rows = csv.DictReader(text.splitlines())
        return GpsTrack([Fix(datetime.fromisoformat(r["time"].replace("Z", "+00:00")), float(r["lat"]), float(r["lon"]),
                             _num(r.get("accuracy_m")), _num(r.get("speed_kmh")), _num(r.get("heading_deg")))
                         for r in rows if r.get("time") and r.get("lat") and r.get("lon")])

    def at(self, when: datetime) -> dict | None:
        """The reading for this moment, as the backend expects it, or None."""
        if not self.fixes:
            return None
        t = when.timestamp()
        i = bisect.bisect_left(self.times, t)
        before = self.fixes[i - 1] if i > 0 else None
        after = self.fixes[i] if i < len(self.fixes) else None
        if before and after and after.at.timestamp() - before.at.timestamp() <= MAX_SPAN_S * 2:
            span = after.at.timestamp() - before.at.timestamp()
            k = 0.0 if span == 0 else (t - before.at.timestamp()) / span
            accs = [a for a in (before.accuracy_m, after.accuracy_m) if a is not None]
            return {"lat": round(before.lat + (after.lat - before.lat) * k, 6),
                    "lon": round(before.lon + (after.lon - before.lon) * k, 6),
                    "accuracy_m": max(accs) if len(accs) == 2 else None, "at": when.isoformat(),
                    "speed_kmh": before.speed_kmh, "heading_deg": before.heading_deg, "interpolated": True}
        near = min((f for f in (before, after) if f), key=lambda f: abs(f.at.timestamp() - t))
        if abs(near.at.timestamp() - t) > MAX_SPAN_S:
            return None
        return {"lat": near.lat, "lon": near.lon, "accuracy_m": near.accuracy_m, "at": near.at.isoformat(),
                "speed_kmh": near.speed_kmh, "heading_deg": near.heading_deg}
