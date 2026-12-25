"""Did an action change anything, and has the last run of them not.

The three-ineffective-actions rule is adapted from src/control/gate.rs of
lymvista/DeskDive (commit 6a9a532), used under the MIT License; see
THIRD_PARTY_NOTICES.md.
"""
from __future__ import annotations

from dataclasses import dataclass

from .. import settle

LIMIT = 3
SCALE = 0.5
TARGET_PAD = 60
WAIT_S = 0.4
POLL_S = 0.1
STOP_WHY = "three actions in a row changed nothing on screen"


@dataclass(frozen=True)
class Sample:
    pixels: bytes | None = None
    width: int = 0
    height: int = 0
    region: tuple | None = None
    judged: tuple = ()
    identity: tuple | None = None
    area: tuple | None = None


@dataclass(frozen=True)
class Result:
    changed: bool | None
    rect: tuple | None = None
    area: tuple | None = None

    def as_dict(self) -> dict:
        return {"changed": self.changed, "rect": self.rect, "area": self.area}


def around(x: int, y: int) -> tuple:
    return (x - TARGET_PAD, y - TARGET_PAD, TARGET_PAD * 2, TARGET_PAD * 2)


def _union(rects) -> tuple:
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    return (x0, y0, max(r[0] + r[2] for r in rects) - x0,
            max(r[1] + r[3] for r in rects) - y0)


def hypr_state() -> tuple:
    from .. import hypr
    try:
        win = hypr.query("activewindow") or {}
        clients = hypr.query("clients") or []
        identity = (win.get("address"), win.get("class"), win.get("title"),
                    (win.get("workspace") or {}).get("id"),
                    tuple(sorted(str(c.get("address")) for c in clients)))
        at, size = win.get("at"), win.get("size")
        rect = (int(at[0]), int(at[1]), int(size[0]), int(size[1]))\
            if at and size and size[0] > 0 and size[1] > 0 else None
    except (hypr.HyprError, AttributeError, TypeError, ValueError,
            IndexError):
        return None, None
    return identity + (rect,), rect


class Probe:

    def __init__(self, grab=None, state=None, scale: float = SCALE):
        self.grab = grab or settle.grim_rgb
        self.state = state or hypr_state
        self.scale = scale

    def look(self, targets=()) -> Sample:
        identity, window = self.state()
        targets = tuple(targets)
        judged = (window,) + targets if window else ()
        area = _union(targets) if targets else window
        return self._take(_union(judged) if judged else None, judged,
                          identity, area)

    def again(self, before: Sample) -> Sample:
        return self._take(before.region, before.judged, self.state()[0],
                          before.area)

    def _take(self, region, judged, identity, area) -> Sample:
        got = self.grab(region, self.scale)
        if got is None:
            return Sample(region=region, judged=judged, identity=identity,
                          area=area)
        width, height, pixels, covered = got
        return Sample(pixels, width, height, covered, judged, identity, area)


class FrameProbe:

    def __init__(self, frame):
        self.frame = frame

    def look(self, targets=()) -> Sample:
        return Sample(self.frame())

    def again(self, before: Sample) -> Sample:
        return self.look()


def _cells(sample: Sample, rect: tuple) -> tuple:
    rx, ry, rw, rh = sample.region
    sx, sy = sample.width / rw, sample.height / rh
    x, y, w, h = rect
    return (max(0, int((x - rx) * sx)), max(0, int((y - ry) * sy)),
            min(sample.width, round((x + w - rx) * sx)),
            min(sample.height, round((y + h - ry) * sy)))


def _pixels(before: Sample, after: Sample) -> tuple:
    a, b = before.pixels, after.pixels
    if a is None or b is None:
        return None, None
    if not before.width:
        return settle.frame_diff(a, b) >= settle.SETTLE_DIFF, None
    if (before.width, before.height, before.region) !=\
            (after.width, after.height, after.region):
        return None, None
    boxes = []
    for rect in before.judged or (before.region,):
        x0, y0, x1, y1 = _cells(before, rect)
        if x1 > x0 and y1 > y0:
            box = settle.changed_box(a, b, before.width, (x0, y0, x1, y1))
            if box:
                boxes.append(box)
    if not boxes:
        return False, None
    box = (min(c[0] for c in boxes), min(c[1] for c in boxes),
           max(c[2] for c in boxes), max(c[3] for c in boxes))
    if settle.is_caret(a, b, before.width, box):
        return False, None
    rx, ry, rw, rh = before.region
    sx, sy = before.width / rw, before.height / rh
    return True, (rx + round(box[0] / sx), ry + round(box[1] / sy),
                  round((box[2] - box[0]) / sx), round((box[3] - box[1]) / sy))


def compare(before: Sample, after: Sample) -> Result:
    changed, rect = _pixels(before, after)
    if before.identity is not None and after.identity is not None\
            and before.identity != after.identity:
        changed = True
    return Result(changed, rect, before.area)


class Guard:

    def __init__(self, probe):
        self.probe = probe
        self.count = 0
        self._pending = None

    def look(self, targets=()) -> Sample:
        return self.probe.look(targets)

    def watch(self, before: Sample, timeout_s: float, poll_s: float, *,
              sleep, clock, check=None) -> Result:
        if before.pixels is None:
            return compare(before, self.probe.again(before))
        end = clock() + max(0.0, timeout_s)
        seen = None
        while True:
            if check is not None:
                check()
            got = compare(before, self.probe.again(before))
            if got.changed:
                return got
            if got.changed is False:
                seen = got
            if clock() >= end:
                return seen or got
            sleep(poll_s)

    def note(self, before: Sample, result: Result, step: dict) -> None:
        step["progress"] = result.as_dict()
        if result.changed:
            self.count, self._pending = 0, None
        elif result.changed is False:
            self._pending = (before, step)

    def confirm(self, only_if_last: bool = False) -> bool:
        if only_if_last and self.count < LIMIT - 1:
            return False
        if self._pending is not None:
            before, step = self._pending
            self._pending = None
            got = compare(before, self.probe.again(before))
            if got.changed:
                self.count = 0
                step["progress"] = got.as_dict()
            elif got.changed is False:
                self.count += 1
        return self.count >= LIMIT
