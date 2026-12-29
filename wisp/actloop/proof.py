"""Proof before done: the checks a `done` command names, judged by code.

The idea that code and not the model decides a `done`, by checking the window
now against what it showed before the task, is adapted from `holds` and the
before-state comparison in src/pilot.py of TerpPilot
(https://github.com/OnlyTerp/terppilot, commit bab9fb3), Apache License 2.0;
see THIRD_PARTY_NOTICES.md. This file is changed: it was rewritten for Wisp's
window text, element table and command grammar.

Every doubt ends as "not proven". An unreadable or partial read, an unknown
element state, or text that Wisp typed itself never counts for a check. A
command in a terminal is proven only by the shell's own report on it.
"""
from __future__ import annotations

import re
import secrets
import time
from dataclasses import dataclass

from .. import commands, elements, proof_core, shell_proof, window_text
from . import goal_words
from .command_forms import command_misfit, stays
from .history import (DROPPED, History, flat as _flat, history, ran,
                      submits_line, submitted_line)

PROOF_CHARS = 300000
PROOF_LINE = 20000

PROVEN, ALREADY, UNPROVEN, RETRY = "proven", "already", "unproven", "retry"
MAX_REFUSALS = 2

ASK_CHECKS = ("done needs a check. Finish with what the screen shows now, for "
              'example done shows "text" "what happened", or #N selected, '
              '#N off, #N value "text", gone "text" or changed.')
REFUSED = ("done not proven: {why}. Carry on, or finish with a check that "
           "shows what changed.")
NOTHING_NEEDED = "nothing was needed, it was already that way."
NEEDS_RAN = ('is not enough for a command: after a line is submitted in a '
             'terminal only ran "<command>" proves it')
NO_REPORT = ("has no report from the shell, which needs `wispd proof on "
             "shell` and one bash waiting at its prompt in that window")

_FIELD_ROLES = frozenset({"entry", "text", "password text", "combo box",
                          "spin button", "terminal"})
_OWN_WINDOW = re.compile(r"wisp|quickshell", re.I)
_WORD_EDGE = re.compile(r"[0-9a-z\u00c0-\u024f\u0370-\u04ff]")


def _snapshot_id() -> str:
    return f"obs-{secrets.token_hex(8)}"


class Reader:

    def __init__(self, cfg):
        self.cfg = cfg

    def windows(self):
        from .. import hypr, platform
        if not platform.uses_hypr():
            return None
        try:
            return {str(c["address"]): {"title": c.get("title") or "",
                                        "app": c.get("class") or ""}
                    for c in hypr.query("clients") or []}
        except (hypr.HyprError, KeyError, TypeError):
            return None

    def active(self) -> dict:
        from .. import hypr, platform
        if not platform.uses_hypr():
            return {}
        try:
            win = hypr.query("activewindow") or {}
            return {"id": win.get("address"), "title": win.get("title") or "",
                    "app": win.get("class") or "", "pid": win.get("pid")}
        except (hypr.HyprError, AttributeError):
            return {}

    def text(self, win: dict):
        return window_text.collect(
            self.cfg, window={"class": win.get("app"),
                              "title": win.get("title"),
                              "address": win.get("id")},
            cua=lambda _w: "", which=lambda _name: None,
            cap=PROOF_CHARS, line_cap=PROOF_LINE, tree_text=True)

    def elements(self):
        return elements.read_table(0)

    def shown(self):
        return None


def _bounded(needle: str) -> re.Pattern:
    pre = r"(?<!\w)" if _WORD_EDGE.match(needle[0]) else ""
    post = r"(?!\w)" if _WORD_EDGE.match(needle[-1]) else ""
    return re.compile(pre + re.escape(needle) + post)


def _has(lines, needle: str) -> bool:
    rx = _bounded(needle)
    return any(rx.search(line) for line in lines)


