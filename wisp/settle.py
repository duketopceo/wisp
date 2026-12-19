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
