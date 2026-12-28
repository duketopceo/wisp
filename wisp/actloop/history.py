"""What the run's own steps say about the screen: typing, scrolling, attempts.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

CHANGING = frozenset({"click", "type_text", "key", "launch", "scroll",
                      "press_el", "type_el", "focus_el"})
NOT_RUN = ("BLOCKED", "REFUS", "SKIP", "DRYRUN", "GUIDE", "STOPPED")
DROPPED = tuple(x for x in NOT_RUN if x != "GUIDE")
_ENTER = frozenset({"enter", "return", "kp_enter"})
_LINE_DROPS = frozenset({"ctrl+c", "ctrl+u", "control+c", "control+u"})
_PAGE_KEYS = frozenset({"pageup", "pagedown", "pgup", "pgdn", "prior", "next"})
_CARET_KEYS = frozenset({
    "home", "end", "up", "down", "left", "right", "arrowup", "arrowdown",
    "arrowleft", "arrowright", "space"})


@dataclass(frozen=True)
class History:
    typed: tuple = ()
    pending: tuple = ()
    pressed: bool = False
    submitted: bool = False
    scrolled: bool = False
    unseen: bool = False
    attempted: bool = False
    acted: bool = False
    dropped: bool = False
    guide_only: bool = False
    last: dict | None = None


def flat(text) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text)).split()).casefold()


def ran(step: dict) -> bool:
    return step.get("tool") in CHANGING\
        and not str(step.get("result") or "").startswith(NOT_RUN)


def _parts(arg: str) -> list:
    return str(arg).lower().split("+")


def _scrolls(tool: str, arg: str, in_field: bool) -> bool:
    if tool == "scroll":
        return True
    if tool != "key":
        return False
    last = re.sub(r"[\s_-]", "", _parts(arg)[-1]).removeprefix("kp")
    return last in _PAGE_KEYS or last in _CARET_KEYS and not in_field


def _key_text(arg: str) -> str:
    *held, key = str(arg).split("+")
    if any(m.lower() != "shift" for m in held):
        return ""
    return " " if key.lower() == "space" else key if len(key) == 1 else ""


def _enters(tool: str, arg: str) -> bool:
    parts = _parts(arg)
    return tool == "key" and parts[-1] in _ENTER and "shift" not in parts


def _line_so_far(line: str, tool: str, arg: str) -> str:
    """The line being typed, as this action finds it."""
    if tool in ("click", "press_el", "focus_el", "launch")\
            or _enters(tool, arg):
        return ""
    if tool == "key":
        if arg.lower() in _LINE_DROPS:
            return ""
        if arg.lower() == "backspace":
            return line[:-1]
    return line


def _pieces(*texts) -> list:
    return [x for x in (flat(line) for text in texts
                        for line in re.split(r"[\r\n]", text)) if x]


def history(steps) -> History:
    typed, pending, keys, line = [], [], "", ""
    element = None
    pressed = submitted = scrolled = unseen = False
    attempted = acted = in_field = False
    last = None
    results = []
    for step in steps:
        tool, arg = step.get("tool"), str(step.get("arg") or "")
        if tool not in CHANGING:
            continue
        attempted = True
        results.append(str(step.get("result") or ""))
        did = ran(step)
        if did:
            acted, last = True, step
        confirmed = did\
            and (step.get("progress") or {}).get("changed") is True
        text = ""
        if tool == "type_text":
            text = arg
        elif tool == "type_el":
            text = arg.partition(" ")[2]
        key = _key_text(arg) if tool == "key" else ""
        keys = keys + key if key else ""
        before = line
        if did:
            line = _line_so_far(line, tool, arg)
            if tool == "type_el":
                named = arg.partition(" ")[0]
                line = line if named == element else ""
                element = named
            elif tool not in ("type_text", "key"):
                element = None
        # One command can be typed in several actions, and Tab stays part of
        # it: a shell completes the word, and a false "done" is worse than a
        # result that is not confirmed.
        edited = tool == "key" and arg.lower() == "backspace"\
            and line != before
        whole = line + text + key if text or key or edited else ""
        new = list(dict.fromkeys(_pieces(text, keys, whole)))
        if did and whole:
            line = re.split(r"[\r\n]", whole)[-1]
        typed += new
        pending += new
        if new:
            pressed = submitted = False
        if _scrolls(tool, arg, in_field):
            scrolled = unseen = True
        in_field = did and (tool in ("type_text", "type_el")
                            or bool(step.get("field")))
        if not confirmed:
            continue
        if _enters(tool, arg):
            pending, pressed, submitted, unseen = [], False, False, False
        elif tool == "type_text" and re.search(r"[\r\n]", arg):
            pending = _pieces(re.split(r"[\r\n]", arg)[-1])
            pressed = submitted = unseen = False
        elif tool in ("click", "press_el"):
            pressed = bool(pending)
            if step.get("submit"):
                submitted, unseen = bool(pending), False
    return History(
        tuple(typed), tuple(pending), pressed, submitted, scrolled, unseen,
        attempted, acted,
        bool(results) and results[-1].startswith(DROPPED),
        bool(results) and all(r.startswith("GUIDE") for r in results), last)
