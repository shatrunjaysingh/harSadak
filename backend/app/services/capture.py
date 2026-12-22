"""Recordings made inside the app (citizen report page, field staff): what the phone
says about when and where, checked as far as a server can check it.

What the app sends with the video:
    started_at, ended_at   the phone's own times (ISO)
    clock_offset_ms        the phone's clock against this server's, measured just before
                           recording (phone - server; positive: phone is ahead)
    gps                    [{t: seconds into the clip, lat, lon, accuracy_m}]
    marks                  [{t: seconds into the clip}] the moments the person tapped "mark"
    sha256                 the file's fingerprint, computed by the app when recording stopped

What this proves and what it does not: the fingerprint shows the file was not changed
between the app and the server; the clock check corrects the phone's time; the GPS says
where the phone was. A modified app could lie about all three, so a recording from a
phone is still a tip for a warning, never the basis of a challan.

The reporter's route is not kept: only the position at each marked moment.
"""

from __future__ import annotations

import hashlib
import math
from datetime import UTC, datetime, timedelta
from typing import Any

MAX_SECONDS = 180
MAX_MARKS = 5
GOOD_MS, BAD_MS = 2000, 30000


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


class CaptureError(ValueError):
    pass


def check(meta: dict[str, Any], data: bytes, area_geo: dict[str, Any] | None) -> dict[str, Any]:
    """Returns {summary (stored with the report), observed_at (corrected), mark_seconds}."""
    try:
        start = datetime.fromisoformat(str(meta["started_at"]))
        end = datetime.fromisoformat(str(meta["ended_at"]))
    except (KeyError, ValueError):
        raise CaptureError("The recording's times are missing.")
    if start.tzinfo is None or end.tzinfo is None:
        raise CaptureError("The recording's times have no time zone.")
    length = (end - start).total_seconds()
    if not 0 < length <= MAX_SECONDS + 5:
        raise CaptureError(f"Recordings can be up to {MAX_SECONDS // 60} minutes.")

    sealed = hashlib.sha256(data).hexdigest() == str(meta.get("sha256", "")).lower()

    offset = _num(meta.get("clock_offset_ms"))
    if offset is None:
        clock = {"status": "unknown", "text": "The phone's clock was not checked."}
        shift = timedelta(0)
    else:
        shift = timedelta(milliseconds=offset)
        status = "ok" if abs(offset) <= GOOD_MS else "corrected" if abs(offset) <= 24 * 3600 * 1000 else "bad"
        ahead = "ahead" if offset > 0 else "behind"
        clock = {"status": status, "offset_ms": round(offset),
                 "text": f"Phone clock checked against the server: {abs(offset) / 1000:.1f} s {ahead}"
                         + ("; times corrected." if status == "corrected" else ".")}
    true_start = start - shift
    if true_start > datetime.now(UTC) + timedelta(minutes=5):
        raise CaptureError("The recording's time is in the future.")

    marks = sorted({round(t, 2) for m in (meta.get("marks") or [])[:MAX_MARKS]
                    if (t := _num(m.get("t") if isinstance(m, dict) else m)) is not None and 0 <= t <= length})
    gps = [(t, la, lo, _num(g.get("accuracy_m"))) for g in (meta.get("gps") or [])[:2000] if isinstance(g, dict)
           and (t := _num(g.get("t"))) is not None and (la := _num(g.get("lat"))) is not None
           and (lo := _num(g.get("lon"))) is not None and -90 <= la <= 90 and -180 <= lo <= 180]

    def where(t: float) -> dict[str, Any] | None:
        near = [g for g in gps if abs(g[0] - t) <= 5]
        if not near:
            return None
        g = min(near, key=lambda g: (abs(g[0] - t), g[3] or 999))
        return {"lat": round(g[1], 6), "lon": round(g[2], 6), "accuracy_m": g[3], "gap_s": round(abs(g[0] - t), 1)}

    moments = [{"t": t, "at": (true_start + timedelta(seconds=t)).isoformat(timespec="seconds"), "where": where(t)}
               for t in (marks or [length / 2])]
    spot = next((m["where"] for m in moments if m["where"]), None)

    inside = "unknown"
    if spot and area_geo and area_geo.get("points"):
        d = min(_km((spot["lat"], spot["lon"]), tuple(p)) for p in area_geo["points"])
        inside = "yes" if d <= float(area_geo.get("radius_km", 5)) + (spot["accuracy_m"] or 0) / 1000 else "no"

    summary = {
        "in_app": True, "sealed": sealed, "seconds": round(length, 1), "clock": clock,
        "marked": bool(marks), "moments": moments,
        "gps": "yes" if spot else "none",
        "accuracy_m": spot["accuracy_m"] if spot else None,
        "in_chosen_area": inside,
        "note": "Recorded in the app: a tip for a warning, never a challan (a phone is not an approved device).",
    }
    return {"summary": summary, "observed_at": true_start + timedelta(seconds=moments[0]["t"]),
            "mark_seconds": [x for t in marks for x in (t - 0.6, t - 0.1)][:6] if marks else None}
