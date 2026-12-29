from __future__ import annotations

import dataclasses
import os
import time

OK = "ok"
UNAVAILABLE = "unavailable"                                            
UNBOUND = "unbound"                                                        

FIXTURE_FORMAT = "wisp-elementtree/1"

                                                                          
MAX_NODES = 3000
MAX_DEPTH = 24
TEXT_MAX_DEPTH = 48
WALK_BUDGET_S = 0.6                                                       
FRAME_TOLERANCE_PX = 2                                                      

                                                                       
CONTAINER_ROLES = frozenset({
    "application", "frame", "window", "dialog", "alert", "panel", "filler",
    "scroll pane", "viewport", "layered pane", "split pane", "tool bar",
    "menu bar", "status bar", "document frame", "document web",
    "document text", "embedded", "section", "form", "grouping",
    "redundant object", "unknown", "root pane", "glass pane",
    "internal frame", "desktop frame", "page tab list", "list", "table",
    "tree", "tree table", "menu", "popup menu", "canvas", "terminal",
    "landmark",
})
                                                                  
ICON_MAX_PX = 128
TEXT_CHAR_CAP = 20000                                                     
                                                                          
                                                                            
NON_CONTROL_ROLES = frozenset({
    "label", "static", "image", "heading", "paragraph", "separator",
    "article", "block quote",
})
_TOPLEVEL_ROLES = frozenset({"frame", "window", "dialog", "alert"})
# Visible roles whose accessible name is drawn on screen.
NAMED_ROLES = frozenset({
    "link", "push button", "button", "toggle button", "check box",
    "radio button", "menu", "menu item", "check menu item",
    "radio menu item", "page tab", "tab", "list item", "tree item",
    "table cell", "column header", "table column header", "row header",
    "table row header", "icon", "combo box", "spin button", "entry", "text",
    "label", "static", "heading", "paragraph", "caption", "tool tip",
    "notification", "grouping", "dialog", "alert",
})
# Visible roles that draw something no text read covers.
UNREAD_ROLES = frozenset({"slider", "progress bar", "level bar", "canvas"})
_SECRET_FIELD_ROLES = frozenset({"text", "combo box", "spin button"})
_EMBEDDED = "\ufffc"


class TreeUnavailable(Exception):


    pass


Rect = tuple


@dataclasses.dataclass(frozen=True)
class Element:
    label: str
    role: str
    rect: Rect                                                 
    window: str = ""                                                         

    @property
    def center(self) -> tuple:
        return (int(self.rect[0] + self.rect[2] / 2),
                int(self.rect[1] + self.rect[3] / 2))

    @property
    def is_container(self) -> bool:
        return self.role in CONTAINER_ROLES


def contains(rect, x, y) -> bool:
    return rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]


def inside(rect, frame, tol: int = FRAME_TOLERANCE_PX) -> bool:
    return (rect[0] >= frame[0] - tol and rect[1] >= frame[1] - tol
            and rect[0] + rect[2] <= frame[0] + frame[2] + tol
            and rect[1] + rect[3] <= frame[1] + frame[3] + tol)


def match_score(want: str, name: str) -> float:
    want, name = want.strip().casefold(), name.strip().casefold()
    if not want or not name:
        return 0.0
    if want == name:
        return 1.0
    if want in name or name in want:
        return 0.85
    return 0.0


class ElementTree:

    def state(self) -> tuple:
        return OK, ""

    def app_name(self) -> str:
        return ""

    def focused_frame(self) -> Rect | None:
        return None

    def occluded(self, rect) -> bool:
        return False

    def _elements(self) -> list:
        return []

    def texts(self) -> list:
        return []

    def fixed_texts(self) -> list:
        return []

    def terminal_texts(self) -> list:
        return []

    def rect(self, element) -> Rect:
        return element.rect

    def _require(self) -> None:
        st, why = self.state()
        if st != OK:
            raise TreeUnavailable(f"{st}: {why}" if why else st)

    def find_by_label(self, label: str) -> list:
        self._require()
        scored = [(match_score(label, e.label), e) for e in self._elements()
                  if e.role not in _TOPLEVEL_ROLES and e.label]
        scored = [(s, e) for s, e in scored if s > 0]
        scored.sort(key=lambda se: -se[0])
        return [e for _, e in scored]

    def at_point(self, x, y):
        self._require()
        hits = [e for e in self._elements()
                if not e.is_container and e.role not in NON_CONTROL_ROLES
                and contains(e.rect, x, y)]
        return min(hits, key=lambda e: e.rect[2] * e.rect[3], default=None)