def _echo(typed: str) -> re.Pattern:
    """Typed text wherever it sits, also wrapped over several lines."""
    chars = " ".join(typed.split())
    pre = r"(?<!\w)" if _WORD_EDGE.match(chars[0]) else ""
    post = r"(?!\w)" if _WORD_EDGE.match(chars[-1]) else ""
    return re.compile(pre + r"\n?".join(
        r"\s+" if c == " " else re.escape(c) for c in chars) + post)


def _without(lines, typed) -> list:
    text = "\n".join(lines)
    for t in sorted(typed, key=len, reverse=True):
        text = _echo(t).sub(lambda m: "\n" * m[0].count("\n") or " ", text)
    return text.split("\n")


def _after_cut_echo(lines, typed) -> list:
    """Drop first lines that end typed text whose start has scrolled away."""
    whole = ["".join(t.split()) for t in typed]
    head, cut = "", 0
    for i, line in enumerate(lines, 1):
        head += "".join(line.split())
        if any(t.endswith(head) for t in whole):
            cut = i
        elif not any(head in t for t in whole):
            break
    return list(lines[cut:])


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
    fixed: tuple = ()
    term: tuple = ()
    field: bool = False
    fields: tuple = ()
    snapshot_id: str = ""


@dataclass(frozen=True)
class Snap:
    title: str
    page: Page
    table: object


@dataclass(frozen=True)
class Found:
    holds: bool | None
    new: bool | None = None
    why: str = ""
    again: bool = False


@dataclass(frozen=True)
class Verdict:
    outcome: str
    text: str = ""


def _kept_around(before, now, needle: str) -> bool:
    rx = _bounded(needle)
    others = [x for x in before if not rx.search(x)]
    now = set(now)
    for i, line in enumerate(before):
        if not rx.search(line):
            continue
        sides = [next((x for x in side if not rx.search(x)), None)
                 for side in (before[:i][::-1], before[i + 1:])]
        if not any(sides) or any(x and x not in now for x in sides):
            return False
    return bool(others) and 2 * sum(x in now for x in others) > len(others)


def _table_ok(table) -> bool:
    return table is not None and not table.truncated\
        and table.reason in ("", "no_actionable_elements")


