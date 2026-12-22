"""Field trial: how well the system does on real footage, against what a person saw.

1. Film per docs/FIELD-CAPTURE-GUIDE.md and run the camera software on each clip:
       uv run python -m pipeline.run footage/bistupur-0900.mp4 --camera cameras/x.json
2. A person watches the same clip and writes down every violation they see, in
   footage/bistupur-0900.truth.csv (same name as the video, .truth.csv):
       start,end,violation,note
       0:41,0:45,no_helmet,red scooter left lane
       2:03,2:09,triple_riding,
   Times are mm:ss (or seconds) into the clip. A line "# watched,12:30" says how much of
   the clip was watched, if not all. Violations: no_helmet, triple_riding, wrong_side.
3. Score:
       uv run python -m pipeline.trial out/bistupur-0900-violations.json --truth footage
   Writes out/trial-report.html: catches, misses and false alarms per violation, with
   a blurred picture of every miss and false alarm, and what a confidence cut-off would do.

A detection counts as a catch if it is the same violation and falls within the
person's time window, give or take --tolerance seconds.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
from dataclasses import dataclass, field
from pathlib import Path

import cv2

OUT = Path(__file__).resolve().parent.parent / "out"
KINDS = ("no_helmet", "triple_riding", "wrong_side")
NAMES = {"no_helmet": "No helmet", "triple_riding": "Triple riding", "wrong_side": "Wrong side"}


def seconds(v: str) -> float:
    v = v.strip()
    if ":" in v:
        parts = [float(p) for p in v.split(":")]
        return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))
    return float(v)


@dataclass
class Truth:
    start: float
    end: float
    violation: str
    note: str = ""
    caught_by: list[int] = field(default_factory=list)


def load_truth(path: Path) -> tuple[list[Truth], float | None]:
    rows, watched = [], None
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("# watched"):
            watched = seconds(line.split(",", 1)[1])
            continue
        if not line.strip() or line.startswith("#") or line.lower().startswith("start"):
            continue
        r = next(csv.reader([line]))
        if len(r) < 3 or r[2].strip() not in KINDS:
            raise SystemExit(f"{path}:{i}: expected start,end,violation[,note] with violation one of {', '.join(KINDS)}")
        s, e = seconds(r[0]), seconds(r[1])
        rows.append(Truth(min(s, e), max(s, e), r[2].strip(), r[3].strip() if len(r) > 3 else ""))
    return rows, watched


@dataclass
class Clip:
    name: str
    seconds: float
    truth: list[Truth]
    found: list[dict]           # each detection, with "t" (seconds) and "match" (truth index or None)
    video: Path | None


def score_clip(result: Path, truth_dir: Path, tolerance: float) -> Clip:
    r = json.loads(result.read_text())
    stem = Path(r["video"]).stem
    tpath = truth_dir / f"{stem}.truth.csv"
    if not tpath.exists():
        raise SystemExit(f"No truth file for {r['video']}: expected {tpath}")
    truth, watched = load_truth(tpath)
    length = watched or r["frames"] / r["fps"]
    found = []
    for v in sorted(r["violations"], key=lambda v: v["frame"]):
        t = v["frame"] / r["fps"]
        if t > length:
            continue  # nobody watched this part
        if v.get("candidate"):
            v = {**v, "violation": "no_helmet"}
        best = None
        for i, g in enumerate(truth):
            if g.violation == v["violation"] and g.start - tolerance <= t <= g.end + tolerance:
                if best is None or (truth[best].caught_by and not g.caught_by):
                    best = i
        found.append({**v, "t": t, "match": best, "duplicate": best is not None and bool(truth[best].caught_by)})
        if best is not None:
            truth[best].caught_by.append(len(found) - 1)
    annotated = OUT / f"{stem}-annotated.mp4"
    return Clip(stem, length, truth, found, annotated if annotated.exists() else None)


def tally(clips: list[Clip], kind: str, min_conf: float = 0.0) -> dict:
    truth = sum(1 for c in clips for g in c.truth if g.violation == kind)
    caught = sum(1 for c in clips for g in c.truth if g.violation == kind
                 and any(c.found[i]["confidence"] >= min_conf for i in g.caught_by))
    false = sum(1 for c in clips for f in c.found if f["violation"] == kind and f["match"] is None
                and f["confidence"] >= min_conf)
    dup = sum(1 for c in clips for f in c.found if f["violation"] == kind and f["duplicate"]
              and f["confidence"] >= min_conf)
    hours = sum(c.seconds for c in clips) / 3600
    return {"seen": truth, "caught": caught, "missed": truth - caught, "false_alarms": false, "duplicates": dup,
            "recall": round(caught / truth, 3) if truth else None,
            "precision": round(caught / (caught + false), 3) if caught + false else None,
            "false_per_hour": round(false / hours, 1) if hours else None}


def snapshot(clip: Clip, t: float, every: int, fps: float, dest: Path, box=None) -> str | None:
    """A frame from the annotated (face-blurred) video at time t, zoomed to the vehicle when known."""
    if clip.video is None:
        return None
    cap = cv2.VideoCapture(str(clip.video))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps / every))
    ok, frame = cap.read()
    cap.release()
    if not ok:
        return None
    h, w = frame.shape[:2]
    if box:
        x1, y1, x2, y2 = box
        cx, cy, half = (x1 + x2) / 2, (y1 + y2) / 2, max(x2 - x1, y2 - y1, 120) * 1.2
        x1, x2 = int(max(0, cx - half * 1.5)), int(min(w, cx + half * 1.5))
        y1, y2 = int(max(0, cy - half)), int(min(h, cy + half))
        if x2 - x1 > 20 and y2 - y1 > 20:  # a box outside the picture: keep the whole frame
            frame = frame[y1:y2, x1:x2]
            h, w = frame.shape[:2]
    frame = cv2.resize(frame, (480, int(480 * h / w)))
    cv2.imwrite(str(dest), frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return dest.name


def pct(v: float | None) -> str:
    return "–" if v is None else f"{v * 100:.0f}%"


def report(clips: list[Clip], results: list[Path], dest: Path) -> dict:
    pics = dest.parent / "trial-pictures"
    pics.mkdir(parents=True, exist_ok=True)
    meta = {Path(json.loads(p.read_text())["video"]).stem: json.loads(p.read_text()) for p in results}
    summary = {k: tally(clips, k) for k in KINDS}
    cuts = {k: [{"min_confidence": c, **tally(clips, k, c)} for c in (0.0, 0.5, 0.6, 0.7, 0.8, 0.9)] for k in KINDS}
    rows = "".join(
        f"<tr><td>{NAMES[k]}</td><td>{s['seen']}</td><td>{s['caught']}</td><td>{s['missed']}</td>"
        f"<td>{s['false_alarms']}</td><td>{s['duplicates']}</td><td><b>{pct(s['recall'])}</b></td>"
        f"<td><b>{pct(s['precision'])}</b></td><td>{s['false_per_hour'] if s['false_per_hour'] is not None else '–'}</td></tr>"
        for k, s in summary.items())
    cut_html = "".join(
        f"<h3>{NAMES[k]}</h3><table><tr><th>Only cases with confidence at least</th><th>Caught</th><th>False alarms</th>"
        f"<th>Catches</th><th>Right when it flags</th></tr>"
        + "".join(f"<tr><td>{c['min_confidence']:.1f}</td><td>{c['caught']} of {c['seen']}</td><td>{c['false_alarms']}</td>"
                  f"<td>{pct(c['recall'])}</td><td>{pct(c['precision'])}</td></tr>" for c in cs) + "</table>"
        for k, cs in cuts.items() if summary[k]["seen"] or summary[k]["false_alarms"])
    items = []
    for c in clips:
        m = meta[c.name]
        for i, g in enumerate(c.truth):
            if not g.caught_by:
                pic = snapshot(c, (g.start + g.end) / 2, m["processed_every"], m["fps"], pics / f"{c.name}-miss-{i}.jpg")
                items.append(("Missed", c.name, g.start, NAMES[g.violation], g.note, pic))
        for i, f in enumerate(c.found):
            if f["match"] is None:
                pic = snapshot(c, f["t"], m["processed_every"], m["fps"], pics / f"{c.name}-false-{i}.jpg", f.get("box"))
                items.append(("False alarm", c.name, f["t"], NAMES.get(f["violation"], f["violation"]),
                              f"confidence {f['confidence']:.2f}, track {f['track']}", pic))
    cards = "".join(
        f"<div class=card><div class={'miss' if kind == 'Missed' else 'false'}>{kind}</div>"
        f"<b>{html.escape(what)}</b> · {html.escape(clip)} at {int(t // 60)}:{int(t % 60):02d}<br><small>{html.escape(note)}</small>"
        + (f"<img src='trial-pictures/{pic}'>" if pic else "<p><small>No annotated video to take a picture from.</small></p>")
        + "</div>" for kind, clip, t, what, note, pic in items)
    minutes = sum(c.seconds for c in clips) / 60
    dest.write_text(f"""<!doctype html><meta charset=utf-8><title>Field trial</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:32px auto;padding:0 16px;color:#1b1b1b}}