class UnavailableTree(ElementTree):
    def __init__(self, reason: str):
        self.reason = reason

    def state(self) -> tuple:
        return UNAVAILABLE, self.reason


_BUS_CACHE: dict = {}
_BUS_OK_TTL_S = 300.0                                                    
_BUS_DOWN_TTL_S = 30.0                                                     


def _bus_probe() -> bool:
    if os.environ.get("AT_SPI_BUS_ADDRESS"):
        return True
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync(
            "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress",
            None, GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 1000,
            None)
        return bool(reply and reply.unpack()[0])
    except Exception:
        return False


def a11y_bus_ok(clock=time.monotonic) -> bool:
    now = clock()
    hit = _BUS_CACHE.get("ok")
    if hit is not None:
        ok, at = hit
        if now - at < (_BUS_OK_TTL_S if ok else _BUS_DOWN_TTL_S):
            return ok
    ok = _bus_probe()
    _BUS_CACHE["ok"] = (ok, now)
    return ok


class AtspiTree(ElementTree):

    def __init__(self, *, focused=None, clients=None, atspi=None,
                 clock=time.monotonic, snap=True, read_text=False,
                 budget_s=WALK_BUDGET_S):
        self._focused_fn, self._clients_fn = focused, clients
        self._atspi, self._clock = atspi, clock
                                                                            
                                                                         
        self._snap = snap
        # Text is read only for a caller that asks for it.
        self._reads = read_text
        # Asked with the bound window before any of its text is read.
        self.refuses = None
        self.refused = False
        self._budget_s = budget_s
        self._max_depth = TEXT_MAX_DEPTH if read_text else MAX_DEPTH
        self._pictures: list = []
        self._bound = None
        self._by_pid = False
        self._sure = False
        self._loaded = False
        self._state = (OK, "")
        self._name = ""
        self._frame = None
        self._els: list = []
        self._texts: list = []
        self._fixed: list = []
        self._terminal: list = []
        self._fields: list = []
        self.has_field = False
        self._focus: dict = {}
        self.truncated = False

                                                                    
    def _focused(self) -> dict:
        if self._focused_fn is not None:
            return self._focused_fn() or {}
        from . import hypr
        w = hypr.query("activewindow")
        return w if isinstance(w, dict) else {}

    def _clients(self) -> list:
        if self._clients_fn is not None:
            return self._clients_fn() or []
        from . import hypr
        c = hypr.query("clients")
        return c if isinstance(c, list) else []

    def _load_atspi(self):
        if self._atspi is not None:
            return self._atspi
        if not a11y_bus_ok():
            raise TreeUnavailable(
                "accessibility bus not running (at-spi-bus-launcher)")
        try:
            import gi
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi
        except (ImportError, ValueError) as e:
            raise TreeUnavailable(
                "gi/Atspi bindings not installed (python-gobject, "
                f"at-spi2-core): {type(e).__name__}") from None
        self._atspi = Atspi
        return Atspi

                                                                    
    def state(self) -> tuple:
        self._load()
        return self._state

    def app_name(self) -> str:
        self._load()
        return self._name

    def focused_frame(self):
        self._load()
        return self._frame

    def _elements(self) -> list:
        self._load()
        return self._els

    def texts(self) -> list:
        self._load()
        return self._texts

    def fixed_texts(self) -> list:
        self._load()
        return self._fixed

    def terminal_texts(self) -> list:
        self._load()
        return self._terminal

    def field_texts(self) -> list:
        self._load()
        return self._fields

    def reads_window(self, address=None) -> bool:
        """Whether the text surely comes from the focused window, and from
        the one at `address` when that is given."""
        if self.bound() is None or not self._sure:
            return False
        return not address or address == self._focus.get("address")

    def bound(self):
        self._load()
        return self._bound if self._state[0] == OK else None

    def bound_window(self) -> dict:
        """The compositor's window that the tree was bound against.

        `by_pid` is False when only the app's name matched.
        """
        if self.bound() is None:
            return {}
        return {**self._focus, "by_pid": self._by_pid}

    def occluded(self, rect) -> bool:
        self._load()
        focus = self._focus
        if not focus or focus.get("floating"):
            return False
        cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
        ws = (focus.get("workspace") or {}).get("id")
        try:
            clients = self._clients()
        except Exception:
            return False
        for c in clients:
            if not isinstance(c, dict) or c.get("address") == focus.get(
                    "address"):
                continue
            if not c.get("mapped", True) or c.get("hidden"):
                continue
            if not c.get("floating") or (c.get("workspace") or {}).get(
                    "id") != ws:
                continue
            try:
                at, size = c["at"], c["size"]
            except KeyError:
                continue
            if contains((at[0], at[1], size[0], size[1]), cx, cy):
                return True
        return False

                                                                    
    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            self._bind_and_walk()
        except TreeUnavailable as e:
            self._state = (UNAVAILABLE, str(e))
        except Exception as e:                                         
            self._state = (UNAVAILABLE,
                           f"AT-SPI call failed: {type(e).__name__}")

    def _bind_and_walk(self) -> None:
        atspi = self._load_atspi()
        try:
            self._focus = self._focused()
        except Exception as e:
            raise TreeUnavailable(f"compositor query failed: "
                                  f"{type(e).__name__}") from None
        at, size = self._focus.get("at"), self._focus.get("size")
        if not (isinstance(at, list) and isinstance(size, list)
                and len(at) == 2 and len(size) == 2):
            self._state = (UNBOUND, "no focused window")
            return
        desktop = atspi.get_desktop(0)
        n = desktop.get_child_count()
        if n <= 0:
            raise TreeUnavailable("AT-SPI registry has no applications")
        cls = str(self._focus.get("class") or "")
        pid = self._focus.get("pid")
        by_pid, by_name = [], []
        for i in range(n):
            app = desktop.get_child_at_index(i)
            if app is None:
                continue
            if isinstance(pid, int) and pid > 0\
                    and app.get_process_id() == pid:
                by_pid.append(app)
            elif cls and (app.get_name() or "").casefold() == cls.casefold():
                by_name.append(app)
        apps = by_pid or by_name
        top = self._pick_toplevel(atspi, apps,
                                  str(self._focus.get("title") or ""))
        if top is None:
            self._state = (UNBOUND, "no toplevel binds to the focused "
                                    "window")
            return
        app, frame = top
        self._by_pid = bool(by_pid)
        # One of several windows is only known by a title no other one has.
        named = [f.get_name() or "" for a in apps for f in (
            a.get_child_at_index(j) for j in range(a.get_child_count()))
            if f is not None]
        title = self._focus.get("title")
        self._sure = self._by_pid and (
            sum(a.get_child_count() for a in apps) == 1
            or (frame.get_name() or "") == title and named.count(title) == 1)
        self._name = app.get_name() or ""
        self._frame = (int(at[0]), int(at[1]), int(size[0]), int(size[1]))
        self._bound = (atspi, app, frame, self._frame)
        if self.refuses is not None and self.refuses(
                {**self._focus, "by_pid": self._by_pid}):
            self.refused = True
            self._state = (UNBOUND, "the window may not be read")
            return
        if self._snap:
            self._walk(atspi, frame)

    @staticmethod
    def _pick_toplevel(atspi, apps, title):
        frames = []
        for app in apps:
            for j in range(app.get_child_count()):
                f = app.get_child_at_index(j)
                if f is not None and (f.get_role_name() or "")\
                        in _TOPLEVEL_ROLES:
                    frames.append((app, f))
        active = [af for af in frames if af[1].get_state_set().contains(
            atspi.StateType.ACTIVE)]
        if len(active) == 1:
            return active[0]
        titled = [af for af in (active or frames)
                  if title and (af[1].get_name() or "") == title]
        return titled[0] if len(titled) == 1 else None

    def _walk(self, atspi, frame) -> None:
        deadline = self._clock() + self._budget_s
        ox, oy = self._frame[0], self._frame[1]
        title = frame.get_name() or ""
        if not _showing(atspi, frame):
            # A hidden toplevel can keep a full, stale tree. Do not read it.
            self.truncated = self.truncated or self._reads
            return
        stack = [(frame, 0, "", False)]
        while stack:
            if len(self._els) >= MAX_NODES or self._clock() > deadline:
                self.truncated = True
                return
            node, depth, inside, secret = stack.pop()
            if depth > 0:
                if not _showing(atspi, node):
                    # Never descend into a hidden parent. A child that still
                    # reports SHOWING must not leak its text into the read.
                    self.truncated = self.truncated or self._reads
                    continue
                if self._reads and not secret:
                    secret = _secret(atspi, node)
                if self._reads:
                    # A field without a size can still hold visible text.
                    inside = _context(atspi, node, inside)
                el = self._element(atspi, node, ox, oy, title)
                if el is None:
                    if self._reads and _shown_without_extents(atspi, node):
                        self.truncated = True
                else:
                    self._els.append(el)
                    if secret and self._reads:
                        self.truncated = True
                    elif self._reads:
                        self._read_node(atspi, node, el, inside)
            if depth >= self._max_depth:
                if node.get_child_count() > 0:
                    self.truncated = True
                continue
            for k in range(node.get_child_count() - 1, -1, -1):
                child = node.get_child_at_index(k)
                if child is None:
                    self.truncated = self.truncated or self._reads
                else:
                    stack.append((child, depth + 1, inside, secret))
        self._match_pictures()

    def _match_pictures(self) -> None:
        """A picture's name is unread text unless a whole line repeats it."""
        def lines(texts):
            return {" ".join(x.split()) for t in texts
                    for x in t.splitlines()}
        outside, everywhere = lines(self._fixed), lines(self._texts)
        if any(name not in (everywhere if inside else outside)
               for name, inside in self._pictures):
            self.truncated = True

    def _read_node(self, atspi, node, el, inside: str) -> None:
        hidden = _has_hidden_child(atspi, node)
        if hidden:
            # A parent Text node can include characters from hidden children.
            # Reject the whole parent read instead of absorbing that text.
            self.truncated = True
        got = "" if hidden else self._read_text(atspi, node, inside)
        # A picture larger than an icon can show words nobody can read here.
        if el.role in UNREAD_ROLES\
                or el.role == "image" and max(el.rect[2:]) > ICON_MAX_PX:
            self.truncated = True
        if hidden:
            return
        if not el.label or el.label in " ".join(got.split()):
            return
        if el.role in NAMED_ROLES:
            self._keep(el.label, inside)
        elif el.role == "image":
            self._pictures.append((el.label, inside))
        elif el.role not in CONTAINER_ROLES:
            self.truncated = True

    def _read_text(self, atspi, node, inside: str) -> str:
        try:
            iface = node.get_text_iface()
            if iface is None:
                return ""
            self.has_field = self.has_field or bool(inside)
            n = min(iface.get_character_count(), TEXT_CHAR_CAP)
            if n >= TEXT_CHAR_CAP:
                self.truncated = True
            got = atspi.Text.get_text(iface, 0, n) if n > 0 else ""
        except Exception:
            self.truncated = True
            return ""
        got = got or ""
        if _EMBEDDED in got:
            # A child inside a sentence leaves a hole in the line.
            if got.replace(_EMBEDDED, "").strip():
                self.truncated = True
            got = got.replace(_EMBEDDED, " ")
        if got.strip():
            self._keep(got, inside)
        return got

    def _keep(self, text: str, inside: str) -> None:
        from . import report
        clean = report.redact_secrets(text)
        if clean != text:
            self.truncated = True
        self._texts.append(clean)
        if inside == "terminal":
            self._terminal.append(clean)
        elif inside:
            self._fields.append(clean)
        else:
            self._fixed.append(clean)

    @staticmethod
    def _element(atspi, node, ox, oy, title):
        if not _showing(atspi, node):
            return None
        comp = node.get_component_iface()
        if comp is None:
            return None
        e = comp.get_extents(atspi.CoordType.WINDOW)
        if e.width <= 0 or e.height <= 0:
            return None
        return Element(label=" ".join((node.get_name() or "").split()),
                       role=node.get_role_name() or "",
                       rect=(ox + e.x, oy + e.y, e.width, e.height),
                       window=title)


