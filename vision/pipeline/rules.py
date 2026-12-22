"""Turning tracks into violations. Each rule needs the same thing seen over several
frames, never one lucky still, and keeps the clearest frame as evidence.

- Triple riding: 3+ people on one motorcycle in enough of the frames it was seen.
- Wrong side: a vehicle's whole track moves against its lane's direction.
- No helmet: a rider whose head the helmet classifier calls bare over several frames.
  Without a helmet model this software cannot judge helmets. With `helmet_candidates`
  it instead sends a two-wheeler whose riders are big enough to see, marked as a
  *candidate*: the AI second look (backend, via Indicus) judges it, and only what it
  sees, or is unsure about, reaches an officer. Never guessed here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .detector import Det
from .tracker import Track

MOTOR = {"motorcycle", "car", "bus", "truck"}


@dataclass
class Lane:
    polygon: list[tuple[float, float]]
    direction: tuple[float, float]  # the legal direction of travel, in image coordinates

    def contains(self, p: tuple[float, float]) -> bool:
        x, y = p
        inside = False
        pts = self.polygon
        for i in range(len(pts)):
            (x1, y1), (x2, y2) = pts[i], pts[i - 1]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-9) + x1:
                inside = not inside
        return inside


@dataclass
class Violation:
    violation: str
    track_id: int
    confidence: float
    frame_index: int
    boxes: list[dict]
    evidence: "np.ndarray | None" = None  # the frame, faces already blurred
    extra: dict = field(default_factory=dict)


def riders_of(moto: Det | Track, people: list[Det]) -> list[Det]:
    """People sitting on this motorcycle: feet within its width, body over its top half."""
    x1, y1, x2, y2 = moto.box
    w, h = x2 - x1, y2 - y1
    out = []
    for p in people:
        px1, py1, px2, py2 = p.box
        cx = (px1 + px2) / 2
        if not (x1 - 0.15 * w <= cx <= x2 + 0.15 * w):
            continue
        if not (y1 - 0.1 * h <= py2 <= y2 + 0.15 * h):
            continue
        if py1 > y1 + 0.5 * h:  # a person whose top is below the seat is not on it
            continue
        # most of the person's width over the bike
        overlap = max(0.0, min(px2, x2 + 0.1 * w) - max(px1, x1 - 0.1 * w))
        if overlap < 0.5 * (px2 - px1):
            continue
        out.append(p)
    return out


def _fit(moto: Det | Track, p: Det) -> float:
    """How well a person sits on this bike: share of their width over it, and their feet
    near its lower part. 0 when they cannot be on it."""
    if not riders_of(moto, [p]):
        return 0.0
    x1, y1, x2, y2 = moto.box
    px1, _, px2, py2 = p.box
    over = max(0.0, min(px2, x2) - max(px1, x1)) / max(1.0, px2 - px1)
    feet = 1 - min(1.0, abs(py2 - (y1 + 0.75 * (y2 - y1))) / max(1.0, y2 - y1))
    return over + feet


def assign_riders(motos: list[Det | Track], people: list[Det]) -> dict[int, list[Det]]:
    """Each person on at most one bike, the one they fit best. Counting everyone near
    each bike counted one person on several bikes in dense traffic (a Hyderabad jam
    gave 19 false triple-riding cases)."""
    out: dict[int, list[Det]] = {i: [] for i in range(len(motos))}
    for p in people:
        scores = [(_fit(m, p), i) for i, m in enumerate(motos)]
        best, i = max(scores, default=(0.0, -1))
        if best > 0:
            out[i].append(p)
    return out


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / max(1.0, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


MAX_RIDERS = 4  # more on one bike is a crowd the boxes cannot separate, not a count


def box_dict(d: Det | Track, label: str | None = None, score: float | None = None) -> dict:
    return {"label": label or d.label, "box": [round(v) for v in d.box],
            "score": round(score if score is not None else getattr(d, "score", 1.0), 3)}


class Rules:
    def __init__(self, lanes: list[Lane], frame_h: int, helmet=None, min_frames: int = 4,
                 helmet_candidates: bool = False, min_rider_px: int = 60, checks_per_s: float | None = None) -> None:
        if checks_per_s:
            # Seen for at least 0.3 s, whatever share of frames is checked: 4 checks at every
            # 2nd frame of 25 fps (as before), 2 at every 5th. Counting checks instead lost
            # 2 of 3 wrong-side cases when checking fewer frames.
            min_frames = max(2, round(0.3 * checks_per_s))
        self.lanes, self.frame_h, self.helmet, self.min_frames = lanes, frame_h, helmet, min_frames
        self.helmet_candidates, self.min_rider_px = helmet_candidates and helmet is None, min_rider_px

    def observe(self, frame_no: int, frame_blurred_fn, tracks: list[Track], dets: list[Det], raw_frame) -> None:
        """Called every processed frame with the tracks seen in it."""
        people = [d for d in dets if d.label == "person"]
        bikes = [t for t in tracks if t.label == "motorcycle"]
        # every motorcycle in the frame, tracked or not, competes for the people
        others = [d for d in dets if d.label == "motorcycle" and all(_iou(d.box, t.box) < 0.7 for t in bikes)]
        assigned = assign_riders(bikes + others, people)
        for t in tracks:
            if t.label in MOTOR and len(t.history) % 5 == 1:  # a recent frame, for wrong side
                t.data["best_any"] = (frame_no, frame_blurred_fn(), [box_dict(t)])
            if t.label != "motorcycle":
                continue
            riders = assigned[bikes.index(t)]
            crowded = len(riders) > MAX_RIDERS or any(_iou(t.box, o.box) > 0.3 for o in bikes + others if o is not t)
            seen = t.data.setdefault("riders", [])
            seen.append(None if crowded else len(riders))  # None: cannot tell in this frame
            if crowded:
                continue
            if self.helmet is not None:
                bare = t.data.setdefault("bare", [])
                bare.append(max((self.helmet.p_bare(raw_frame, r) for r in riders), default=0.0))
            score = len(riders) + (max(t.data.get("bare", [0])[-1:] or [0]))
            if score >= t.data.get("best_score", -1):
                t.data["best_score"] = score
                boxes = [box_dict(t, score=1.0)] + [box_dict(r, "person") for r in riders]
                t.data["best"] = (frame_no, frame_blurred_fn(), boxes)

    def finish(self, t: Track) -> list[Violation]:
        """Called once when a track ends."""
        out: list[Violation] = []
        n = len(t.history)
        if n < self.min_frames:
            return out
        best = t.data.get("best")
        if t.label == "motorcycle" and best:
            counts = np.array([c for c in t.data.get("riders", []) if c is not None])
            three = (counts >= 3).sum()
            if len(counts) >= self.min_frames and three >= max(3, 0.4 * len(counts)):
                out.append(Violation("triple_riding", t.id, round(min(0.99, three / len(counts)), 3),
                                     best[0], best[2], best[1], {"max_riders": int(counts.max())}))
            bare = t.data.get("bare")
            if bare:
                b = np.array(bare)
                cut = getattr(self.helmet, "threshold", 0.7)
                hits = (b >= cut).sum()
                if hits >= 3:
                    out.append(Violation("no_helmet", t.id, round(float(np.median(b[b >= cut])), 3),
                                         best[0], best[2], best[1]))
            if self.helmet_candidates and not any(v.violation == "triple_riding" for v in out):
                riders = [b for b in best[2] if b["label"] == "person"]
                if riders and min(b["box"][3] - b["box"][1] for b in riders) >= self.min_rider_px:
                    out.append(Violation("no_helmet", t.id, 0.3, best[0], best[2], best[1],
                                         {"candidate": True, "riders": len(riders)}))
        if t.label in MOTOR and self.lanes:
            v = self.wrong_side(t)
            if v:
                out.append(v)
        return out

    def wrong_side(self, t: Track) -> Violation | None:
        centres = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for _, b in t.history]
        votes = [next((i for i, lane in enumerate(self.lanes) if lane.contains(c)), None) for c in centres]
        votes = [v for v in votes if v is not None]
        if len(votes) < self.min_frames:
            return None
        lane = self.lanes[max(set(votes), key=votes.count)]
        dx, dy = centres[-1][0] - centres[0][0], centres[-1][1] - centres[0][1]
        dist = math.hypot(dx, dy)
        if dist < 0.08 * self.frame_h:
            return None
        lx, ly = lane.direction
        cos = (dx * lx + dy * ly) / (dist * math.hypot(lx, ly) + 1e-9)
        if cos > -0.7:
            return None
        best = t.data.get("best_any")
        if not best:
            return None
        return Violation("wrong_side", t.id, round(min(0.99, -cos), 3), best[0], best[2], best[1],
                         {"moved_px": round(dist), "against_lane_cos": round(cos, 3)})
