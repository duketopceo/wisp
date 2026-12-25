"""Proof before done: the checks a `done` command names, judged by code.

The idea that code and not the model decides a `done`, by checking the window
now against what it showed before the task, is adapted from `holds` and the
before-state comparison in src/pilot.py of TerpPilot
(https://github.com/OnlyTerp/terppilot, commit bab9fb3), Apache License 2.0;
see THIRD_PARTY_NOTICES.md. This file is changed: it was rewritten for Wisp's
window text, element table and command grammar.

Every doubt ends as "not proven". An unreadable or partial read, an unknown
element state, or text that Wisp typed itself never counts for a check.
"""
from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass

from .. import elements, window_text

PROVEN, ALREADY, UNPROVEN, RETRY = "proven", "already", "unproven", "retry"
MAX_REFUSALS = 2

ASK_CHECKS = ("done needs a check. Finish with what the screen shows now, for "
              'example done shows "text" "what happened", or #N selected, '
              '#N value "text", gone "text" or changed.')
REFUSED = ("done not proven: {why}. Carry on, or finish with a check that "
           "shows what changed.")
NOTHING_NEEDED = "nothing was needed, it was already that way."

_CHANGING = frozenset({"click", "type_text", "key", "launch", "scroll",
                       "press_el", "type_el", "focus_el"})
_NOT_RUN = ("BLOCKED", "REFUS", "SKIP", "DRYRUN", "GUIDE", "STOPPED")
_ENTER = frozenset({"enter", "return", "kp_enter"})
_OPEN_GOAL = re.compile(
    r"\b(open|run|launch|start|load|go|goto|visit|navigate|play|execute)\b",
    re.I)
_SEND_GOAL = re.compile(
    r"\b(send|save|submit|post|publish|reply|pay|buy|purchase)\b", re.I)
_OWN_WINDOW = re.compile(r"wisp|quickshell", re.I)
_WORD_EDGE = re.compile(r"[0-9a-z\u00c0-\u024f\u0370-\u04ff]")


class Reader:

    def __init__(self, cfg):
        self.cfg = cfg

    def windows(self):
        from .. import hypr, platform
        if not platform.uses_hypr():
            return None
        try:
            return frozenset(str(c["address"])
                             for c in hypr.query("clients") or [])
        except (hypr.HyprError, KeyError, TypeError):
            return None

    def active(self) -> dict:
        from .. import hypr, platform
        if not platform.uses_hypr():
            return {}
        try:
            win = hypr.query("activewindow") or {}
            return {"id": win.get("address"), "title": win.get("title") or "",
                    "app": win.get("class") or ""}
        except (hypr.HyprError, AttributeError):
            return {}

    def text(self, win: dict):
        return window_text.collect(
            self.cfg, window={"class": win.get("app"),
                              "title": win.get("title")},
            cua=lambda _w: "", which=lambda _name: None)

    def elements(self):
        return elements.read_table(0)

    def shown(self):
        return None


def _flat(text) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text)).split()).casefold()


def _bounded(needle: str) -> re.Pattern:
    pre = r"(?<!\w)" if _WORD_EDGE.match(needle[0]) else ""
    post = r"(?!\w)" if _WORD_EDGE.match(needle[-1]) else ""
    return re.compile(pre + re.escape(needle) + post)


def _has(lines, needle: str) -> bool:
    rx = _bounded(needle)
    return any(rx.search(line) for line in lines)


def _overlaps(needle: str, typed: str) -> bool:
    if needle in typed:
        return True
    if len(typed) < 3:
        return bool(_bounded(typed).search(needle))
    return typed in needle


@dataclass(frozen=True)
class Page:
    ok: bool = False
    lines: tuple = ()
    partial: bool = True


@dataclass(frozen=True)
class Snap:
    title: str
    page: Page
    table: object


@dataclass(frozen=True)
class History:
    typed: tuple = ()
    pending: tuple = ()
    scrolled: bool = False
    scrolled_ever: bool = False
    acted: bool = False
    last: dict | None = None


@dataclass(frozen=True)
class Found:
    holds: bool | None
    new: bool | None = None
    why: str = ""


@dataclass(frozen=True)
class Verdict:
    outcome: str
    text: str = ""


def _ran(step: dict) -> bool:
    return step.get("tool") in _CHANGING\
        and not str(step.get("result") or "").startswith(_NOT_RUN)


def _key_text(arg: str) -> str:
    *held, key = str(arg).split("+")
    if any(m.lower() != "shift" for m in held):
        return ""
    return " " if key.lower() == "space" else key if len(key) == 1 else ""


def _submits(tool: str, arg: str) -> bool:
    if tool in ("click", "press_el"):
        return True
    parts = str(arg).lower().split("+")
    return tool == "key" and parts[-1] in _ENTER and "shift" not in parts


