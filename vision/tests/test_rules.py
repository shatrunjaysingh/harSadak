import numpy as np

from pipeline.detector import Det
from pipeline.rules import Lane, Rules, riders_of
from pipeline.tracker import Tracker

FRAME = np.zeros((720, 1280, 3), np.uint8)


def bike(x, y=400):
    return Det("motorcycle", (x, y, x + 200, y + 200), 0.9)


def person(x, y=300, w=60):
    return Det("person", (x, y, x + w, y + 220), 0.9)


def test_riders_are_people_over_the_bike_not_beside_it():
    b = bike(500)
    on = [person(520), person(570), person(620)]
    beside = person(900)
    walking_past_below = Det("person", (550, 560, 610, 720), 0.9)
    assert len(riders_of(b, on + [beside, walking_past_below])) == 3


def run(frames, lanes=()):
    tr, rules = Tracker({"motorcycle", "car"}), Rules(list(lanes), 720)
    found = []
    for i, dets in enumerate(frames):
        active, ended = tr.update(i, dets)
        rules.observe(i, lambda: FRAME, active, dets, FRAME)
        for t in ended:
            found += rules.finish(t)
    for t in tr.flush():
        found += rules.finish(t)
    return found


def test_triple_riding_needs_several_frames():
    three = [[bike(500 + i * 5), person(520 + i * 5), person(570 + i * 5), person(620 + i * 5)] for i in range(8)]
    v = run(three)
    assert [x.violation for x in v] == ["triple_riding"]
    assert len(v[0].boxes) == 4

    one_lucky_frame = [[bike(500), person(520), person(570)]] * 6 + [[bike(500), person(520), person(570), person(620)]]
    assert run(one_lucky_frame) == []


def test_two_riders_is_not_triple_riding():
    two = [[bike(500 + i * 5), person(520 + i * 5), person(580 + i * 5)] for i in range(8)]
    assert run(two) == []


LANE_DOWN = Lane([(0, 0), (1280, 0), (1280, 720), (0, 720)], (0, 1))


def test_wrong_side_when_moving_against_the_lane():
    up = [[Det("car", (600, 600 - i * 12, 760, 700 - i * 12), 0.9)] for i in range(12)]
    v = run(up, [LANE_DOWN])
    assert [x.violation for x in v] == ["wrong_side"]


def test_right_side_and_parked_are_fine():
    down = [[Det("car", (600, 100 + i * 12, 760, 200 + i * 12), 0.9)] for i in range(12)]
    parked = [[Det("car", (600, 300, 760, 400), 0.9)] for _ in range(12)]
    assert run(down, [LANE_DOWN]) == [] and run(parked, [LANE_DOWN]) == []


def test_no_helmet_is_off_without_a_model():
    bare = [[bike(500 + i * 5), person(520 + i * 5)] for i in range(8)]
    assert run(bare) == []


def test_helmet_rule_with_a_classifier():
    class Fake:
        def p_bare(self, frame, rider):
            return 0.9

    tr, rules = Tracker({"motorcycle"}), Rules([], 720, helmet=Fake())
    for i in range(8):
        dets = [bike(500 + i * 5), person(520 + i * 5)]
        active, _ = tr.update(i, dets)
        rules.observe(i, lambda: FRAME, active, dets, FRAME)
    v = [x for t in tr.flush() for x in rules.finish(t)]
    assert [x.violation for x in v] == ["no_helmet"]


def test_faces_are_blurred(tmp_path):
    from pipeline.faces import FaceBlur

    img = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
    out = FaceBlur()(img, [person(520)])
    head = (slice(300, 344), slice(529, 571))
    assert out[head].std() < img[head].std() * 0.6
    assert (out[600:700, 100:200] == img[600:700, 100:200]).all()  # elsewhere untouched


def test_helmet_candidates_only_when_asked_and_riders_are_big_enough():
    two = [[bike(500 + i * 5), person(520 + i * 5), person(580 + i * 5)] for i in range(8)]
    assert run(two) == []

    def run_c(frames, min_px=60):
        tr, rules = Tracker({"motorcycle"}), Rules([], 720, helmet_candidates=True, min_rider_px=min_px)
        found = []
        for i, dets in enumerate(frames):
            active, _ = tr.update(i, dets)
            rules.observe(i, lambda: FRAME, active, dets, FRAME)
        for t in tr.flush():
            found += rules.finish(t)
        return found

    got = run_c(two)
    assert [(v.violation, v.extra["candidate"]) for v in got] == [("no_helmet", True)]
    assert run_c(two, min_px=400) == []  # too far away to judge: not sent


def test_gps_log_gives_each_frame_its_position(tmp_path):
    from datetime import datetime

    from pipeline.gps import GpsTrack

    log = tmp_path / "drive.csv"
    log.write_text("time,lat,lon,accuracy_m,speed_kmh,heading_deg\n"
                   "2026-12-22T10:00:00+05:30,22.7970,86.1830,5,30,270\n"
                   "2026-12-22T10:00:01+05:30,22.7972,86.1830,7,30,270\n"
                   "2026-12-22T10:00:09+05:30,22.7990,86.1830,5,30,270\n")
    t = GpsTrack.load(log)
    mid = t.at(datetime.fromisoformat("2026-12-22T10:00:00.500+05:30"))
    assert mid["lat"] == 22.7971 and mid["accuracy_m"] == 7 and mid["interpolated"]
    assert t.at(datetime.fromisoformat("2026-12-22T10:00:05+05:30")) is None  # 4 s from any reading
    gpx = tmp_path / "drive.gpx"
    gpx.write_text('<gpx><trk><trkseg><trkpt lat="22.8" lon="86.2"><time>2026-12-22T04:30:00Z</time>'
                   "<hdop>1.2</hdop></trkpt></trkseg></trk></gpx>")
    g = GpsTrack.load(gpx).at(datetime.fromisoformat("2026-12-22T10:00:01+05:30"))
    assert g["lat"] == 22.8 and g["accuracy_m"] == 6.0
