"""The AT-SPI element table (freefall uplift U1, KTD1).

A numbered table of the focused app's actionable elements, read with the
frame it was captured against, so the model can pick `#12` instead of
guessing pixels. Row text is third-party text: it is sanitized here and
rendered inside the untrusted-data fence from `wisp/framing.py`.

This is its own walk, with its own limits, beside the snap walk in
`wisp/elementtree.py` (which keeps `MAX_DEPTH` and `WALK_BUDGET_S`). It
binds the toplevel through `AtspiTree` (same binding rule: only the
Hyprland-focused app's active frame, else unbound) and then reads rows.

Never sent: password-role text, or the text content of any text field.
Values go only for non-text roles (slider, spin button, combo box) and a
field that looks sensitive has its value replaced by `REDACTED`.

An element table is valid for one frame. `ElementTable.for_frame` and
`render` return nothing for a different frame_seq: no table beats a stale
one. Rows keep their live accessible handles (`handle`) for U2, which
re-reads the element and checks `owner_alive` before acting.
"""
from __future__ import annotations

import dataclasses
import re
import time

from . import elementtree as _et
from . import framing

TABLE_MAX_DEPTH = 48
TABLE_MAX_NODES = 3000
TABLE_MAX_ROWS = 150
TABLE_BUDGET_S = 0.3            # measured from the frame, not the walk start
NAME_CAP = 80
VALUE_CAP = 40
REDACTED = "[redacted]"

ACTIONABLE_ROLES = frozenset({
    "push button", "toggle button", "check box", "radio button",
    "menu item", "check menu item", "radio menu item", "link", "entry",
    "text", "combo box", "slider", "spin button", "page tab", "tab",
    "list item", "tree item", "icon",
})
# Text content is never sent for these; `text` counts only when editable.
TEXT_FIELD_ROLES = frozenset({"entry", "text", "password text", "terminal"})
VALUE_ROLES = frozenset({"slider", "spin button", "combo box"})
PASSWORD_ROLES = frozenset({"password text"})

_SECRET_HINT = re.compile(
    r"(?:api[\s_-]?key|secret|token|credential|private[\s_-]?key|"
    r"access[\s_-]?key|bearer)", re.I)


@dataclasses.dataclass
class ElementRow:
    n: int
    role: str
    name: str
    value: str
    rect: tuple                 # (x, y, w, h) logical global px
    path: tuple                 # child indexes from the toplevel
    enabled: bool
    editable: bool
    showing: bool
    actions: tuple
    pid: int
    start_time: int | None      # /proc/<pid>/stat field 22, None if unread
    handle: object = dataclasses.field(default=None, repr=False,
                                       compare=False)

    @property
    def center(self) -> tuple:
        return (int(self.rect[0] + self.rect[2] / 2),
                int(self.rect[1] + self.rect[3] / 2))


@dataclasses.dataclass
class ElementTable:
    frame_seq: int
    rows: list = dataclasses.field(default_factory=list)
    app: str = ""
    reason: str = ""            # why there are no rows ("" when there are)
    truncated: bool = False
    truncated_by: str = ""      # node_cap | row_cap | budget
    nodes: int = 0
    walk_ms: int = 0

    def for_frame(self, frame_seq: int):
        """This table if it was read for `frame_seq`, else None."""
        return self if frame_seq == self.frame_seq else None

    def render(self, current_seq: int) -> str:
        """The fenced table, or "" when empty or for another frame."""
        if self.for_frame(current_seq) is None or not self.rows:
            return ""
        head = (f"Accessible elements of the focused app, "
                f"frame_seq={self.frame_seq}. Each row is "
                '#N role "name" @x,y (centre, logical px).')
        return framing.data_block("elements", head,
                                  "\n".join(_line(r) for r in self.rows))


def _line(r: ElementRow) -> str:
    cx, cy = r.center
    out = f'#{r.n} {r.role} "{r.name}"'
    if r.value:
        out += f' = "{r.value}"'
    return out + f" @{cx},{cy}"


# -- text safety -------------------------------------------------------------

def sanitize(text, cap: int = NAME_CAP) -> str:
    """One line, no control or invisible characters, no fence delimiters,
    at most `cap` characters, with backslashes and quotes escaped so it can
    sit inside double quotes. The cap applies to the raw text; escaping
    adds backslashes after it."""
    s, _ = framing.clean(str(text or "")[:cap * 8], cap * 8)
    s = " ".join(s.split())[:cap]
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _sensitive(name: str, role: str) -> bool:
    if role in PASSWORD_ROLES or _SECRET_HINT.search(name or ""):
        return True
    try:
        from . import cua_safety
        return cua_safety.sensitive_field({"label": name})
    except Exception:
        return False


# -- owner identity ----------------------------------------------------------

def read_proc_start(pid: int):
    """Start time (clock ticks since boot) of `pid` from /proc/<pid>/stat,
    or None. The comm field may hold spaces and parentheses, so fields are
    counted after its last ')'."""
    try:
        with open(f"/proc/{int(pid)}/stat") as f:
            raw = f.read()
        rest = raw[raw.rindex(")") + 2:].split()
        return int(rest[19])        # field 22 overall, 3rd is rest[0]
    except (OSError, ValueError, IndexError):
        return None


