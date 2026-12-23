"""When each frame was taken, and how far the clock that stamped it was from
Indian Standard Time, for the challan and the Section 63 certificate.

The camera software checks its computer's clock against a time server (by default
NIC's samay1/samay2, which follow NPL's national time) and sends with every frame:
  {"source": "receiver" | "camera_file" | "camera_name", "ntp_server", "offset_ms",
   "checked_at", "note"}
"receiver": the time the frame reached our computer (live streams).
"camera_file": the camera's own clock, from the file it wrote (memory card copies).
"camera_checked": the camera's own clock, corrected by a time code it filmed from the duty
    phone (services/clock_code.py); offset_ms is the correction applied.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.models import Case

GOOD_MS = 2_000          # within 2 s of standard time: stated as checked
BAD_MS = 30_000          # more than 30 s off: the time cannot be stated; no challan
MAX_CHECK_AGE_S = 6 * 3600
#: A camera checked by time code at the start of a shift: its files that day.
MAX_CODE_CHECK_AGE_S = 16 * 3600
#: How close a filmed time code gets the camera's clock: the phone shows a new code
#: about twice a second, and a camera samples it at its frame rate.
CODE_ACCURACY_MS = 1_000


def assess(clock: dict[str, Any] | None, observed_at: datetime) -> dict[str, Any]:
    if not clock:
        return {"status": "unknown", "problem": "The camera software did not say how its clock was kept."}
    off = clock.get("offset_ms")
    out = {k: clock.get(k) for k in ("source", "ntp_server", "offset_ms", "checked_at", "note", "method")}
    if clock.get("source") == "phone_checked":
        # The reporter's phone, checked against the server just before recording; the
        # time was corrected by the measured offset when the report arrived.
        return {**out, "status": "ok"}
    if clock.get("source") == "camera_checked":
        try:
            age = abs((observed_at - datetime.fromisoformat(str(clock.get("checked_at")))).total_seconds())
        except (TypeError, ValueError):
            age = None
        if age is None or age > MAX_CODE_CHECK_AGE_S:
            return {**out, "status": "unknown", "problem": "The camera's clock was checked more than 16 hours from the frame."}
        return {**out, "status": "ok"}
    if not isinstance(off, (int, float)):
        return {**out, "status": "unknown", "problem": "The clock was not checked against a time server."}
    if clock.get("source") in ("camera_file", "camera_name"):
        # Our check measures the computer that received the file, not the camera that stamped it.
        return {**out, "status": "unknown",
                "problem": "The time is from the camera's own clock, which was not checked against a time server."}
    if abs(off) > BAD_MS:
        return {**out, "status": "bad", "problem": f"The clock was {abs(off) / 1000:.0f} s away from standard time."}
    try:
        age = abs((observed_at - datetime.fromisoformat(str(clock.get("checked_at")))).total_seconds())
    except (TypeError, ValueError):
        age = None
    if age is None or age > MAX_CHECK_AGE_S:
        return {**out, "status": "unknown", "problem": "The clock check is more than 6 hours from the frame."}
    if abs(off) > GOOD_MS:
        return {**out, "status": "drift", "problem": f"The clock was {abs(off) / 1000:.1f} s off standard time."}
    return {**out, "status": "ok"}


def of_case(case: Case) -> dict[str, Any]:
    """The weakest frame decides: one bad clock makes the time uncertain."""
    rank = {"ok": 0, "drift": 1, "unknown": 2, "bad": 3}
    worst = None
    for d in case.detections:
        a = assess(d.clock, d.observed_at)
        if worst is None or rank[a["status"]] > rank[worst["status"]]:
            worst = a
    return worst or {"status": "unknown", "problem": "No frames."}


def text(a: dict[str, Any]) -> str:
    if a.get("source") == "phone_checked":
        off = a.get("offset_ms") or 0
        return (f"From the reporter's phone, whose clock was checked against this system's server just before "
                f"recording and corrected by {abs(off) / 1000:.1f} s; accurate to about 2 s")
    if a.get("source") == "camera_checked" and a["status"] == "ok":
        off = a.get("offset_ms") or 0
        return (f"From the camera's own clock, corrected by {abs(off) / 1000:.1f} s ({'it was ahead' if off > 0 else 'it was behind'}) "
                f"using the signed time code it filmed from the duty phone at {a.get('checked_at')}; "
                f"accurate to about {CODE_ACCURACY_MS / 1000:.0f} s")
    src = {"receiver": "time the frame reached the receiving computer",
           "camera_file": "camera's own clock (recording file)",
           "camera_name": "camera's own clock (file name)"}.get(a.get("source") or "", "camera software")
    if a["status"] in ("ok", "drift"):
        return (f"From the {src}; that clock was checked against {a.get('ntp_server') or 'a time server'} "
                f"and was {abs(a['offset_ms']):.0f} ms {'ahead' if a['offset_ms'] > 0 else 'behind'}")
    return f"From the {src}; not checked against a time server"
