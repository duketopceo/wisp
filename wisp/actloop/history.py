"""What the run's own steps say about the screen: typing, scrolling, attempts.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

CHANGING = frozenset({"click", "type_text", "key", "launch", "scroll",
                      "press_el", "type_el", "focus_el"})
NOT_RUN = ("BLOCKED", "REFUS", "SKIP", "DRYRUN", "GUIDE", "STOPPED")
_DROPPED = tuple(x for x in NOT_RUN if x != "GUIDE")
_ENTER = frozenset({"enter", "return", "kp_enter"})
_SCROLL_KEYS = frozenset({
    "pageup", "pagedown", "pgup", "pgdn", "prior", "next", "home", "end",
    "up", "down", "left", "right", "arrowup", "arrowdown", "arrowleft",
    "arrowright", "space"})


@dataclass(frozen=True)
class History:
    typed: tuple = ()
    pending: tuple = ()
    activated: bool = False
    scrolled: bool = False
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


def _scrolls(tool: str, arg: str) -> bool:
    if tool in ("scroll", "focus_el"):
        return True
    if tool != "key":
        return False
    last = re.sub(r"[\s_-]", "", _parts(arg)[-1]).removeprefix("kp")
    return last in _SCROLL_KEYS


def _key_text(arg: str) -> str:
    *held, key = str(arg).split("+")
    if any(m.lower() != "shift" for m in held):
        return ""
    return " " if key.lower() == "space" else key if len(key) == 1 else ""


def _enters(tool: str, arg: str) -> bool:
    parts = _parts(arg)
    return tool == "key" and parts[-1] in _ENTER and "shift" not in parts


def _pieces(*texts) -> list:
    return [x for x in (flat(line) for text in texts
                        for line in re.split(r"[\r\n]", text)) if x]


def history(steps) -> History:
    typed, pending, keys = [], [], ""
    activated = scrolled = attempted = acted = False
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
        new = _pieces(text, keys)
        typed += new
        pending += new
        if new:
            activated = False
        if _scrolls(tool, arg):
            scrolled = True
        if not confirmed:
            continue
        if _enters(tool, arg):
            pending, activated = [], False
        elif tool == "type_text" and re.search(r"[\r\n]", arg):
            pending = _pieces(re.split(r"[\r\n]", arg)[-1])
            activated = False
        elif tool in ("click", "press_el") and pending:
            activated = True
    return History(
        tuple(typed), tuple(pending), activated, scrolled, attempted, acted,
        bool(results) and results[-1].startswith(_DROPPED),
        bool(results) and all(r.startswith("GUIDE") for r in results), last)