def _showing(atspi, node) -> bool:
    try:
        return bool(node.get_state_set().contains(atspi.StateType.SHOWING))
    except Exception:
        return False


def _has_hidden_child(atspi, node) -> bool:
    """Whether a direct child is hidden and may leak through this node."""
    try:
        n = node.get_child_count()
        for k in range(n):
            child = node.get_child_at_index(k)
            if child is None or not _showing(atspi, child):
                return True
        return False
    except Exception:
        return True


_TYPED_INTO = frozenset({"entry", "password text", "terminal"})


def _context(atspi, node, inside: str) -> str:
    """Whether a node's text is in a terminal, in a field, or neither ("")."""
    role = node.get_role_name() or ""
    if role == "terminal":
        return "terminal"
    if not inside and _editable(atspi, node, role):
        return "field"
    return inside


def _editable(atspi, node, role: str) -> bool:
    if role in _TYPED_INTO:
        return True
    try:
        return node.get_state_set().contains(atspi.StateType.EDITABLE)
    except Exception:
        return True


def _secret(atspi, node) -> bool:
    """Whether nothing under this node may be read."""
    from . import elements
    try:
        role = node.get_role_name() or ""
        if role in elements.PASSWORD_ROLES:
            return True
        if not elements._sensitive(node.get_name() or "", role):
            return False
    except Exception:
        return True
    return role in _SECRET_FIELD_ROLES or _editable(atspi, node, role)


