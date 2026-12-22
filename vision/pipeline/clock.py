"""How far this computer's clock is from Indian Standard Time.

Asks a time server by SNTP (RFC 4330) and records the offset with every frame, so
the challan and the Section 63 certificate can say how the time was kept. Default
servers: NIC's samay1/samay2, which follow the national time kept by CSIR-NPL.
Set NTP_SERVERS to the state data centre's own time server if it has one.

    uv run python -m pipeline.clock          # check now
"""

from __future__ import annotations

import os
import socket
import struct
import time
from datetime import UTC, datetime

NTP_EPOCH = 2_208_988_800  # seconds from 1900 to 1970
SERVERS = [s.strip() for s in os.environ.get("NTP_SERVERS", "samay1.nic.in,samay2.nic.in").split(",") if s.strip()]
RECHECK_S = 30 * 60


def _to_ntp(t: float) -> bytes:
    sec = int(t) + NTP_EPOCH
    return struct.pack("!II", sec, int((t % 1) * 2**32))


def _from_ntp(data: bytes) -> float:
    sec, frac = struct.unpack("!II", data)
    return sec - NTP_EPOCH + frac / 2**32


def query(server: str, timeout: float = 3.0) -> dict:
    """One SNTP exchange: {offset_ms, delay_ms, stratum}. Positive offset: this clock is behind."""
    packet = bytearray(48)
    packet[0] = 0x23  # leap 0, version 4, client
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        t1 = time.time()
        packet[40:48] = _to_ntp(t1)
        s.sendto(bytes(packet), (server, 123))
        data, _ = s.recvfrom(512)
        t4 = time.time()
    if len(data) < 48 or data[40:48] == bytes(8) or data[1] == 0:
        raise ValueError("no usable time in the reply")
    if data[24:32] != bytes(packet[40:48]):
        raise ValueError("the reply does not answer our request")
    t2, t3 = _from_ntp(data[32:40]), _from_ntp(data[40:48])
    offset = ((t2 - t1) + (t3 - t4)) / 2
    return {"offset_ms": round(offset * 1000, 1), "delay_ms": round(((t4 - t1) - (t3 - t2)) * 1000, 1), "stratum": data[1]}


class Clock:
    """Rechecks every 30 minutes; `stamp()` is what goes with each frame."""

    def __init__(self, source: str = "receiver", servers: list[str] | None = None):
        self.source, self.servers = source, servers or SERVERS
        self.last: dict | None = None
        self.error: str | None = None

    def check(self) -> dict | None:
        best = None
        for server in self.servers:
            try:
                # three tries: keep the one with the shortest round trip, the most precise
                for _ in range(3):
                    r = {**query(server), "ntp_server": server}
                    if best is None or r["delay_ms"] < best["delay_ms"]:
                        best = r
                break
            except (OSError, ValueError) as e:
                self.error = f"{server}: {type(e).__name__} {e}"[:200]
        if best:
            # The sign the backend uses: positive = this clock is AHEAD of standard time.
            self.last = {"offset_ms": -best["offset_ms"], "ntp_server": best["ntp_server"], "delay_ms": best["delay_ms"],
                         "checked_at": datetime.now(UTC).isoformat(timespec="seconds"), "_mono": time.monotonic()}
            self.error = None
        return self.last

    def stamp(self, source: str | None = None) -> dict:
        if self.last is None or time.monotonic() - self.last["_mono"] > RECHECK_S:
            self.check()
        src = source or self.source
        if not self.last:
            return {"source": src, "note": f"time server not reachable ({self.error})"}
        out = {k: v for k, v in self.last.items() if not k.startswith("_")}
        if src != "receiver":
            # The camera kept its own time: our check says nothing about the camera's clock
            # unless the camera is set to the same server. Recorded, and stated, as such.
            out["note"] = "camera clock; the checked clock is the receiving computer's"
        return {"source": src, **out}


if __name__ == "__main__":
    c = Clock()
    r = c.check()
    if r:
        print(f"This computer's clock is {abs(r['offset_ms']):.0f} ms {'ahead of' if r['offset_ms'] > 0 else 'behind'} "
              f"{r['ntp_server']} (round trip {r['delay_ms']:.0f} ms).")
    else:
        print(f"Could not reach a time server: {c.error}")