def _private(row) -> bool:
    if isinstance(row, dict):
        return row.get("value") == elements.REDACTED\
            or elements._sensitive(row.get("name", ""), row.get("role", ""))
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
        self.first = None
        self.attempted = False
        self.refusal = ""
        self.base: dict = {}
        self._started = False
        self._shown = None
        self._asked = False
        self._last_try = None
        self._refusals = 0
        self._requests: dict = {}
        self._strayed = False

    def before_submit(self, tool: str, arg: str, steps) -> dict:
        """Ask the shell for a report just before a line goes to it.

        Returns what to record on the step. A window is a terminal by its app
        class or by the terminal text read from it; a failure to tell counts it
        as one, where only the shell's report proves anything.
        """
        if not submits_line(tool, str(arg)):
            return {}
        try:
            win = self.reader.active()
            snap = self.base.get(win.get("id"))
            if not (shell_proof.is_terminal(win.get("app"))
                    or snap is not None and snap.page.term):
                return {}
            facts = {"terminal_submit": True}
            line = submitted_line(tool, str(arg), steps)
            if self._strayed:
                return facts
            # After a folder change, or a line nobody can name, the same file
            # name can mean another file.
            self._strayed = not line or not stays(line)
            shell = line and shell_proof.find(win.get("pid"))
            req = shell and shell_proof.ask(shell, line)
            if req:
                self._requests[req.id] = req
                facts["shell_request"] = req.id
            return facts
        except Exception:
            return {"terminal_submit": True}

    def close(self) -> None:
        for req in self._requests.values():
            shell_proof.close(req)
        self._requests = {}

    def element_facts(self, tool: str, arg: str, table) -> dict:
        """What the element an action named was, without keeping its name."""
        words = str(arg).split()
        if tool not in ("press_el", "focus_el") or not words:
            return {}
        for r in getattr(table or self._shown, "rows", None) or ():
            if str(getattr(r, "n", "")) == words[0].lstrip("#"):
                facts = {}
                if tool == "press_el" and goal_words.submit_like(getattr(r, "name", "")):
                    facts["submit"] = True
                if getattr(r, "role", "") in _FIELD_ROLES:
                    facts["field"] = True
                return facts
        return {}

    def saw(self, item) -> None:
        verb = getattr(item, "verb", None)\
            or str(getattr(item, "line", "")).partition(" ")[0].lower()
        if verb in commands.VERBS and commands.can_change_screen(verb):
            self.attempted = True

    def stopped(self, steps, limit: str) -> str:
        past = history(steps)
        last = str(steps[-1].get("result") or "") if steps else ""
        if not self.refusal or not past.acted or last.startswith(DROPPED):
            return ""
        return f"{self._unproven(self.refusal, past).text} I stopped at {limit}."

    def observe(self, steps=()) -> None:
        t0 = time.monotonic()
        try:
            if not self._started:
                self._started = True
                self.start = self.reader.windows()
                self.first = self.reader.active().get("id")
            self._shown = self.reader.shown()
            win = self.reader.active()
            wid = win.get("id")
            if not wid or wid in self.base or self._absent(wid)\
                    or self.attempted or history(steps).attempted:
                return
            self.base[wid] = Snap(win.get("title") or "", *self._read(win))
        except Exception:
            return
        self._trace("proof_baseline", {"windows": len(self.base)},
                    int((time.monotonic() - t0) * 1000))

    def _trace(self, step: str, data: dict, ms: int = 0,
               snapshot_id: str | None = None) -> None:
        try:
            from .. import trace
            trace.emit(trace.current(), step, "act", data, ms,
                       snapshot_id=snapshot_id)
        except Exception:
            pass

    def _absent(self, wid) -> bool:
        return self.start is not None and wid not in self.start

    def _page(self, win: dict) -> Page:
        sid = _snapshot_id()
        if _OWN_WINDOW.search(str(win.get("app") or "")):
            return Page(snapshot_id=sid)
        got = self.reader.text(win)
        if got.source != window_text.ATSPI:
            return Page(snapshot_id=sid)
        lines, fixed, term, fields = (
            tuple(x for x in map(_flat, t.split("\n")) if x)
            for t in (got.text, got.fixed, got.terminal, got.fields))
        return Page(True, lines, got.partial, fixed, term, got.field,
                    fields, sid)

    def _read(self, win: dict) -> tuple:
        page, table = self._page(win), self.reader.elements()
        if self.reader.active().get("id") != win.get("id"):
            return Page(snapshot_id=_snapshot_id()), None
        return page, table

    def _now(self) -> tuple:
        try:
            win = self.reader.active()
            if not win.get("id"):
                return {}, Page(snapshot_id=_snapshot_id()), None
            return (win, *self._read(win))
        except Exception:
            return {}, Page(snapshot_id=_snapshot_id()), None

    def judge(self, checks, steps, shown) -> Verdict:
        past = history(steps)
        shown = shown or self._shown
        if not checks:
            first, self._asked = not self._asked, True
            if first:
                self.refusal = "no check was given"
                return Verdict(RETRY, ASK_CHECKS)
            return self._unproven("no check was given", past)
        now = self._now()
        found = [self._check(c, past, shown, now) for c in checks]
        bad = [(i, f.why) for i, f in enumerate(found) if f.holds is not True]
        if not bad:
            bad = self._doubts(checks, found, past, shown, now)
        sid = now[1].snapshot_id
        self._trace("proof", {
            "checks": [c[0] for c in checks],
            "labels": [self._label(c, past, shown) for c in checks],
            "holds": [f.holds for f in found], "new": [f.new for f in found],
            "passed": not bad, "snapshot_id": sid}, snapshot_id=sid or None)
        if not bad:
            if past.acted or any(f.new for f in found):
                return Verdict(PROVEN)
            return Verdict(ALREADY, NOTHING_NEEDED)
        self.refusal = "; ".join(dict.fromkeys(
            f"the check {why}" for _, why in bad))
        key = (tuple(checks), len(steps))
        if any(f.again for f in found):
            key = None
        if key is not None and key == self._last_try or self._refusals >= MAX_REFUSALS:
            return self._unproven(self.refusal, past)
        self._last_try = key
        self._refusals += 1
        return Verdict(RETRY, REFUSED.format(why="; ".join(
            f"check {i + 1} ({self._label(checks[i], past, shown)}) {why}"
            for i, why in bad)))

    def _doubts(self, checks, found, past, shown, now) -> list:
        goal = self.goal
        win = now[0]
        if (past.terminal or past.entered and now[1].term)\
                and not any(c[0] == "ran" for c in checks):
            return [(0, NEEDS_RAN)]
        if all(c[0] == "selected" for c in checks)\
                and (goal_words.OPENS.search(goal)
                     or goal_words.ACTS.search(goal)):
            return [(0, "only shows a selection, not that anything was "
                        "opened or run")]
        if past.dropped:
            return [(0, "comes after an action that did not run")]
        new = any(f.new for f in found)
        if past.acted and new:
            return []
        if past.acted:
            return [
                (i, f.why or "was already true when the task began")
                for i, f in enumerate(found)]
        if past.guide_only and new:
            return []
        if past.attempted or self.attempted:
            return [(0, "proves nothing, because nothing I tried actually "
                        "ran")]
        named = [(kind, text or getattr(self._row(shown, el), "name", ""))
                 for kind, el, text in checks]
        window = f"{win.get('title') or ''} {win.get('app') or ''}"
        if goal_words.already_met(goal, named, window):
            return []
        return [(0, "does not show that this was already done")]

    def _unproven(self, why: str, past: History) -> Verdict:
        lead = "I could not confirm the result" if past.acted\
            else "I could not confirm that, and I changed nothing"
        return Verdict(UNPROVEN, f"{lead}: {why}. Check before asking again.")

    def _label(self, check, past: History, shown) -> str:
        kind, el, text = check
        ref = f"#{el} " if el is not None else ""
        if kind in ("selected", "off", "changed"):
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
        if el is None:
            return None
        for r in getattr(table, "rows", None) or ():
            n = r.get("n") if isinstance(r, dict) else getattr(r, "n", None)
            if n == el:
                return r
        return None

    def _check(self, check, past, shown, now) -> Found:
        kind, el, text = check
        if kind == "changed":
            return self._changed(past, now)
        if kind == "ran":
            return self._ran(text, past)
        if kind == "shows":
            return self._core_check(
                kind, _flat(text),
                self._shows(_flat(text), past, now), past, now)
        if kind == "gone":
            return self._core_check(
                kind, _flat(text),
                self._gone(_flat(text), past, now), past, now)
        return self._element(kind, el, text, past, shown, now)

    def _core_check(self, kind: str, needle: str, found: Found,
                    past: History, now: tuple) -> Found:
        """Let the Rust core confirm a supported window proof verdict."""
        if not needle or found.holds is not True:
            return found
        win, page, _ = now
        if not page.ok or page.partial or page.term or page.fields:
            return found
        if kind == "shows":
            if not _has(page.lines, needle):
                return found  # A title-only or partial-read proof stays local.
        elif kind == "gone":
            if found.new is not True or past.scrolled:
                return found
        else:
            return found
        sid = page.snapshot_id or _snapshot_id()
        obs = {
            "id": sid, "source": "window", "partial": False,
            "title": str(win.get("title") or ""),
            "app": str(win.get("app") or ""),
            "lines": list(page.lines), "fixed": [], "terminal": [],
            "fields": [], "hidden_child_exposed": False,
        }
        snap = None if self._absent(win.get("id"))\
            else self.base.get(win.get("id"))
        baseline = None
        if kind == "shows" and found.new is True and snap is not None\
                and snap.page.ok and not snap.page.partial:
            baseline = {
                "id": snap.page.snapshot_id or _snapshot_id(),
                "source": "window", "partial": False,
                "title": snap.title, "app": obs["app"],
                "lines": list(snap.page.lines), "fixed": [],
                "terminal": [], "fields": [],
                "hidden_child_exposed": False,
            }
        elif kind == "gone" and snap is not None and snap.page.ok\
                and not snap.page.partial\
                and snap.title == (win.get("title") or ""):
            baseline = {
                "id": snap.page.snapshot_id or _snapshot_id(),
                "source": "window", "partial": False,
                "title": snap.title, "app": obs["app"],
                "lines": list(snap.page.lines), "fixed": [],
                "terminal": [], "fields": [],
                "hidden_child_exposed": False,
            }
        elif kind == "gone":
            return found
        request = {
            "snapshot_id": sid,
            "baseline_snapshot_id": baseline["id"] if baseline else None,
            "check": {"kind": kind, "text": needle},
            "typed": list(past.typed), "pending": list(past.pending),
            "scrolled": bool(past.scrolled),
            "require_baseline": baseline is not None,
        }
        try:
            result = proof_core.verify(request, obs, baseline)
        except proof_core.ProofCoreUnavailable:
            return found
        except proof_core.ProofCoreError as e:
            return Found(None, why=f"could not verify in the core: {e}")
        if result.get("passed") is True:
            return found
        why = str(result.get("reason") or "was not proven by the core")
        if why == "matches only text typed by the assistant":
            why = "matches text I typed and shows nowhere outside the field"
        elif why == "was already true at baseline":
            why = "was already true when the task began"
        elif why.endswith(" does not hold now"):
            why = "does not hold now"
        return Found(False, why=why)

    def _ran(self, command, past) -> Found:
        step = past.shell
        if step is None:
            return Found(None, why="needs a command that I submitted in a "
                                   "terminal")
        req = self._requests.get(step.get("shell_request"))
        if req is None or not ran(step):
            return Found(None, why=NO_REPORT)
        if command.strip() != req.line.strip():
            return Found(None, why="is not the line I typed and submitted")
        state, answer = shell_proof.read(req)
        if state == "running":
            return Found(None, why="is still running; wait, then check again",
                         again=True)
        if answer is None:
            return Found(None, why="got no answer from the shell for that "
                                   "line")
        if answer.digest != shell_proof.digest(req.line):
            return Found(None, why="does not match the line the shell ran")
        if answer.flag != "-":
            return Found(None, why="used a function, alias or missing program "
                                   "that can hide a failure")
        if any(answer.statuses):
            return Found(False, why="failed in the shell")
        why = command_misfit(req.line, self.goal)
        if why:
            return Found(None, why=why)
        return Found(True, True)

    def _title(self, needle, win) -> Found | None:
        goal = self.goal
        if not (goal_words.OPENS.search(goal) or goal_words.SHOWS.search(goal))\
                or not goal_words.shares(needle, goal)\
                or not goal_words.covers(
                    f"{win.get('title') or ''} {win.get('app') or ''}", goal)\
                or _OWN_WINDOW.search(str(win.get("app") or ""))\
                or not isinstance(self.start, dict):
            return None
        before = self.start.get(self.first)
        if before is None or not self._named(needle, win):
            return None
        if self._named(needle, before):
            return Found(True, False, "was already true when the task began")
        return Found(True, True)

    @staticmethod
    def _named(needle, win) -> bool:
        return _has([_flat(win.get("title") or ""),
                     _flat(win.get("app") or "")], needle)

    @staticmethod
    def _released(needle, past, page) -> bool:
        if not any(_overlaps(needle, t) for t in past.pending):
            return True
        if past.submitted:
            return True
        if not (past.pressed and page.field) or page.partial:
            return False
        left = "\n".join((*page.fields, *page.term))
        return not any(_echo(t).search(left) for t in past.pending)

    def _shows(self, needle, past, now) -> Found:
        win, page, _ = now
        waiting = any(_overlaps(needle, t) for t in past.pending)
        typed = any(_overlaps(needle, t) for t in past.typed)
        if not self._released(needle, past, page):
            return Found(None, why="matches text I typed that was never "
                                   "submitted")
        if not waiting:
            titled = self._title(needle, win)
            if titled:
                return titled
        if not page.ok:
            return Found(None, why="needs window text I could not read")
        lines = _without(page.lines, past.pending)
        if page.partial and past.typed:
            # A clipped or redacted echo no longer matches what was typed.
            lines = page.fixed
        elif typed:
            term = _after_cut_echo(page.term, past.typed)
            lines = [*page.fixed, *_without(term, past.typed)]
        elif past.typed:
            # A check can match the prompt and only part of what was typed.
            lines = [*page.fixed, *_without(page.term, past.typed),
                     *_without(page.fields, past.typed)]
        if not _has(lines, needle):
            if typed:
                return Found(None, why="matches text I typed and shows "
                                       "nowhere outside the field")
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
        if snap.page.partial or past.unseen:
            return Found(True, why="may have been there, out of view, before")
        return Found(True, True)

    def _closed(self, needle, past) -> Found | None:
        if not past.acted or not goal_words.closes_only(self.goal)\
                or not isinstance(self.start, dict):
            return None
        hits = [w for w, info in self.start.items()
                if self._named(needle, info)]
        try:
            left = self.reader.windows()
        except Exception:
            return None
        if not hits or left is None or any(w in left for w in hits):
            return None
        if goal_words.shares(needle, self.goal) or self.first in hits\
                and goal_words.THIS_WINDOW.search(self.goal):
            return Found(True, True)
        return Found(None, why="names a window you did not ask me to close")

    def _gone(self, needle, past, now) -> Found:
        win, page, _ = now
        closed = self._closed(needle, past)
        if closed:
            return closed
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
        if past.scrolled:
            return Found(None, why="may only be scrolled out of view")
        if _has(snap.page.lines, needle):
            if not _kept_around(snap.page.lines, page.lines, needle):
                return Found(None, why="went together with the text around "
                                       "it")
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
        if kind in ("selected", "off"):
            want = elements.STATE_OFF if kind == "off" else elements.STATE_ON
            have = lambda r: r.state or None
        else:
            if row.role not in elements.VALUE_ROLES:
                return Found(None, why="is an element with no readable value")
            if any(_overlaps(_flat(text), t) for t in past.pending)\
                    or any(_overlaps(_flat(text), t) for t in past.typed)\
                    and not _has(now[1].fixed, _flat(text)):
                return Found(None, why="matches text I typed that was never "
                                       "submitted")
            want = _flat(elements.sanitize(text, elements.VALUE_CAP))
            have = lambda r: _flat(r.value) or None
        if have(cur) is None:
            return Found(None, why="has an unknown state")
        if have(cur) != want:
            return Found(False, why="does not hold now")
        wid = win["id"]
        unseen = "was not seen on before this"
        if self._absent(wid):
            return Found(True, why=unseen) if kind == "off"\
                else Found(True, True)
        snap = self.base.get(wid)
        if snap is None or not _table_ok(snap.table):
            return Found(True, why="has no reading from before to compare")
        before = _alike(snap.table, row)
        if not before:
            if kind == "off":
                return Found(True, why=unseen)
            if past.scrolled:
                return Found(True, why="may have been out of view before")
            return Found(True, True)
        if len(before) != 1 or before[0].path != row.path\
                or have(before[0]) is None:
            return Found(True, why="has no clear reading from before")
        if have(before[0]) == want:
            return Found(True, False, "was already true when the task began")
        return Found(True, True)

    def _changed(self, past, now) -> Found:
        if not goal_words.view_only(self.goal):
            return Found(None, why="cannot show that this goal was reached; "
                                   'use shows "text", gone "text", '
                                   "#N selected or #N off")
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
            old, new = ({" ".join(x.split())
                         for x in _without(p.lines, past.typed)} - {""}
                        for p in (snap.page, page))
            if old == new:
                return Found(None, why="saw pixels move but no new content")
        return Found(True, True)
