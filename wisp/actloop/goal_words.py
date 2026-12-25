"""What the user's words allow a check to prove.

Code reads the goal, not a model. Every rule only narrows what counts.
"""
from __future__ import annotations

import re
import unicodedata


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I | re.M)


OPENS = _rx(r"\b(open|launch|start|load|go|goto|visit|navigate|focus|bring"
            r"|switch(?!\s+(?:on|off)\b))\b")
SHOWS = _rx(r"\bshow\b")
ACTS = _rx(r"\b(send|save|submit|post|publish|reply|pay|buy|purchase|run"
           r"|execute|play)\b|^\s*(email|message|text)\b")
CLOSES = _rx(r"\b(close|quit|exit)\b")
THIS_WINDOW = _rx(r"\b(this|that|the current)\s+(window|one|document|tab)\b"
                  r"|\b(close|quit|exit)\s+(it|this|that)\b")
_OFF = _rx(r"\b(disable|uncheck|untick|mute)\b|\b(turn|switch)\b.*\boff\b")
_ON = _rx(r"\b(enable|unmute|tick)\b|\b(turn|switch)\b.*\bon\b")
_VIEW = _rx(
    r"\b(scroll|expand|collapse|zoom)\b"
    r"|\b(show|hide|toggle)\b.*\b(panel|menu|sidebar|side bar|toolbar)\b"
    r"|\b(go|navigate)\s+(back|forward)\b"
    r"|\b(next|previous)\s+(page|tab|slide|view|screen|item)\b"
    r"|^\s*(back|forward|next|previous)\b(?!\s*up\b)"
    r"|\b(go|skip)\s+to\s+the\s+(next|previous)\b")
_OUTCOMES = (
    "delete|remove|send|save|submit|post|publish|reply|pay|buy|purchase|add|"
    "create|make|write|type|enter|install|uninstall|open|run|launch|start|"
    "rename|move|copy|paste|download|upload|email|message|book|order|cancel|"
    "archive|turn|enable|disable|mute|unmute|set|change|update|accept|"
    "decline|sign|log|share|print|search|find|select|check|uncheck|tick|"
    "untick|play|stop|pause|clear|empty|reset|apply|confirm|approve|join|"
    "leave|follow|like|mark")
_CHANGES = _rx(rf"\b({_OUTCOMES})\b")
_ENDS = _rx(rf"\b({_OUTCOMES}|close|quit|exit)\b")
_STOP = frozenset(_OUTCOMES.split("|")) | frozenset(
    "the and for from with into onto this that these those its your please "
    "show hide check turn switch open launch start load goto visit navigate "
    "focus bring close quit exit execute window app off new get put all".split())
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def view_only(goal: str) -> bool:
    return bool(_VIEW.search(goal)) and not _ENDS.search(goal)


def closes_only(goal: str) -> bool:
    return bool(CLOSES.search(goal)) and not _CHANGES.search(goal)


def _words(text: str) -> set:
    found = re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())
    return {w for w in found if w not in _STOP
            and len(w) >= (2 if _CJK.search(w) else 3)}


def shares(name: str, goal: str) -> bool:
    mine, theirs = _words(name), _words(goal)
    return bool(mine & theirs) or any(
        a in b or b in a for a in mine for b in theirs
        if _CJK.search(a) and _CJK.search(b))


def covers(window: str, goal: str) -> bool:
    """Whether the window's title or app has every word the goal names."""
    wanted = _words(goal)
    have = _words(window)
    return bool(wanted) and all(
        w in have or _CJK.search(w) and any(w in h or h in w for h in have
                                            if _CJK.search(h))
        for w in wanted)


def already_met(goal: str, named: list, window: str) -> bool:
    """Whether checks that hold with nothing done answer this goal.

    named is (kind, text or element name) for each check.
    """
    if ACTS.search(goal):
        return False
    related = [(k, n.casefold()) for k, n in named
               if k != "gone" and shares(n, goal)]
    if _OFF.search(goal):
        return any(k == "off" or k == "shows"
                   and re.search(r"\b(off|disabled)\b", n)
                   for k, n in related)
    if _ON.search(goal):
        return any(k == "selected" or k == "shows"
                   and re.search(r"\b(on|enabled)\b", n) for k, n in related)
    if OPENS.search(goal) and not covers(window, goal):
        return False
    return any(k != "off" for k, _ in related)
