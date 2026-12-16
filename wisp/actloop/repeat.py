"""Repeat detection: the same command lines with no change on screen.

One `note` per model turn. The first turn with a given set of lines is
free, a second identical no-change turn gets feedback, a third is
`stuck` and ends the run as a failure (like STALLED). A turn whose
screen changed, or whose lines differ, starts the count again.
"""

REPEAT_FEEDBACK = ("You sent the same commands again and nothing on the "
                   "screen changed. Do something different: another "
                   "element, another key, or scroll to find it.")
STUCK_WHY = "the same commands ran three times and nothing changed"


class Tracker:
    def __init__(self):
        self._sig = None
        self._n = 0

    def note(self, lines, changed) -> str:
        """"" | "repeat" | "stuck". `changed` is True when the screen
        reacted this turn, False when it did not, None when it could not
        be read (no evidence either way: it neither counts nor resets)."""
        sig = tuple(lines)
        if changed is None and sig:
            return ""                # no evidence either way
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
