"""Where a violation happened, recorded so it stands up in court.

Every evidence frame carries its own location, frozen when the frame arrives: a
camera moved or re-surveyed later never changes an old case.

* Fixed devices (pole cameras, city CCTV, toll): the camera's surveyed position,
  taken by an officer standing at it, with the accuracy and who surveyed it.
  A camera that was never surveyed gives no location.
* Mobile devices (police vehicles, buses, body cameras, drones): the device's own
  GPS for that frame. It must be within MAX_GAP_S of the frame's time and accurate
  to MAX_ACCURACY_M, or the frame has no usable location.

A case can only be approved when at least one of its frames has a usable location
(cases.decide). A case without one is "location uncertain": it can be rejected or
sent back for more evidence, never turned into a challan.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from app.models import Camera, Case

MOBILE = {"vehicle", "bodycam", "drone"}
MAX_ACCURACY_M = 30.0
MAX_GAP_S = 3.0
SURVEY_ACCURACY_M = 5.0  # what a phone or hand GPS gives standing at the pole; stated on the challan


class LocationError(ValueError):
    pass


def valid_point(lat: Any, lon: Any) -> bool:
    return (isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and not isinstance(lat, bool)
            and -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)
            and math.isfinite(lat) and math.isfinite(lon))


def for_frame(camera: Camera, observed_at: datetime, gps: dict[str, Any] | None) -> dict[str, Any]:
    """The location to freeze on one evidence frame, with `ok` and, if not, why."""
    if camera.kind in MOBILE:
        if not gps or not valid_point(gps.get("lat"), gps.get("lon")):
            return {"ok": False, "problem": "The mobile camera sent no GPS position for this frame."}
        acc = gps.get("accuracy_m")
        at = gps.get("at")
        out = {"lat": round(float(gps["lat"]), 6), "lon": round(float(gps["lon"]), 6),
               "accuracy_m": round(float(acc), 1) if isinstance(acc, (int, float)) else None,
               "source": "device_gps", "device": camera.id, "gps_at": at,
               "speed_kmh": gps.get("speed_kmh"), "heading_deg": gps.get("heading_deg")}
        if out["accuracy_m"] is None or out["accuracy_m"] > MAX_ACCURACY_M:
            return {**out, "ok": False,
                    "problem": f"GPS accuracy was worse than {MAX_ACCURACY_M:.0f} m (or not given)."}
        try:
            gap = abs((datetime.fromisoformat(str(at)) - observed_at).total_seconds())
        except (TypeError, ValueError):
            return {**out, "ok": False, "problem": "The GPS reading has no valid time."}
        if gap > MAX_GAP_S:
            return {**out, "ok": False, "problem": f"The GPS reading is {gap:.0f} s away from the frame's time."}
        return {**out, "ok": True}
    if camera.surveyed_at is None or not valid_point(camera.lat, camera.lon):
        return {"ok": False, "problem": "This camera's position has not been surveyed."}
    return {"ok": True, "lat": camera.lat, "lon": camera.lon,
            "accuracy_m": camera.location_accuracy_m or SURVEY_ACCURACY_M, "source": "camera_survey",
            "device": camera.id, "surveyed_at": camera.surveyed_at.isoformat(), "heading_deg": camera.heading_deg,
            "road": camera.road}


def of_case(case: Case) -> dict[str, Any]:
    """The case's location: the most accurate usable frame, or why there is none."""
    usable = [d.location for d in case.detections if d.location and d.location.get("ok")]
    if usable:
        best = min(usable, key=lambda x: x.get("accuracy_m") or 999)
        return {"status": "ok", **best}
    problems = sorted({(d.location or {}).get("problem", "No location was recorded for this frame.")
                       for d in case.detections})
    return {"status": "uncertain", "problems": problems}


def text(loc: dict[str, Any]) -> str:
    """For the challan: '23.364120 N, 85.326010 E (±8 m)'."""
    lat, lon = loc["lat"], loc["lon"]
    acc = f" (±{loc['accuracy_m']:.0f} m)" if loc.get("accuracy_m") else ""
    return f"{abs(lat):.6f} {'N' if lat >= 0 else 'S'}, {abs(lon):.6f} {'E' if lon >= 0 else 'W'}{acc}"