def owner_alive(row: ElementRow, proc_start=read_proc_start) -> bool:
    """True when the row's pid still names the process it was read from.
    A reused pid has a different start time; an unreadable one is refused."""
    if row.start_time is None or not row.pid:
        return False
    now = proc_start(row.pid)
    return now is not None and now == row.start_time


# -- the walk ----------------------------------------------------------------

def read_table(frame_seq: int, *, tree=None, clock=time.monotonic,
               t0=None, proc_start=read_proc_start) -> ElementTable:
    """Read the focused app's table for `frame_seq`. `t0` is when the frame
    was captured (the 300 ms budget runs from there); default is now."""
    t0 = clock() if t0 is None else t0
    tab = ElementTable(frame_seq=frame_seq)
    if tree is None:
        tree = _et.AtspiTree(snap=False)
    try:
        bound = tree.bound()
        state, why = tree.state()
    except Exception:
        tab.reason = "a11y_unavailable"
        return tab
    if bound is None:
        tab.reason = ("a11y_unavailable" if state == _et.UNAVAILABLE
                      else "unbound")
        return tab
    atspi, app, top, frame = bound
    tab.app = app.get_name() or ""
    try:
        pid = int(app.get_process_id())
    except Exception:
        pid = 0
    start = proc_start(pid) if pid > 0 else None
    try:
        _walk(atspi, top, frame, tab, pid, start, clock, t0)
    except Exception:
        if not tab.rows:
            tab.reason = "a11y_unavailable"
    tab.walk_ms = int((clock() - t0) * 1000)
    if not tab.rows and not tab.reason:
        tab.reason = "no_actionable_elements"
    return tab


def _walk(atspi, top, frame, tab, pid, start, clock, t0) -> None:
    ox, oy = frame[0], frame[1]
    deadline = t0 + TABLE_BUDGET_S
    stack = [(top, 0, ())]
    while stack:
        if tab.nodes >= TABLE_MAX_NODES:
            tab.truncated, tab.truncated_by = True, "node_cap"
            return
        if clock() > deadline:
            tab.truncated, tab.truncated_by = True, "budget"
            return
        node, depth, path = stack.pop()
        tab.nodes += 1
        if depth > 0:
            row = _row(atspi, node, ox, oy, path, pid, start,
                       len(tab.rows) + 1)
            if row is not None:
                if len(tab.rows) >= TABLE_MAX_ROWS:
                    tab.truncated, tab.truncated_by = True, "row_cap"
                    return
                tab.rows.append(row)
        if depth >= TABLE_MAX_DEPTH:
            continue
        count = min(node.get_child_count(), TABLE_MAX_NODES)
        for k in range(count - 1, -1, -1):
            if (count - k) % 32 == 0 and clock() > deadline:
                tab.truncated, tab.truncated_by = True, "budget"
                return
            child = node.get_child_at_index(k)
            if child is not None:
                stack.append((child, depth + 1, path + (k,)))


def _row(atspi, node, ox, oy, path, pid, start, n):
    role = node.get_role_name() or ""
    if role in PASSWORD_ROLES or role not in ACTIONABLE_ROLES:
        return None
    states = node.get_state_set()
    st = atspi.StateType
    if not states.contains(st.SHOWING):
        return None
    editable = states.contains(st.EDITABLE)
    if role == "text" and not editable:
        return None                  # static text, not a control
    comp = node.get_component_iface()
    if comp is None:
        return None
    e = comp.get_extents(atspi.CoordType.WINDOW)
    if e.width <= 0 or e.height <= 0:
        return None
    raw_name = node.get_name() or ""
    value = ""
    if role in VALUE_ROLES:
        value = _read_value(node)
        if value and _sensitive(raw_name, role):
            value = REDACTED
    return ElementRow(
        n=n, role=role, name=sanitize(raw_name),
        value=value, rect=(ox + e.x, oy + e.y, e.width, e.height),
        path=path, enabled=states.contains(st.ENABLED), editable=editable,
        showing=True, actions=_actions(node), pid=pid, start_time=start,
        handle=node)


def _read_value(node) -> str:
    try:
        iface = node.get_value_iface()
        if iface is None:
            return ""
        v = iface.get_current_value()
    except Exception:
        return ""
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return sanitize(v, VALUE_CAP)


def _actions(node) -> tuple:
    try:
        iface = node.get_action_iface()
        if iface is None:
            return ()
        return tuple(sanitize(iface.get_action_name(i), 40)
                     for i in range(iface.get_n_actions()))
    except Exception:
        return ()


def log_coverage(table: ElementTable, turn: str) -> None:
    """Per-app coverage into trace.jsonl (rows, walk time, why empty)."""
    try:
        from . import trace
        trace.emit(turn, "element_table", "ground",
                   {"app": table.app, "rows": len(table.rows),
                    "nodes": table.nodes, "truncated": table.truncated_by,
                    "reason": table.reason, "frame_seq": table.frame_seq},
                   table.walk_ms)
    except Exception:
        pass
