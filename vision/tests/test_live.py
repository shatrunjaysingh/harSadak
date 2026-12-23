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


def test_the_time_code_is_found_in_a_docked_video_and_sent_for_checking(tmp_path, monkeypatch):
    """A body camera films the duty phone's code a few seconds in: it is found, and the
    camera's own time for that frame goes to the server with it."""
    from datetime import UTC, datetime, timedelta

    import cv2
    import numpy as np

    from pipeline import live

    code = "HS1.1797987180400.3fa9c01b22de"
    qr = cv2.resize(cv2.QRCodeEncoder.create().encode(code), (240, 240), interpolation=cv2.INTER_NEAREST)
    video = tmp_path / "BC1_20261222_100000.mp4"
    out = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10, (640, 480))
    for i in range(60):
        frame = np.full((480, 640, 3), 90, np.uint8)
        if i >= 30:  # from 3 s in
            frame[120:360, 200:440] = cv2.cvtColor(qr, cv2.COLOR_GRAY2BGR)
        out.write(frame)
    out.release()

    sent = {}

    class Reply:
        status_code = 200

        def json(self):
            return {"offset_ms": 4200.0, "standard_time": "2026-12-22T04:30:00+00:00"}

    def post(url, json=None, **_):
        sent.update(url=url, body=json)
        return Reply()

    monkeypatch.setattr(live.httpx, "post", post)
    started = datetime(2026, 12, 22, 4, 30, tzinfo=UTC)
    got = live.time_code_in(video, started, "BC-1")
    assert got == {"offset_ms": 4200.0, "checked_at": "2026-12-22T04:30:00+00:00", "method": "time_code"}
    assert sent["url"].endswith("/api/v1/ingest/clock-check") and sent["body"]["code"] == code
    seen_at = datetime.fromisoformat(sent["body"]["camera_time"])
    assert timedelta(seconds=2.9) <= seen_at - started <= timedelta(seconds=3.4)


def test_a_busy_server_gets_the_detection_again_and_a_bad_one_is_not_retried():
    import httpx
    import pytest

    from pipeline.ingest import send

    req = httpx.Request("POST", "http://x/api/v1/ingest/detections")
    answers = [httpx.Response(503, headers={"Retry-After": "10"}, request=req), httpx.ConnectError("down", request=req),
               httpx.Response(201, json={"case_number": "HS-1"}, request=req)]
    waits = []

    def do():
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    assert send(do, sleep=waits.append) == {"case_number": "HS-1"}
    assert waits == [10, 5]  # Retry-After honoured, then the normal backoff
    calls = []

    def bad():
        calls.append(1)
        return httpx.Response(422, request=req)

    with pytest.raises(httpx.HTTPStatusError):
        send(bad, sleep=lambda s: None)
    assert len(calls) == 1
