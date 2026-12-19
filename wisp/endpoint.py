
DEFAULT_SILENCE_S = 2.5
SPEECH_LEVEL = 0.12                                               
MIN_SPEECH_S = 0.3                                                        
_MAX_DT = 0.5                                                             


def silence_seconds(cfg) -> float:
    raw = ((cfg or {}).get("audio") or {}).get("silence_s",
                                                str(DEFAULT_SILENCE_S))
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return DEFAULT_SILENCE_S


class SilenceEndpoint:
    def __init__(self, silence_s: float = DEFAULT_SILENCE_S,
                 speech_level: float = SPEECH_LEVEL,
                 min_speech_s: float = MIN_SPEECH_S):
        self.silence_s = silence_s
        self.speech_level = speech_level
        self.min_speech_s = min_speech_s
        self.speech_s = 0.0
        self.heard = False
        self.fired = False
        self._last = None
        self._quiet_since = None

    def feed(self, level: float, now: float) -> bool:
        dt = 0.0 if self._last is None else min(now - self._last, _MAX_DT)
        self._last = now
        if self.fired or self.silence_s <= 0:
            return False
        if level >= self.speech_level:
            self._quiet_since = None
            self.speech_s += dt
            if self.speech_s >= self.min_speech_s:
                self.heard = True
            return False
        if not self.heard:
            return False
        if self._quiet_since is None:
            self._quiet_since = now
        if now - self._quiet_since >= self.silence_s:
            self.fired = True
            return True
        return False
