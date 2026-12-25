"""Screen change detection.

changed_box() and is_caret() are adapted from src/frame.rs of
lymvista/DeskDive (commit 6a9a532), used under the MIT License; see
THIRD_PARTY_NOTICES.md.
"""
from __future__ import annotations

import re
import subprocess
import time

                                                                          
SETTLE_POLL_S = 0.3
GRIM_SCALE = 0.05

                                                                        
SETTLE_DIFF = 0.005

                                                                        
SETTLE_WINDOW_S = 0.9


def frame_diff(a: bytes, b: bytes) -> float:
    if not a or not b or len(a) != len(b):
        return 1.0
    return sum(abs(x - y) for x, y in zip(a, b)) / (255.0 * len(a))


class SettleWatch:

    poll_s = SETTLE_POLL_S

    def __init__(self, frame, *, window_s: float = SETTLE_WINDOW_S,
                 threshold: float = SETTLE_DIFF):
        self.frame = frame
        self.window_s, self.threshold = window_s, threshold
        self.prev = None
        self.changed = False
        self.quiet_since = None

    def poll(self, now: float) -> bool:
        cur = self.frame()
        if cur is None:
            return False
        prev, self.prev = self.prev, cur
        if prev is None:
            return False
        if frame_diff(prev, cur) >= self.threshold:
            self.changed = True
            self.quiet_since = None
            return False
        if not self.changed:
            return False
        if self.quiet_since is None:
            self.quiet_since = now
        return now - self.quiet_since >= self.window_s


def wait_changed(after, timeout_s: float, *, frame=None, sleep=None,
                 clock=None, check=None, threshold: float = SETTLE_DIFF,
                 poll_s: float = SETTLE_POLL_S):
    frame = frame or grim_frame
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    if after is None:
        return None
    end = clock() + max(0.0, timeout_s)
    seen = False
    while True:
        if check is not None:
            check()
        cur = frame()
        if cur is not None:
            seen = True
            if frame_diff(after, cur) >= threshold:
                return True
        if clock() >= end:
            return False if seen else None
        sleep(poll_s)


_PPM = re.compile(rb"P6\s+(\d+)\s+(\d+)\s+255\s")


def _gray(ppm: bytes) -> bytes | None:
    m = _PPM.match(ppm)
    if not m:
        return None
    n = int(m.group(1)) * int(m.group(2)) * 3
    px = ppm[m.end():m.end() + n]
    if not n or len(px) < n:
        return None
    return bytes((px[i] + px[i + 1] + px[i + 2]) // 3
                 for i in range(0, n, 3))


CARET_MAX_WIDTH = 3
CARET_MIN_HEIGHT = 6
CARET_MAX_HEIGHT = 48


def changed_box(a: bytes, b: bytes, width: int, area: tuple) -> tuple | None:
    x0, y0, x1, y1 = area
    found = None
    for y in range(y0, y1):
        start, end = (y * width + x0) * 3, (y * width + x1) * 3
        old, new = a[start:end], b[start:end]
        if old == new:
            continue
        diff = int.from_bytes(old, "big") ^ int.from_bytes(new, "big")
        last = len(old) - 1
        left = x0 + (last - (diff.bit_length() - 1) // 8) // 3
        right = x0 + (last - ((diff & -diff).bit_length() - 1) // 8) // 3 + 1
        if found is None:
            found = (left, y, right, y + 1)
        else:
            found = (min(found[0], left), found[1],
                     max(found[2], right), y + 1)
    return found


def is_caret(a: bytes, b: bytes, width: int, box: tuple) -> bool:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if not (w <= CARET_MAX_WIDTH and CARET_MIN_HEIGHT <= h <= CARET_MAX_HEIGHT
            and h >= w * 3):
        return False
    columns, total = set(), 0
    for y in range(y0, y1):
        in_row = 0
        for x in range(x0, x1):
            i = (y * width + x) * 3
            if a[i:i + 3] != b[i:i + 3]:
                in_row += 1
                columns.add(x)
        if in_row * 2 < w:
            return False
        total += in_row
    return len(columns) == w and total * 4 >= w * h * 3


def grim_rgb(region: tuple | None, scale: float) -> tuple | None:
    cmd = ["grim", "-s", str(scale), "-t", "ppm"]
    if region:
        cmd += ["-g", f"{region[0]},{region[1]} {region[2]}x{region[3]}"]
    cmd.append("-")
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    m = _PPM.match(r.stdout) if r.returncode == 0 else None
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    px = r.stdout[m.end():m.end() + w * h * 3]
    if not px or len(px) < w * h * 3:
        return None
    if not region:
        from . import points
        mons = points.monitors()
        region = points.logical_bbox(mons) if mons else\
            (0, 0, round(w / scale), round(h / scale))
    return w, h, px, tuple(region)


def grim_frame(window: dict | None = None) -> bytes | None:
    cmd = ["grim", "-s", str(GRIM_SCALE), "-t", "ppm"]
    try:
        at, size = window["at"], window["size"]
        cmd += ["-g", f"{int(at[0])},{int(at[1])} {int(size[0])}x{int(size[1])}"]
    except (TypeError, KeyError, IndexError, ValueError):
        pass
    cmd.append("-")
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return _gray(r.stdout) if r.returncode == 0 else None
