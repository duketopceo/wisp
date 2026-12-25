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
_OFF = _rx(r"\bdisable\b|\b(turn|switch)\b.*\boff\b")
_ON = _rx(r"\benable\b|\b(turn|switch)\b.*\bon\b")
_VIEW = _rx(
    r"^(please\s+)?(scroll|expand|collapse|zoom)\b"
    r"|^(please\s+)?(show|hide|toggle)\b.*\b(panel|menu|sidebar|side bar"
    r"|toolbar)\b"
    r"|^(please\s+)?(go|navigate)\s+(back|forward)\b"
    r"|^(please\s+)?((go|skip)\s+to\s+the\s+)?(next|previous)\b(?!\s*up\b)"
    r"|^(please\s+)?(back|forward)\b(?!\s*up\b)")
_JOINED = _rx(r"[,;&+]|\b(and|then|also|plus)\b|[.!?]\s+\S")
_LABEL = _rx(r"\b(turn|switch)\s+(on|off)\b|\b(enable|disable|activate"
             r"|deactivate)\b")
_SUBMIT = frozenset(
    "add save ok okay submit send search go create apply done confirm post "
    "publish reply continue enter run insert update".split())
_OUTCOMES = (
    "delete|remove|send|save|submit|post|publish|reply|pay|buy|purchase|add|"
    "create|make|write|type|enter|install|uninstall|open|run|launch|start|"
    "rename|move|copy|paste|download|upload|email|message|book|order|cancel|"
    "archive|turn|enable|disable|mute|unmute|set|change|update|accept|"
    "decline|sign|log|share|print|search|find|select|check|uncheck|tick|"
    "untick|play|stop|pause|clear|empty|reset|apply|confirm|approve|join|"
    "leave|follow|unfollow|like|mark|subscribe|unsubscribe|checkout|agree|"
    "allow|block|report|rate|vote|pin")
_CHANGES = _rx(rf"\b({_OUTCOMES})\b")
_ENDS = _rx(rf"\b({_OUTCOMES}|close|quit|exit)\b")
_OPEN_VERBS = frozenset({"open", "launch", "start"})
_TOGGLE_VERBS = frozenset({"turn", "enable", "disable"})
_STOP = frozenset(_OUTCOMES.split("|")) | frozenset(
    "the and for from with into onto this that these those its your please "
    "show hide check turn switch open launch start load goto visit navigate "
    "focus bring close quit exit execute window app off new get put all "
    "a an to of in on up go at by is it my me i hey can you could would now "
    "wisp".split())
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def _clauses(goal: str) -> list:
    return [x.strip() for x in goal.split("\n") if x.strip()]


def view_only(goal: str) -> bool:
    return not _ENDS.search(goal) and all(
        _VIEW.search(x) and not _JOINED.search(x) for x in _clauses(goal))


def submit_like(name: str) -> bool:
    words = re.findall(r"\w+", name.casefold())
    return 0 < len(words) <= 3 and words[0] in _SUBMIT\
        and words[1:2] not in (["back"], ["forward"])


def closes_only(goal: str) -> bool:
    return bool(CLOSES.search(goal)) and not _CHANGES.search(goal)


def _words(text: str) -> set:
    found = re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())
    return {w for w in found if w not in _STOP}


def shares(name: str, goal: str) -> bool:
    mine, theirs = ({w for w in _words(x)
                     if len(w) >= (2 if _CJK.search(w) else 3)}
                    for x in (name, goal))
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

    Only open or switch-to goals and on or off goals ever qualify.
    named is (kind, text or element name) for each check.
    """
    off, on = bool(_OFF.search(goal)), bool(_ON.search(goal))
    opens = not (off or on) and bool(OPENS.search(goal))
    if off == on and not opens:
        return False
    verbs = {m.group(1).casefold() for m in _ENDS.finditer(goal)}
    if verbs - (_OPEN_VERBS if opens else _TOGGLE_VERBS)\
            or any(_JOINED.search(x) for x in _clauses(goal)):
        return False
    related = [(k, n.casefold()) for k, n in named
               if k != "gone" and shares(n, goal)
               and not (k == "shows" and _LABEL.search(n))]
    if off:
        return any(k == "off" or k == "shows"
                   and re.search(r"\b(off|disabled)\b", n)
                   for k, n in related)
    if on:
        return any(k == "selected" or k == "shows"
                   and re.search(r"\b(on|enabled)\b", n) for k, n in related)
    return covers(window, goal) and any(k != "off" for k, _ in related)
