"""A small IoU tracker: the same vehicle across frames keeps one id, so one rider is one
case, not thirty. Good enough for fixed cameras at Phase 0 frame rates."""

from __future__ import annotations

from dataclasses import dataclass, field

from .detector import Det


def iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Track:
    id: int
    label: str
    box: tuple[float, float, float, float]
    history: list[tuple[int, tuple[float, float, float, float]]] = field(default_factory=list)
    missed: int = 0
    data: dict = field(default_factory=dict)  # what the rules collect per track

    @property
    def centre(self) -> tuple[float, float]:
        return ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)


class Tracker:
    def __init__(self, labels: set[str], min_iou: float = 0.25, max_missed: int = 8) -> None:
        self.labels, self.min_iou, self.max_missed = labels, min_iou, max_missed
        self.tracks: list[Track] = []
        self.next_id = 1

    def update(self, frame_no: int, dets: list[Det]) -> tuple[list[Track], list[Track]]:
        """Returns (active tracks matched this frame, tracks that just ended)."""
        dets = [d for d in dets if d.label in self.labels]
        pairs = sorted(((iou(t.box, d.box), ti, di) for ti, t in enumerate(self.tracks)
                        for di, d in enumerate(dets) if t.label == d.label), reverse=True)
        used_t, used_d, matched = set(), set(), []
        for score, ti, di in pairs:
            if score < self.min_iou or ti in used_t or di in used_d:
                continue
            t = self.tracks[ti]
            t.box, t.missed = dets[di].box, 0
            t.history.append((frame_no, t.box))
            used_t.add(ti)
            used_d.add(di)
            matched.append(t)
        for di, d in enumerate(dets):
            if di not in used_d:
                t = Track(self.next_id, d.label, d.box, [(frame_no, d.box)])
                self.next_id += 1
                self.tracks.append(t)
                matched.append(t)
        ended = []
        for ti, t in enumerate(list(self.tracks)):
            if ti not in used_t and t not in matched:
                t.missed += 1
                if t.missed > self.max_missed:
                    ended.append(t)
        self.tracks = [t for t in self.tracks if t not in ended]
        return matched, ended

    def flush(self) -> list[Track]:
        ended, self.tracks = self.tracks, []
        return ended
