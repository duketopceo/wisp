from __future__ import annotations

import threading
import time

from .. import settle

EARLY_DONE_P = 0.8
REPLAN_P = 0.6
QUIET_S = 1.0                                                      
MAX_DROPS = 2                                                        
ASK_WAIT_S = 15.0                                                  
REPLAN_DIFF = 0.02                                                                

REPLAN_FEEDBACK = ("The screen changed unexpectedly while your commands "
                   "were running (a popup, a dialog or a new page?), so "
                   "the rest of that reply was dropped. Look at the "
                   "screen and plan again.")
EARLY_SUMMARY = "finished (the screen shows the task is done)"


def _on(cfg, section, key, default="false") -> bool:
    raw = ((cfg or {}).get(section) or {}).get(key, default)
    return str(raw).strip().lower() in ("true", "1", "yes", "on")


def early_done_on(cfg) -> bool:
    return _on(cfg, "act", "early_done")


def replan_watch_on(cfg) -> bool:
    return _on(cfg, "act", "replan_watch", "true")


def replan_armed(cfg, dec) -> bool:
    if not replan_watch_on(cfg):
        return False
    local_only = getattr(dec, "local_only", None)
    try:
        return not (callable(local_only) and local_only(cfg))
    except Exception:                                          
        return False


def risk_check_on(cfg) -> bool:
    return _on(cfg, "decider", "risk_check")


def shot_url(shot_fn):
    try:
        res = str(shot_fn() or "")
        if not res.startswith("SHOT "):
            return None
        import pathlib
        from ..tools.system import model_image
        return model_image(pathlib.Path(res[5:].strip()))
    except Exception:                                       
        return None


def _p(verdict):
    p = getattr(verdict, "p", None)
    if isinstance(p, bool) or not isinstance(p, (int, float)) or p != p:
        return None
    return float(p)


class EarlyDone:

    def __init__(self, ask, base):
        self.base = base
        self._box: dict = {}
        self._t = threading.Thread(target=self._run, args=(ask,),
                                   daemon=True, name="early-done")

    def start(self):
        self._t.start()
        return self

    def _run(self, ask):
        try:
            self._box["v"] = ask()
        except Exception:
            self._box["v"] = None

    def hit(self) -> bool:
        v = self._box.get("v")
        p = _p(v)
        return v is not None and bool(getattr(v, "ok", False))\
            and p is not None and p >= EARLY_DONE_P

    def unchanged(self, fresh) -> bool:
        if self.base is None or fresh is None:
            return False
        return settle.frame_diff(self.base, fresh) < settle.SETTLE_DIFF


class ReplanWatch:

    def __init__(self, frame, ask, clock, *, quiet_s: float = QUIET_S,
                 diff: float = REPLAN_DIFF,
                 poll_s: float = settle.SETTLE_POLL_S,
                 stopped=None, drops=None, armed: bool = True):
        self.frame, self.ask, self.clock = frame, ask, clock
        self.quiet_s, self.diff, self.poll_s = quiet_s, diff, poll_s
        self.stopped = stopped or (lambda: False)
        self.drops = drops if drops is not None else {"n": 0}
        self.armed = armed
        self.base = None
        self.last = 0.0
        self._due = 0.0

    def _off(self) -> bool:
        return not self.armed or self.drops.get("n", 0) >= MAX_DROPS

    def dispatched(self):
        if self._off():
            self.base = None
            return
        self.last = self.clock()
        self.base = self.frame()
        self._due = self.last + self.poll_s

    def disarm(self):
        self.base = None

    def _ask(self, cur):
        box: dict = {}

        def run():
            try:
                box["v"] = self.ask(cur)
            except Exception as e:
                box["e"] = e

        t = threading.Thread(target=run, daemon=True, name="replan-ask")
        t.start()
        end = time.monotonic() + ASK_WAIT_S
        while t.is_alive():
            if self.stopped():
                return "stop"
            if time.monotonic() >= end:
                raise TimeoutError("replan ask hung")
            t.join(0.02)
        if "e" in box:
            raise box["e"]
        return box.get("v")

    def poll(self) -> bool:
        if self._off():
            self.base = None
        if self.base is None:
            return False
        now = self.clock()
        if now < self._due:
            return False
        self._due = now + self.poll_s
        cur = self.frame()
        if cur is None:
            return False
        if now - self.last <= self.quiet_s:
            self.base = cur                                         
            return False
        if settle.frame_diff(self.base, cur) < self.diff:
            return False
        try:
            got = self._ask(cur)
        except Exception:                              
            return self._drop()
        if got == "stop":
            return False                                              
        p = _p(got)
        if p is None or p >= REPLAN_P:
            return self._drop()
        self.base = cur                                           
        return False

    def _drop(self) -> bool:
        self.drops["n"] = self.drops.get("n", 0) + 1
        return True
