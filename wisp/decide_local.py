
from __future__ import annotations

import re

ASK = "ask"

                                                                    
_BENIGN = re.compile(
    r"^\s*(scroll(\s+(up|down|left|right))?|page\s+(up|down)|"
    r"next|previous|back|forward|search|find|zoom\s+(in|out)|"
    r"show|expand|collapse|tab|focus)\b", re.IGNORECASE)


def _words(text: str) -> set:
    return set(re.findall(r"\w+", (text or "").lower()))


def classify(question: str, text: str, expect: str = "") -> float | str:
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
