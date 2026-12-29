from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import re

from . import elements as _el
from . import elementtree as _et
from . import send as _send

PREFERRED = ("click", "press", "activate", "toggle", "jump", "open")
MOVE_TOL = 8

_TABLE = contextvars.ContextVar("wisp_element_table", default=None)
_REF = re.compile(r"\s*#?([0-9]+)\s*(.*)\Z", re.S)


@contextlib.contextmanager
def use_table(table):
    tok = _TABLE.set(table)
    try:
        yield
    finally:
        _TABLE.reset(tok)


def current_table():
    return _TABLE.get()


@dataclasses.dataclass
class Fresh:
    role: str
    name: str
    enabled: bool
    rect: tuple
    pid: int
    start: int | None
    handle: object
    window: dict = dataclasses.field(default_factory=dict)
    title: str = ""


def _refuse(code: str, why: str) -> str:
    return f"REFUSED ({code}: {why})"


def _find_row(table, n: int):
    for r in getattr(table, "rows", None) or ():
        if r.n == n:
            return r
    return None


UNBOUND = object()


def reread(row, *, tree_factory=None, proc_start=_el.read_proc_start):
    try:
        tree = tree_factory() if tree_factory else\
            _et.AtspiTree(snap=False)
        bound = tree.bound()
        if bound is None:
            return UNBOUND                                              
        atspi, app, top, frame = bound
        pid = int(app.get_process_id())
        node = top
        for k in row.path:
            if not 0 <= k < node.get_child_count():
                return None
            node = node.get_child_at_index(k)
            if node is None:
                return None
        comp = node.get_component_iface()
        if comp is None:
            return None
        e = comp.get_extents(atspi.CoordType.WINDOW)
        st = atspi.StateType
        return Fresh(
            role=node.get_role_name() or "",
            name=_el.sanitize(node.get_name() or ""),
            enabled=node.get_state_set().contains(st.ENABLED),
            rect=(frame[0] + e.x, frame[1] + e.y, e.width, e.height),
            pid=pid, start=proc_start(pid) if pid > 0 else None,
            handle=node, window=tree.bound_window(),
            title=top.get_name() or "")
    except Exception:
        return None


def verify(row, fresh) -> str:
    if fresh is UNBOUND:
        return _refuse("off_target_element",
                       "the focused app is not the one #%d was read from"
                       % row.n)
    if fresh is None:
        return _refuse("stale_target", f"#{row.n} is gone; re-observe")
    if fresh.pid != row.pid or fresh.start != row.start_time\
            or row.start_time is None:
        return _refuse("off_target_element",
                       f"#{row.n} belongs to another process now")
    if fresh.role != row.role or fresh.name != row.name:
        return _refuse("stale_target",
                       f"#{row.n} changed since it was read; re-observe")
    if not row.enabled and not fresh.enabled:
        return _refuse("element_disabled", f"#{row.n} is "
                       "disabled")
    if row.enabled and not fresh.enabled:
        return _refuse("stale_target",
                       f"#{row.n} changed since it was read; re-observe")
    if not row.enabled and fresh.enabled:
        pass
    elif fresh.enabled != row.enabled:
        return _refuse("stale_target",
                       f"#{row.n} changed since it was read; re-observe")
    if any(abs(a - b) > MOVE_TOL for a, b in zip(fresh.rect, row.rect)):
        return _refuse("stale_target",
                       f"#{row.n} moved since it was read; re-observe")
    return ""


def _prepare(arg, cfg, table, tree_factory, proc_start, want_text=False):
    m = _REF.match(str(arg or ""))
    if not m:
        return None, None, "FAIL (arg must be #N" + (
            " text)" if want_text else ")"), ""
    n, rest = int(m.group(1)), m.group(2)
    table = table if table is not None else current_table()
    if table is None or not getattr(table, "rows", None):
        return None, None, "FAIL (no element table; re-observe)", ""
    row = _find_row(table, n)
    if row is None:
        return None, None, f"FAIL (no element #{n} in the table)", ""
    fresh = reread(row, tree_factory=tree_factory, proc_start=proc_start)
    return row, fresh, verify(row, fresh), rest if want_text else ""