def _shown_without_extents(atspi, node) -> bool:
    """A node on screen that has words but no place or no size."""
    try:
        if not node.get_state_set().contains(atspi.StateType.SHOWING):
            return False
        text = node.get_text_iface()
        if node.get_component_iface() is not None:
            return text is not None and text.get_character_count() > 0\
                or bool(node.get_name())\
                and (node.get_role_name() or "") in NAMED_ROLES
        return bool(node.get_name()) or text is not None
    except Exception:
        return True


def default_tree(*, read_text: bool = False,
                 budget_s: float = WALK_BUDGET_S) -> ElementTree:
    try:
        from . import hypr
        if not hypr.available():
            return UnavailableTree("no Hyprland session to bind against")
    except Exception as e:
        return UnavailableTree(f"compositor probe failed: "
                               f"{type(e).__name__}")
    return AtspiTree(read_text=read_text, budget_s=budget_s)


def tree_to_fixture(app: str, frame, elements, *, windows=None,
                    state: str = OK, reason: str = "") -> dict:
    wins = windows or [{"title": "main", "frame": list(frame),
                        "focused": True,
                        "elements": [_el_json(e) for e in elements]}]
    return {"format": FIXTURE_FORMAT, "app": app, "state": state,
            "reason": reason, "windows": wins}


def _el_json(e) -> dict:
    if isinstance(e, dict):
        return e
    return {"label": e.label, "role": e.role, "rect": list(e.rect)}
