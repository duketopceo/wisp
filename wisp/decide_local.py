"""Offline heuristic for the typed decider (U5, KTD4).

Used when there is no model key (or `[decider] enabled = "false"`). It
answers only what it can classify with certainty and returns "ask" for
everything else, so the caller falls back to its fail-closed default:
step not done, replan means stop, risk means ask. It never invents a
confident "yes".
"""

from __future__ import annotations

import re

ASK = "ask"

# a click or keystroke on one of these is harmless to repeat or undo
_BENIGN = re.compile(
    r"^\s*(scroll(\s+(up|down|left|right))?|page\s+(up|down)|"
    r"next|previous|back|forward|search|find|zoom\s+(in|out)|"
    r"show|expand|collapse|tab|focus)\b", re.IGNORECASE)


def _words(text: str) -> set:
    return set(re.findall(r"\w+", (text or "").lower()))


def classify(question: str, text: str, expect: str = "") -> float | str:
    """A probability in [0, 1], or "ask" when this heuristic cannot tell.

    risk          1.0 for a name the policy floor calls risky, 0.1 for a
                  small benign vocabulary, "ask" otherwise.
    step_done     0.8 when every word of `expect` is on screen, else "ask".
    needs_replan  always "ask": only a model can judge a changed screen."""
    text = str(text or "")
    if question == "risk":
        if not text.strip():
            return ASK
        from . import policy
        if policy.floor_risky(text):
            return 1.0
        if _BENIGN.match(text):
            return 0.1
        return ASK
    if question == "step_done":
        want = _words(expect)
        if want and want <= _words(text):
            return 0.8
        return ASK
    return ASK
