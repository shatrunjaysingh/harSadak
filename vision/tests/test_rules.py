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


def test_trial_scores_catches_misses_and_false_alarms(tmp_path):
    import json

    from pipeline import trial

    (tmp_path / "clip.truth.csv").write_text(
        "start,end,violation,note\n0:10,0:14,no_helmet,red scooter\n0:30,0:33,triple_riding,\n"
        "1:00,1:02,no_helmet,missed one\n# watched,2:00\n")
    res = tmp_path / "clip-violations.json"
    res.write_text(json.dumps({"video": "clip.mp4", "frames": 25 * 180, "fps": 25, "processed_every": 2, "violations": [
        {"violation": "no_helmet", "track": 1, "confidence": 0.9, "frame": 25 * 12},
        {"violation": "no_helmet", "track": 2, "confidence": 0.8, "frame": 25 * 13},   # repeat of the same rider
        {"violation": "triple_riding", "track": 3, "confidence": 0.6, "frame": 25 * 35},  # within 2 s tolerance
        {"violation": "wrong_side", "track": 4, "confidence": 0.55, "frame": 25 * 50},  # nobody saw it
        {"violation": "no_helmet", "track": 5, "confidence": 0.9, "frame": 25 * 150},  # after the watched part
    ]}))
    c = trial.score_clip(res, tmp_path, 2.0)
    h, t, w = (trial.tally([c], k) for k in ("no_helmet", "triple_riding", "wrong_side"))
    assert (h["seen"], h["caught"], h["missed"], h["false_alarms"], h["duplicates"]) == (2, 1, 1, 0, 1)
    assert t["caught"] == 1 and w["false_alarms"] == 1 and w["false_per_hour"] == 30.0
    assert trial.tally([c], "triple_riding", 0.7)["caught"] == 0
    out = trial.report([c], [res], tmp_path / "r.html")
    assert out["minutes"] == 2.0 and "Missed" in (tmp_path / "r.html").read_text()


def _head(bare: bool, rng):
    import cv2
    import numpy as np

    img = np.full((96, 96, 3), rng.integers(90, 160), np.uint8)
    skin = tuple(int(v) for v in rng.integers([60, 110, 160], [100, 150, 210]))
    cv2.ellipse(img, (48, 62), (24, 30), 0, 0, 360, skin, -1)            # face
    if bare:
        cv2.ellipse(img, (48, 44), (26, 18), 0, 180, 360, (20, 20, 25), -1)   # dark hair
    else:
        shell = tuple(int(v) for v in rng.integers(0, 255, 3))
        cv2.ellipse(img, (48, 50), (34, 34), 0, 180, 360, shell, -1)          # helmet shell
        cv2.rectangle(img, (20, 50), (76, 60), (40, 40, 40), -1)              # visor edge
    return img + rng.integers(0, 12, img.shape, dtype=np.uint8)


def test_helmet_training_on_a_laptop(tmp_path):
    import cv2
    import numpy as np

    from pipeline import heads

    rng = np.random.default_rng(1)
    rows = ["file,label"]
    for i in range(120):
        bare = i % 2 == 0
        cv2.imwrite(str(tmp_path / f"h{i}.png"), _head(bare, rng))
        rows.append(f"h{i}.png,{'bare' if bare else 'helmet'}")
    rows.append("h0.png,unsure")
    (tmp_path / "labels.csv").write_text("\n".join(rows) + "\n")
    heads.write_label_page(tmp_path)
    assert "h0.png" in (tmp_path / "label.html").read_text()
    model = tmp_path / "helmet.npz"
    r = heads.train([tmp_path], 0.95, model, keep=False)
    assert r["accuracy_at_0.5"] >= 0.9 and r["held_back_met_target"]
    assert not list(tmp_path.glob("*.png"))  # pictures deleted after training

    class Rider:
        box = (0, 0, 96, 384)  # head = top quarter
    m = heads.TrainedHelmet(model)
    frame_bare = cv2.resize(_head(True, rng), (96, 96))
    frame_helmet = cv2.resize(_head(False, rng), (96, 96))
    big = lambda h: np.vstack([h, np.zeros((288, 96, 3), np.uint8)])  # noqa: E731
    assert m.p_bare(big(frame_bare), Rider) > m.p_bare(big(frame_helmet), Rider)


