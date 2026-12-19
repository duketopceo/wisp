import time

TAP_S = 0.4                                                      
DOUBLE_S = 0.45                                            
MAX_LATCH_S = 120.0                                                   


def enabled(cfg) -> bool:
    v = ((cfg or {}).get("handsfree", {}) or {}).get("enabled", "false")
    return str(v).strip().lower() == "true"


class Tracker:

    def __init__(self):
        self.latched = False
        self._pending = False                                               
        self._down = None                                         
        self._tap_end = None                                        
        self._latched_at = 0.0
        self._swallow = False                                                

    def reset(self):
        self.__init__()

    def decide(self, phase: str, now: float):
        if self.latched and now - self._latched_at > MAX_LATCH_S:
            self.reset()
        if phase == "start":
            self._down = now
            if self.latched:
                self.latched = False
                self._swallow = True
                self._tap_end = None
                return "stop"                                     
            if self._tap_end is not None and now - self._tap_end <= DOUBLE_S:
                self._pending = True
            return "start"
        if phase == "stop":
            held = now - self._down if self._down is not None else TAP_S
            self._down = None
            if self._swallow:
                self._swallow = False
                return None
            if self._pending:
                self._pending = False
                self._tap_end = None
                self.latched = True
                self._latched_at = now
                return None                                    
            if held < TAP_S:
                self._tap_end = now
            else:
                self._tap_end = None
            return "stop"
        return phase


_TRACKER = Tracker()


def intercept(cfg, phase: str, now: float | None = None):
    if phase not in ("start", "stop") or not enabled(cfg):
        return None
    out = _TRACKER.decide(phase, time.monotonic() if now is None else now)
    return out or ""


def interrupted():
    _TRACKER.reset()


def latched() -> bool:
    return _TRACKER.latched