def _mode(cfg, key, default):
    return str(((cfg or {}).get(key) or {}).get("mode") or default)


def _guide(row) -> str:
    cx, cy = row.center
    return f"GUIDE({cx},{cy}) #{row.n}"


def _sent(out, what: str) -> str:
    if not out.sent:
        return f"SKIP ({out.reason})"
    return what if out.value else\
        f"FAIL ({what.split()[0].lower()} was not accepted)"


def _call(fn, *args):
    try:
        return fn(*args)
    except Exception:                                               
        return False


def _outside_sandbox(cfg, fresh) -> str | None:
    """The benchmark's window rule, asked immediately before an act."""
    from . import gauntlet
    return gauntlet.element_guard(cfg or {}, fresh.window, fresh.title)


def press_el(arg: str, cfg: dict | None = None, *, table=None,
             tree_factory=None, proc_start=_el.read_proc_start) -> str:
    row, fresh, err, _ = _prepare(arg, cfg, table, tree_factory,
                                  proc_start)
    if row is None or err:
        return err
    if _mode(cfg, "pointer", "guide") == "guide":
        return _guide(row)
    node = fresh.handle
    idx = _pick_action(node)
    if idx is not None:
        iface = node.get_action_iface()
        refused = _outside_sandbox(cfg, fresh)
        if refused:
            return refused
        out = _send.send(_call, iface.do_action, idx)
        return _sent(out, f"PRESSED #{row.n}")
    if _mode(cfg, "act", "normal") != "normal":
        return _refuse("no_action", f"#{row.n} has no action and "
                       "background or private mode never moves the pointer")
    return _outside_sandbox(cfg, fresh) or _pointer_click(row, cfg)


def _pick_action(node):
    try:
        iface = node.get_action_iface()
        if iface is None:
            return None
        names = [str(iface.get_action_name(i) or "").lower()
                 for i in range(iface.get_n_actions())]
    except Exception:
        return None
    for want in PREFERRED:
        if want in names:
            return names.index(want)
    return None


def _pointer_click(row, cfg) -> str:
    from . import grounding
    from .tools import system
    cx, cy = row.center
    target = grounding.Target(cx, cy, "global", 1.0, "a11y", row.name, "",
                              tuple(row.rect))
    with system.pointer_context(target=target):
        return system.click(f"{cx},{cy}@logical", cfg)


def type_el(arg: str, cfg: dict | None = None, *, table=None,
            tree_factory=None, proc_start=_el.read_proc_start) -> str:
    row, fresh, err, rest = _prepare(arg, cfg, table, tree_factory,
                                     proc_start, want_text=True)
    if row is None or err:
        return err
    if not row.editable:
        return _refuse("not_editable", f"#{row.n} is not a "
                       "text field")
    if not rest:
        return "FAIL (type #N needs text)"
    if _mode(cfg, "pointer", "guide") == "guide":
        return _guide(row)
    node = fresh.handle
    et = node.get_editable_text_iface()
    if et is None:
        return _refuse("not_editable", f"#{row.n} exposes no editable text")
    pos = 0
    try:
        ti = node.get_text_iface()
        pos = int(ti.get_character_count()) if ti is not None else 0
    except Exception:
        pos = 0
    refused = _outside_sandbox(cfg, fresh)
    if refused:
        return refused
    out = _send.send(_call, et.insert_text, pos, rest, len(rest.encode()))
    return _sent(out, f"TYPED #{row.n} {len(rest)} chars")


def focus_el(arg: str, cfg: dict | None = None, *, table=None,
             tree_factory=None, proc_start=_el.read_proc_start) -> str:
    row, fresh, err, _ = _prepare(arg, cfg, table, tree_factory,
                                  proc_start)
    if row is None or err:
        return err
    if _mode(cfg, "pointer", "guide") == "guide":
        return _guide(row)
    comp = fresh.handle.get_component_iface()
    refused = _outside_sandbox(cfg, fresh)
    if refused:
        return refused
    out = _send.send(_call, comp.grab_focus)
    return _sent(out, f"FOCUSED #{row.n}")