def test_a_jam_does_not_count_one_person_on_several_bikes():
    """Two bikes side by side, two people each, overlapping: 2 + 2, never 4 on one."""
    from pipeline.detector import Det
    from pipeline.rules import assign_riders

    bikes = [Det("motorcycle", (100, 300, 400, 600), 0.9), Det("motorcycle", (300, 300, 600, 600), 0.9)]
    people = [Det("person", (150, 100, 280, 500), 0.9), Det("person", (200, 120, 330, 520), 0.9),
              Det("person", (360, 100, 490, 500), 0.9), Det("person", (420, 120, 550, 520), 0.9)]
    got = assign_riders(bikes, people)
    assert sorted(len(v) for v in got.values()) == [2, 2]
    assert sum(len(v) for v in got.values()) == 4


# --- junctions -----------------------------------------------------------------------

def _junction(frames, zones, fps=10):
    """frames: list of (signal colour, [dets]). The lamp is painted in the signal box."""
    import cv2

    from pipeline.rules import Zones

    z = Zones.from_config(zones, 1280, 720)
    tr, rules = Tracker({"car", "motorcycle"}), Rules([], 720, zones=z, fps=fps, checks_per_s=fps)
    colour = {"red": (0, 0, 255), "green": (0, 255, 0), "amber": (0, 190, 255), "off": (40, 40, 40)}
    found = []
    for i, (lamp, dets) in enumerate(frames):
        frame = np.zeros((720, 1280, 3), np.uint8)
        cv2.circle(frame, (1220, 60), 25, colour[lamp], -1)
        active, ended = tr.update(i, dets)
        rules.observe(i, lambda: frame, active, dets, frame)
        for t in ended:
            found += rules.finish(t)
    for t in tr.flush():
        found += rules.finish(t)
    return found


ZONES = {"stop_line": {"line": [[0, 0.5], [1, 0.5]], "towards": [0, 1]}, "signal": [[0.93, 0.03], [0.98, 0.14]]}


def car(y, x=500):
    return Det("car", (x, y, x + 200, y + 150), 0.9)


def test_crossing_on_red_is_two_frames_crossing_on_green_is_nothing():
    # red from the start; the car's front reaches the line (y=360) after 2 s
    red = [("red", [car(100 + 10 * i)]) for i in range(40)]
    v = _junction(red, ZONES)
    assert [x.violation for x in v] == ["red_light", "red_light"]
    assert {x.extra["frame"] for x in v} == {"before the stop line", "past the stop line"}
    assert v[0].extra["red_for_s"] > 1 and any(b["label"] == "signal_red" for b in v[0].boxes)
    green = [("green", [car(100 + 10 * i)]) for i in range(40)]
    assert _junction(green, ZONES) == []


def test_caught_by_the_change_is_not_booked():
    # green, then red just before the car reaches the line: inside the grace period
    frames = [("green" if i < 9 else "red", [car(100 + 10 * i)]) for i in range(40)]
    assert _junction(frames, ZONES) == []


def test_stopped_past_the_line_on_red():
    # crosses on amber, then stands past the line while the light is red
    frames = [("amber", [car(250 + 10 * i)]) for i in range(5)] + [("red", [car(300)]) for _ in range(60)]
    assert [x.violation for x in _junction(frames, ZONES)] == ["stop_line"]


def test_no_parking_only_after_the_limit():
    zone = {"no_parking": [[[0.3, 0.3], [0.7, 0.3], [0.7, 0.9], [0.3, 0.9]]], "no_parking_minutes": 0.5}  # 30 s
    still = [("off", [car(300)]) for _ in range(320)]
    v = _junction(still, zone)
    assert [x.violation for x in v] == ["no_parking"] and v[0].extra["limit_minutes"] == 0.5
    assert _junction([("off", [car(300)]) for _ in range(200)], zone) == []  # 20 s: not yet
