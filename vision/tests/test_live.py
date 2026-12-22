"""The live runner's time handling, without a network or a camera."""

from __future__ import annotations

import struct
from datetime import datetime, timedelta, timezone

from pipeline import clock, live

IST = timezone(timedelta(hours=5, minutes=30))


def test_ntp_time_round_trips():
    t = 1_798_000_000.25
    assert abs(clock._from_ntp(clock._to_ntp(t)) - t) < 1e-6


def test_offset_from_a_server_reply(monkeypatch):
    """The server's clock is 2 s ahead of ours; the network takes 100 ms each way."""
    sent = {}

    class Sock:
        def __init__(self, *a): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def settimeout(self, t): pass
        def sendto(self, data, addr): sent["req"] = data
        def recvfrom(self, n):
            t1 = clock._from_ntp(sent["req"][40:48])
            reply = bytearray(48)
            reply[0], reply[1] = 0x24, 2
            reply[24:32] = sent["req"][40:48]
            reply[32:40] = clock._to_ntp(t1 + 0.1 + 2)
            reply[40:48] = clock._to_ntp(t1 + 0.1 + 2)
            return bytes(reply), None

    times = iter([1000.0, 1000.2])
    monkeypatch.setattr(clock.socket, "socket", Sock)
    monkeypatch.setattr(clock.time, "time", lambda: next(times))
    r = clock.query("test")
    assert abs(r["offset_ms"] - 2000) < 1 and abs(r["delay_ms"] - 200) < 1
    assert struct.unpack("!B", sent["req"][:1])[0] == 0x23


def test_start_time_prefers_the_recorders_times(tmp_path):
    seg = tmp_path / "20261222T101500Z.mp4"
    seg.write_bytes(b"")
    seg.with_suffix(".times").write_text("1798000000123\n1798000000163\n")
    t, src = live.start_time(seg)
    assert src == "receiver" and t == datetime.fromtimestamp(1798000000.123, IST)
    nvr = tmp_path / "CH01_20261222_091500.mp4"
    nvr.write_bytes(b"")
    t, src = live.start_time(nvr)
    assert src == "camera_name" and t == datetime(2026, 12, 22, 9, 15, tzinfo=IST)
    plain = tmp_path / "clip.mp4"
    plain.write_bytes(b"")
    assert live.start_time(plain)[1] == "camera_file"


def test_files_still_being_written_wait(tmp_path):
    growing = tmp_path / "CH02_20261222_100000.mp4"
    growing.write_bytes(b"x")
    assert live.ready(tmp_path, set()) == []          # just written: may still be copying
    part = tmp_path / "20261222T101500Z.part.mp4"
    part.write_bytes(b"x")
    done = tmp_path / "20261222T100000Z.mp4"
    done.write_bytes(b"x")
    done.with_suffix(".times").write_text("1798000000000\n")
    assert live.ready(tmp_path, set()) == [done]      # the recorder renames only when complete
    assert live.ready(tmp_path, {done.name}) == []
