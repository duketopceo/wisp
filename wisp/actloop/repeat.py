
REPEAT_FEEDBACK = ("You sent the same commands again and nothing on the "
                   "screen changed. Do something different: another "
                   "element, another key, or scroll to find it.")
STUCK_WHY = "the same commands ran three times and nothing changed"


class Tracker:
    def __init__(self):
        self._sig = None
        self._n = 0

    def note(self, lines, changed) -> str:
        sig = tuple(lines)
        if changed is None and sig:
            return ""                                        
        if not sig or changed:
            self._sig, self._n = None, 0
            return ""
        if sig == self._sig:
            self._n += 1
        else:
            self._sig, self._n = sig, 1
        if self._n >= 3:
            return "stuck"
        return "repeat" if self._n == 2 else ""
