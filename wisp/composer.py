import time

TAP_S = 0.25                                                    
DOUBLE_S = 0.35                                           
DEFAULT_FALLBACK = "SUPER + SHIFT + SPACE"


def _section(cfg) -> dict:
    return (cfg or {}).get("composer", {}) or {}


def enabled(cfg) -> bool:
    return str(_section(cfg).get("enabled", "true")).strip().lower()\
        != "false"


class TapDetector:

    def __init__(self):
        self.reset()

    def reset(self):
        self._down = None                                     
        self._tap_end = None                                           

    def feed(self, phase: str, now: float, talk_held: bool = False) -> bool:
        if talk_held:
            self.reset()
            return False
        if phase == "down":
            if self._down is None:                                    
                self._down = now
            return False
        if phase != "up" or self._down is None:
            return False
        held = now - self._down
        started = self._down
        self._down = None
        if held >= TAP_S:                                                
            self._tap_end = None
            return False
        if self._tap_end is not None and started - self._tap_end <= DOUBLE_S:
            self._tap_end = None
            return True
        self._tap_end = now
        return False


_DETECTOR = TapDetector()


def reset():
    _DETECTOR.reset()


def handle_tap(cfg, phase: str, now: float | None = None,
               talk_held: bool = False) -> bool:
    if not enabled(cfg):
        return False
    if phase == "open":
        return True
    return _DETECTOR.feed(phase, time.monotonic() if now is None else now,
                          talk_held)


def install(cfg, runner: list, hypr_mod) -> dict:
    if not enabled(cfg):
        return {"mode": "none", "chord": "", "error": "disabled"}
    err = ""
    made = []
    try:
        for phase in ("down", "up"):
            made.append(hypr_mod.bind(
                "CONTROL", list(runner) + ["tap", phase], lone=True,
                non_consuming=True, release=(phase == "up")))
        return {"mode": "double-ctrl", "chord": "CONTROL", "error": ""}
    except Exception as e:
        err = str(e)
        for h in made:                                                    
            try:
                hypr_mod.unbind(h)
            except Exception:
                pass
    chord = str(_section(cfg).get("fallback_chord", DEFAULT_FALLBACK)).strip()
    if chord:
        try:
            hypr_mod.bind(chord, list(runner) + ["tap", "open"])
            return {"mode": "chord", "chord": chord, "error": err}
        except Exception as e:
            err = f"{err}; {e}"
    return {"mode": "none", "chord": "", "error": err}