def history(steps) -> History:
    typed, pending, keys = [], [], ""
    scrolled = scrolled_ever = acted = False
    last = None
    for step in steps:
        tool, arg = step.get("tool"), str(step.get("arg") or "")
        if tool not in _CHANGING:
            continue
        if _ran(step):
            acted, last = True, step
        text = ""
        if tool == "type_text":
            text = arg
        elif tool == "type_el":
            text = arg.partition(" ")[2]
        key = _key_text(arg) if tool == "key" else ""
        keys = keys + key if key else ""
        new = [_flat(x) for x in (text, keys) for x in x.split("\n")]
        new = [x for x in new if x]
        typed += new
        pending += new
        if tool == "scroll":
            scrolled = scrolled_ever = True
        elif _ran(step) and _submits(tool, arg)\
                and (step.get("progress") or {}).get("changed") is True:
            pending, scrolled = [], False
    return History(tuple(typed), tuple(pending), scrolled, scrolled_ever,
                   acted, last)


def _table_ok(table) -> bool:
    return table is not None and not table.truncated\
        and table.reason in ("", "no_actionable_elements")


def _private(row) -> bool:
    return row.value == elements.REDACTED\
        or elements._sensitive(row.name, row.role)


def _alike(table, row) -> list:
    return [r for r in table.rows
            if r.role == row.role and r.name == row.name]


def _intersect(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2]\
        and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


