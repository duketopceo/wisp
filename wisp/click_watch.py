from __future__ import annotations

import math

from . import settle

CLICKED_IN = "clicked-in"
CLICKED_OUT = "clicked-out"
NONE = "none"
RESTED = "rested"

                                                                     
CLICK_POLL_S = 0.1

                                                                         
CLICK_REST_S = 0.2

                                                                          
HOVER_REST_S = 0.8


def hypr_cursor():
    try:
        from . import hypr
        p = hypr.query("cursorpos")
        return int(p["x"]), int(p["y"])
    except (ImportError, RuntimeError, KeyError, TypeError, ValueError):
        return None


def _inside(pos, target, radius) -> bool:
    return math.hypot(pos[0] - target[0], pos[1] - target[1]) <= radius


class ClickWatch:

    poll_s = CLICK_POLL_S

    def __init__(self, target, radius, cursor, frame,
                 rest_s: float = CLICK_REST_S):
        self.target, self.radius = target, radius
        self.cursor, self.frame, self.rest_s = cursor, frame, rest_s
        self.pos = None
        self.moved_at = None
        self.travelled = False
        self.baseline = None
        self.rebase = True

    def poll(self, now: float):
        pos = self.cursor()
        if pos is None:
            return None
        if pos != self.pos:
            if self.pos is not None:
                self.travelled = True
            self.pos, self.moved_at, self.rebase = pos, now, True
            return None
        if self.moved_at is not None and now - self.moved_at < self.rest_s:
            return None
        cur = self.frame()
        if cur is None:
            return None
        if self.baseline is None or self.rebase:
            self.baseline, self.rebase = cur, False
            return None
        if settle.frame_diff(self.baseline, cur) < settle.SETTLE_DIFF:
            return None
        if _inside(pos, self.target, self.radius):
            return CLICKED_IN
                                                                          
                                                                         
        return CLICKED_OUT if self.travelled else None


class HoverWatch:

    poll_s = CLICK_POLL_S

    def __init__(self, target, radius, cursor, rest_s: float = HOVER_REST_S):
        self.target, self.radius = target, radius
        self.cursor, self.rest_s = cursor, rest_s
        self.pos = None
        self.since = None

    def poll(self, now: float):
        pos = self.cursor()
        if pos is None or not _inside(pos, self.target, self.radius):
            self.pos = self.since = None
            return None
        if pos != self.pos:
            self.pos, self.since = pos, now
            return None
        return RESTED if now - self.since >= self.rest_s else None