table{{border-collapse:collapse;margin:8px 0 20px}}td,th{{border-bottom:1px solid #ddd;padding:6px 12px;text-align:left}}
th{{font-size:13px;color:#555}}.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}}
.card{{border:1px solid #ddd;border-radius:8px;padding:10px}}.card img{{width:100%;margin-top:6px;border-radius:4px}}
.miss,.false{{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.04em}}.miss{{color:#b45309}}.false{{color:#b91c1c}}
small{{color:#555}}</style>
<h1>Field trial</h1>
<p>{len(clips)} clip(s), {int(minutes)}:{int(minutes * 60 % 60):02d} (min:sec) watched by a person. A catch is the same violation within the person's time window.
Pictures come from the face-blurred annotated video.</p>
<table><tr><th>Violation</th><th>Seen by person</th><th>Caught</th><th>Missed</th><th>False alarms</th><th>Repeats</th>
<th>Catches</th><th>Right when it flags</th><th>False alarms per hour</th></tr>{rows}</table>
<p><small>"Catches" is the share of real violations the system found. "Right when it flags" is the share of its cases that were real.
Repeats are extra cases for one violation; they waste reviewer time but are not wrong.</small></p>
<h2>What a confidence cut-off would do</h2>{cut_html or '<p>No violations seen or flagged.</p>'}
<h2>Misses and false alarms ({len(items)})</h2><div class=grid>{cards or '<p>None.</p>'}</div>""", encoding="utf-8")
    out = {"clips": [c.name for c in clips], "minutes": round(minutes, 1), "summary": summary, "cut_offs": cuts}
    dest.with_suffix(".json").write_text(json.dumps(out, indent=2))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results", type=Path, nargs="+", help="out/<clip>-violations.json from pipeline.run")
    ap.add_argument("--truth", type=Path, required=True, help="folder with <clip>.truth.csv files")
    ap.add_argument("--tolerance", type=float, default=2.0, help="seconds either side of the person's window")
    ap.add_argument("--report", type=Path, default=OUT / "trial-report.html")
    a = ap.parse_args()
    clips = [score_clip(r, a.truth, a.tolerance) for r in a.results]
    out = report(clips, a.results, a.report)
    for k, s in out["summary"].items():
        if s["seen"] or s["false_alarms"]:
            print(f"{NAMES[k]:14s} caught {s['caught']}/{s['seen']} ({pct(s['recall'])}), "
                  f"false alarms {s['false_alarms']} ({s['false_per_hour']}/h), right when it flags {pct(s['precision'])}")
    print(f"See {a.report}")


if __name__ == "__main__":
    main()