class Proof:

    def __init__(self, task: str, user_request: str, reader):
        self.goal = f"{task}\n{user_request or ''}"
        self.reader = reader
        self.start = None
        self.base: dict = {}
        self._started = False
        self._shown = None
        self._asked = False
        self._last_try = None
        self._refusals = 0

    def observe(self) -> None:
        t0 = time.monotonic()
        try:
            if not self._started:
                self._started = True
                self.start = self.reader.windows()
            self._shown = self.reader.shown()
            win = self.reader.active()
            wid = win.get("id")
            if not wid or wid in self.base or self._absent(wid):
                return
            self.base[wid] = Snap(win.get("title") or "", *self._read(win))
        except Exception:
            return
        self._trace("proof_baseline", {"windows": len(self.base)},
                    int((time.monotonic() - t0) * 1000))

    def _trace(self, step: str, data: dict, ms: int = 0) -> None:
        try:
            from .. import trace
            trace.emit(trace.current(), step, "act", data, ms)
        except Exception:
            pass

    def _absent(self, wid) -> bool:
        return self.start is not None and wid not in self.start

    def _page(self, win: dict) -> Page:
        if _OWN_WINDOW.search(str(win.get("app") or "")):
            return Page()
        got = self.reader.text(win)
        if got.source != window_text.ATSPI:
            return Page()
        lines = tuple(x for x in map(_flat, got.text.split("\n")) if x)
        return Page(True, lines, got.partial)

    def _read(self, win: dict) -> tuple:
        page, table = self._page(win), self.reader.elements()
        if self.reader.active().get("id") != win.get("id"):
            return Page(), None
        return page, table

    def _now(self) -> tuple:
        try:
            win = self.reader.active()
            if not win.get("id"):
                return {}, Page(), None
            return (win, *self._read(win))
        except Exception:
            return {}, Page(), None

    def judge(self, checks, steps, shown) -> Verdict:
        past = history(steps)
        shown = shown or self._shown
        if not checks:
            first, self._asked = not self._asked, True
            if first:
                return Verdict(RETRY, ASK_CHECKS)
            return self._unproven("no check was given", past)
        now = self._now()
        found = [self._check(c, past, shown, now) for c in checks]
        bad = [(i, f.why) for i, f in enumerate(found) if f.holds is not True]
        if not bad and all(c[0] == "selected" for c in checks)\
                and _OPEN_GOAL.search(self.goal):
            bad = [(0, "only shows a selection, not that anything was "
                       "opened or run")]
        if not bad and past.acted and not any(f.new for f in found):
            bad = [(i, f.why or "was already true when the task began")
                   for i, f in enumerate(found)]
        self._trace("proof", {
            "checks": [c[0] for c in checks],
            "holds": [f.holds for f in found], "new": [f.new for f in found],
            "passed": not bad})
        if not bad:
            if past.acted or any(f.new for f in found):
                return Verdict(PROVEN)
            return Verdict(ALREADY, NOTHING_NEEDED)
        key = (tuple(checks), len(steps))
        if key == self._last_try or self._refusals >= MAX_REFUSALS:
            return self._unproven("; ".join(dict.fromkeys(
                f"the check {why}" for _, why in bad)), past)
        self._last_try = key
        self._refusals += 1
        return Verdict(RETRY, REFUSED.format(why="; ".join(
            f"check {i + 1} ({self._label(checks[i], past, shown)}) {why}"
            for i, why in bad)))

    def _unproven(self, why: str, past: History) -> Verdict:
        lead = "I could not confirm the result" if past.acted\
            else "I could not confirm that, and I changed nothing"
        return Verdict(UNPROVEN, f"{lead}: {why}. Check before asking again.")

    def _label(self, check, past: History, shown) -> str:
        kind, el, text = check
        ref = f"#{el} " if el is not None else ""
        if kind in ("selected", "changed"):
            return ref + kind
        needle = _flat(text)
        row = self._row(shown, el)
        if (row is not None and _private(row))\
                or any(_overlaps(needle, t) for t in past.typed)\
                or elements._sensitive(needle, ""):
            return f"{ref}{kind} {elements.REDACTED}"
        return f'{ref}{kind} "{elements.sanitize(text, 60)}"'

    @staticmethod
    def _row(table, el):
        for r in getattr(table, "rows", None) or ():
            if r.n == el:
                return r
        return None

    def _check(self, check, past, shown, now) -> Found:
        kind, el, text = check
        if kind == "changed":
            return self._changed(past, now)
        if kind == "shows":
            return self._shows(_flat(text), past, now)
        if kind == "gone":
            return self._gone(_flat(text), past, now)
        return self._element(kind, el, text, past, shown, now)

    def _shows(self, needle, past, now) -> Found:
        win, page, _ = now
        if any(_overlaps(needle, t) for t in past.pending):
            return Found(None, why="matches text I typed that was never "
                                   "submitted")
        if not page.ok:
            return Found(None, why="needs window text I could not read")
        lines = page.lines
        for t in past.pending:
            lines = [_bounded(t).sub(" ", line) for line in lines]
        if not _has(lines, needle):
            return Found(None if page.partial else False,
                         why="does not hold now")
        wid = win["id"]
        if self._absent(wid):
            return Found(True, True)
        snap = self.base.get(wid)
        if snap is None or not snap.page.ok:
            return Found(True, why="has no reading from before to compare")
        if _has(snap.page.lines, needle):
            return Found(True, False, "was already true when the task began")
        if snap.page.partial or past.scrolled:
            return Found(True, why="may have been there, out of view, before")
        return Found(True, True)

    def _gone(self, needle, past, now) -> Found:
        win, page, _ = now
        if not page.ok or page.partial:
            return Found(None, why="needs a full read of the window")
        if _has(page.lines, needle):
            return Found(False, why="does not hold now")
        wid = win["id"]
        if self._absent(wid):
            return Found(True, False, "was already true when the task began")
        snap = self.base.get(wid)
        if snap is None or not snap.page.ok\
                or snap.title != (win.get("title") or ""):
            return Found(None, why="is about a different view than the one "
                                   "at the start")
        if past.scrolled_ever:
            return Found(None, why="may only be scrolled out of view")
        if _has(snap.page.lines, needle):
            return Found(True, True)
        if snap.page.partial:
            return Found(True, why="has only a partial reading from before")
        return Found(True, False, "was already true when the task began")

    def _element(self, kind, el, text, past, shown, now) -> Found:
        win, _, table = now
        row = self._row(shown, el)
        if row is None:
            return Found(None, why="names no element in the list you saw")
        if _private(row):
            return Found(None, why="is a private field, which is never "
                                   "checked")
        if not _table_ok(table):
            return Found(None, why="needs elements I could not read")
        alike = _alike(table, row)
        if len(alike) != 1 or alike[0].path != row.path:
            return Found(None, why="matches no single element now")
        cur = alike[0]
        if kind == "selected":
            want = elements.STATE_ON
            have = lambda r: r.state or None
        else:
            if row.role not in elements.VALUE_ROLES:
                return Found(None, why="is an element with no readable value")
            if any(_overlaps(_flat(text), t) for t in past.pending):
                return Found(None, why="matches text I typed that was never "
                                       "submitted")
            want = _flat(elements.sanitize(text, elements.VALUE_CAP))
            have = lambda r: _flat(r.value) or None
        if have(cur) is None:
            return Found(None, why="has an unknown state")
        if have(cur) != want:
            return Found(False, why="does not hold now")
        wid = win["id"]
        if self._absent(wid):
            return Found(True, True)
        snap = self.base.get(wid)
        if snap is None or not _table_ok(snap.table):
            return Found(True, why="has no reading from before to compare")
        before = _alike(snap.table, row)
        if not before:
            if past.scrolled_ever:
                return Found(True, why="may have been out of view before")
            return Found(True, True)
        if len(before) != 1 or before[0].path != row.path\
                or have(before[0]) is None:
            return Found(True, why="has no clear reading from before")
        if have(before[0]) == want:
            return Found(True, False, "was already true when the task began")
        return Found(True, True)

    def _changed(self, past, now) -> Found:
        if _SEND_GOAL.search(self.goal):
            return Found(None, why="cannot show that anything was sent or "
                                   "saved")
        if past.pending:
            return Found(None, why="cannot count while typed text is not "
                                   "submitted")
        if past.last is None:
            return Found(False, why="has no action to judge")
        progress = past.last.get("progress") or {}
        changed = progress.get("changed")
        if changed is not True:
            return Found(changed, why="saw no certain change")
        rect, area = progress.get("rect"), progress.get("area")
        if not rect or not area or not _intersect(rect, area):
            return Found(None, why="saw no change where the last action was")
        win, page, _ = now
        if not page.ok or page.partial:
            return Found(None, why="needs a full read of the window")
        wid = win["id"]
        if not self._absent(wid):
            snap = self.base.get(wid)
            if snap is None or not snap.page.ok or snap.page.partial:
                return Found(None, why="has no reading from before to compare")
            if set(snap.page.lines) == set(page.lines):
                return Found(None, why="saw pixels move but no new content")
        return Found(True, True)
