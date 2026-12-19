import dataclasses
import json
import math
import pathlib
import re
import socket
import time

                                                                        
MAX_LINE = 4 * 1024 * 1024                                    
MAX_SKIP = 16                                                      
MAX_REQ_BYTES = 64 * 1024                                          
CONNECT_S = 0.4                                         
READ_S = 3.5                                                     
SCREENSHOT_READ_S = 15.0                                      
PENDING_CAP = 16                                                  
ID_CAP = 256                                                 
STR_CAP = 512                                            
ELEMENT_CAP = 1024                                        
FLAT_CAP = 256                                                  
INSPECT_NODES = 4096                                          
EVIDENCE_CAP = 256 * 1024                                         
RECT_MAX = 32768.0                                                    
SLACK_PX = 8.0                                                            

_METHOD = re.compile(r"^[A-Za-z][A-Za-z0-9_.]{0,63}$")
_APP_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_TOO_LONG = object()
_MISSING = object()

                                                                     
_VOLATILE = frozenset({
    "fps", "audioclock", "dropped", "shown", "preroll"})

_LOOPBACK = ("127.0.0.1", "localhost", "::1")


class ControlError(Exception):

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        super().__init__(f"{code}: {detail}" if detail else code)


def _clean(v, cap: int = STR_CAP) -> str:
    s = "".join(ch for ch in str(v or "")
                if ch >= " " and ch != "\x7f")
    return s[:cap]


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _rect(v):
    if isinstance(v, dict):
        v = [v.get("x"), v.get("y"),
             v.get("width", v.get("w")), v.get("height", v.get("h"))]
    if not isinstance(v, (list, tuple)) or len(v) != 4:
        return None
    r = tuple(_num(n) for n in v)
    if any(n is None for n in r):
        return None
    x, y, w, h = r
    if w <= 0 or h <= 0 or abs(x) > RECT_MAX or abs(y) > RECT_MAX\
            or w > RECT_MAX or h > RECT_MAX:
        return None
    return r


def _bounded(v, depth=0, _b=None):
    b = _b if _b is not None else [INSPECT_NODES]
    if b[0] <= 0:
        return None
    b[0] -= 1
    if isinstance(v, dict):
        return {str(_clean(k, 64)): _bounded(val, depth + 1, b)
                for k, val in list(v.items())[:256]} if depth < 6 else None
    if isinstance(v, (list, tuple)):
        return [_bounded(x, depth + 1, b)
                for x in list(v)[:512]] if depth < 6 else None
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return v if math.isfinite(v) else _clean(v, 32)
    return _clean(v)


def _elements(res, cap: int = ELEMENT_CAP) -> list:
    raw = res.get("elements") if isinstance(res, dict) else res
    out = []
    for el in (raw[:cap] if isinstance(raw, list) else []):
        if not isinstance(el, dict):
            continue
        rect = _rect(el.get("rect"))
        if rect is None:
            continue
        el_id = _clean(el.get("id"), ID_CAP)
        if not el_id:
            continue
        out.append({"id": el_id,
                    "label": _clean(el.get("label"), ID_CAP),
                    "rect": rect})
    return out


class ControlClient:

    def __init__(self, host: str = "127.0.0.1", port: int = 9876, *,
                 connect_s: float = CONNECT_S, read_s: float = READ_S,
                 max_line: int = MAX_LINE, max_skip: int = MAX_SKIP,
                 element_cap: int = ELEMENT_CAP):
        host = str(host or "").strip("[]")
        if host.lower() not in _LOOPBACK:
            raise ValueError(f"control host must be loopback, got "
                             f"{host!r}")
        port = int(port)
        if not 1 <= port <= 65535:
            raise ValueError(f"bad control port {port!r}")
        self.host, self.port = host, port
        self.connect_s = max(0.05, min(float(connect_s), 10.0))
        self.read_s = max(0.1, min(float(read_s), 60.0))
        self.max_line = int(max_line)
        self.max_skip = int(max_skip)
        self.element_cap = int(element_cap)
        self.malformed = 0
        self._sock = None
        self._buf = b""
        self._seq = 0

                                                                    
    def open(self) -> "ControlClient":
        self.close()
        try:
            s = socket.create_connection((self.host, self.port),
                                         timeout=self.connect_s)
        except socket.timeout:
            raise ControlError("timeout", "connect timed out") from None
        except OSError as e:
            raise ControlError("down", str(e)) from None
        try:
            s.settimeout(self.read_s)
        except OSError:
            pass
        self._sock = s
        self._buf = b""
        return self

    def close(self) -> None:
        s, self._sock = self._sock, None
        if s is not None:
            try:
                s.close()
            except OSError:
                pass

    def __enter__(self):
        return self.open()

    def __exit__(self, *a):
        self.close()
        return False

                                                                    
    def _readline(self, deadline: float):
        over = False
        while True:
            nl = self._buf.find(b"\n")
            if nl >= 0:
                raw, self._buf = self._buf[:nl], self._buf[nl + 1:]
                return _TOO_LONG if over or len(raw) > self.max_line\
                    else raw
            if len(self._buf) > self.max_line:
                over, self._buf = True, b""
            left = deadline - time.monotonic()
            if left <= 0:
                raise ControlError("timeout", "read timed out")
            try:
                self._sock.settimeout(left)
                data = self._sock.recv(65536)
            except socket.timeout:
                raise ControlError("timeout", "read timed out") from None
            except OSError as e:
                raise ControlError("down", str(e)) from None
            if not data:
                if self._buf and not over:
                    raw, self._buf = self._buf, b""
                    return raw                                    
                return None
            self._buf += data

    def _reply(self, deadline: float):
        skipped = 0
        while True:
            raw = self._readline(deadline)
            if raw is None:
                raise ControlError("down", "connection closed")
            ok = False
            if raw is not _TOO_LONG and raw.strip():
                try:
                    obj = json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    obj = None
                if isinstance(obj, dict):
                    oid = obj.get("id")
                    known = ("ok" in obj or "result" in obj
                             or "error" in obj)
                                                                
                                                                   
                    ok = known and (oid is None or oid == self._seq)
            if not ok:
                self.malformed += 1
                skipped += 1
                if skipped > self.max_skip:
                    raise ControlError(
                        "protocol", f">{self.max_skip} malformed reply "
                                    "lines")
                continue
            if obj.get("ok") is False or "error" in obj:
                raise ControlError(
                    "refused",
                    _clean(obj.get("error") or "control error", 200))
            return obj.get("result")

    def _call(self, method: str, params: dict | None, read_s: float):
        self._seq += 1
        body = json.dumps({"id": self._seq, "method": method,
                           "params": params or {}},
                          separators=(",", ":"))
        if len(body) > MAX_REQ_BYTES:
            raise ControlError("protocol", "request over size bound")
        try:
            self._sock.sendall(body.encode() + b"\n")
        except (OSError, AttributeError) as e:
            raise ControlError("down", str(e)) from None
        return self._reply(time.monotonic() + read_s)

    def call(self, method: str, params: dict | None = None, *,
             read_s: float | None = None, sanitize=_bounded):
        if not _METHOD.match(method or ""):
            raise ValueError(f"bad control method {method!r}")
        wait = self.read_s if read_s is None else max(0.1, float(read_s))
        try:
            if self._sock is None:
                self.open()
            res = self._call(method, params, wait)
            return sanitize(res) if sanitize else res
        except ControlError as e:
            if e.code == "refused":
                raise
                                                                   
                                                               
            self.open()
            try:
                res = self._call(method, params, wait)
            except ControlError:
                self.close()                                       
                raise
            return sanitize(res) if sanitize else res

                                                                    
    def elements(self, prefix: str = "") -> list:
        params = {"prefix": _clean(prefix, 128)} if prefix else None
        return _elements(self.call("ui.elements", params,
                                   sanitize=None), self.element_cap)

    def inspect(self) -> dict:
        res = self.call("ui.inspect")
        return res if isinstance(res, dict) else {}

    def screenshot(self, panel: str = "", path: str = "") -> dict:
        params = {}
        if panel:
            params["panel"] = _clean(panel, 128)
        if path:
            params["path"] = _clean(path, 512)
        res = self.call("ui.screenshot", params,
                        read_s=SCREENSHOT_READ_S)
        return res if isinstance(res, dict) else {}


@dataclasses.dataclass(frozen=True)
class Endpoint:
    app: str
    host: str
    port: int
    match: tuple                                                   


BUILTIN = (
    Endpoint("filmcraft", "127.0.0.1", 9876, ("filmcraft",)),
)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def _parse_endpoint(app: str, val) -> Endpoint | None:
    if not _APP_KEY.match(str(app or "")):
        return None
    host, port, match = "127.0.0.1", None, ()
    if isinstance(val, dict):
        host = str(val.get("host") or host)
        port = val.get("port")
        m = val.get("match")
        match = tuple(_norm(p) for p in str(m).split(",") if _norm(p))\
            if m else ()
    elif isinstance(val, (str, int, float)):
                                                                    
                                                                   
        h, sep, p = str(val).strip().rpartition(":")
        if sep:
            host = h.strip() or host
        port = p
    if host.strip("[]").lower() not in _LOOPBACK:
        return None                                                
    try:
        port = int(str(port).strip())
    except (TypeError, ValueError):
        return None
    if not 1 <= port <= 65535:
        return None
    return Endpoint(str(app), host, port, match or (_norm(app),))


_SETTING_KEYS = frozenset({
    "connect_timeout_s", "read_timeout_s", "rect_slack_px",
    "element_cap"})


def _config_entries(cfg) -> list:
    out = []
    c = (cfg or {}).get("control")
    if isinstance(c, dict):
        for app, val in c.items():
            if str(app) in _SETTING_KEYS:
                continue
            ep = _parse_endpoint(app, val)
            if ep:
                out.append(ep)
    for sec, tbl in (cfg or {}).items():
                                                                       
        if isinstance(sec, str) and sec.startswith("control.")\
                and isinstance(tbl, dict):
            ep = _parse_endpoint(sec.split(".", 1)[1], tbl)
            if ep:
                out.append(ep)
    return out


class AppControlRegistry:

    def __init__(self, cfg: dict | None = None):
        self.entries = {ep.app: ep for ep in BUILTIN}
        for ep in _config_entries(cfg):
            self.entries[ep.app] = ep

    def match(self, win: dict | None) -> Endpoint | None:
        if not isinstance(win, dict):
            return None
        hays = [_norm(win.get(k)) for k in
                ("class", "initialClass", "title", "initialTitle")]
        hays = [h for h in hays if h]
        if not hays:
            return None
        best = None
        for ep in self.entries.values():
            for pat in ep.match:
                if not pat:
                    continue
                hit = any(h == pat or (len(pat) >= 3 and len(h) >= 3
                                       and (pat in h or h in pat))
                          for h in hays)
                if hit and (best is None or len(pat) > len(best[0])):
                    best = (pat, ep)                                  
        return best[1] if best else None


def _clients():
    from . import verify
    return verify._clients()


def _activewindow():
    from . import hypr
    return hypr.query("activewindow")


def _resolve(v, fn):
    from . import verify
    return verify._resolve(v, fn)


def _client_bounds(c: dict):
    if not isinstance(c, dict):
        return None
    at, size = c.get("at"), c.get("size")
    if isinstance(at, (list, tuple)) and isinstance(size, (list, tuple))\
            and len(at) >= 2 and len(size) >= 2:
        vals = [_num(at[0]), _num(at[1]), _num(size[0]), _num(size[1])]
    else:
        vals = [_num(c.get("x")), _num(c.get("y")),
                _num(c.get("width", c.get("w"))),
                _num(c.get("height", c.get("h")))]
    if any(v is None for v in vals) or vals[2] <= 0 or vals[3] <= 0:
        return None
    return tuple(vals)


def _cua_bounds(cua, win: dict):
    try:
        listing = cua.list_windows(timeout=0.8)
    except Exception:
        return None
    wins = listing.get("windows") if isinstance(listing, dict) else None
    if not isinstance(wins, list):
        return None
    want = _norm(win.get("title") or win.get("class"))
    pid = win.get("pid")
    for w in wins:
        if not isinstance(w, dict):
            continue
        if pid is not None and w.get("pid") != pid:
            continue
        fb = w.get("frame") or w.get("bounds") or {}
        b = _client_bounds({
            "x": fb.get("x"), "y": fb.get("y"),
            "w": fb.get("width", fb.get("w")),
            "h": fb.get("height", fb.get("h"))})
        if b is None:
            continue
        if pid is not None:
            return b
        have = _norm(w.get("title") or w.get("class"))
        if want and (want in have or have in want):
            return b
    return None


def focused_window(clients=None, active=None, cua=None) -> dict | None:
    aw = _resolve(active, _activewindow)
    if not isinstance(aw, dict):
        return None
    win = {"class": aw.get("class") or "",
           "initialClass": aw.get("initialClass") or "",
           "title": aw.get("title") or "",
           "initialTitle": aw.get("initialTitle") or "",
           "address": aw.get("address") or "",
           "pid": aw.get("pid")}
    if not (win["class"] or win["title"]):
        return None
    listing = _resolve(clients, _clients)
    bounds = None
    if isinstance(listing, list):
        addr = win["address"]
        for c in listing:
            if not isinstance(c, dict):
                continue
            same = (addr and c.get("address") == addr) or\
                (not addr and win["class"]
                 and _norm(c.get("class")) == _norm(win["class"]))
            if same:
                bounds = _client_bounds(c)
                break
    if bounds is None:
        bounds = _client_bounds(aw)                                    
    if bounds is None and cua is not None:
        bounds = _cua_bounds(cua, win)
    win["bounds"] = bounds
    return win


def channel(cfg: dict | None, win: dict | None = None, **kw):
    win = win if win is not None else focused_window(**kw)
    if win is None:
        return None
    ep = AppControlRegistry(cfg).match(win)
    return (ep, win) if ep else None


def _inside(rect, bounds, slack: float) -> bool:
    cx, cy = rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0
    return (bounds[0] - slack <= cx <= bounds[0] + bounds[2] + slack
            and bounds[1] - slack <= cy <= bounds[1] + bounds[3] + slack)


def _win_scale(win: dict, mons) -> float:
    b = win.get("bounds")
    if not b or not isinstance(mons, list):
        return 1.0
    cx, cy = b[0] + b[2] / 2.0, b[1] + b[3] / 2.0
    for m in mons:
        if not isinstance(m, dict):
            continue
        s = _num(m.get("scale")) or 1.0
        mw = (_num(m.get("width")) or 0) / s
        mh = (_num(m.get("height")) or 0) / s
        if mw <= 0 or mh <= 0:
            continue
        if m.get("x", 0) <= cx < m.get("x", 0) + mw\
                and m.get("y", 0) <= cy < m.get("y", 0) + mh:
            return s
    return 1.0


def resolve_rect(rect, win: dict, *, ppt=None, mons=None,
                 slack: float = SLACK_PX):
    r = _rect(rect)
    bounds = win.get("bounds") if isinstance(win, dict) else None
    if r is None or bounds is None:
        return None
    x, y, w, h = r
    tries = [(bounds[0] + x, bounds[1] + y, w, h),                     
             (x, y, w, h)]                                          
    p = _num(ppt)
    scale = _win_scale(win, mons)
    if p and p > 0 and scale > 0:
        f = scale / p                                               
        if abs(f - 1.0) > 1e-6:
            tries += [(bounds[0] + x * f, bounds[1] + y * f,
                       w * f, h * f), (x * f, y * f, w * f, h * f)]
    for g in tries:
        if _inside(g, bounds, slack):
            return g
    return None


_BEFORE: dict = {}
_BEFORE_TTL_S = 120.0                                             
_BEFORE_GRACE_S = 0.5                                                 


def _turn_id() -> str:
    try:
        from . import trace as _trace
        return _trace.current() or ""
    except Exception:
        return ""


def note_before(turn: str, app: str, inspect: dict, elements: list,
                hit: dict | None = None,
                cap: int = ELEMENT_CAP) -> None:
    if not turn or not app:
        return
    _BEFORE[(turn, app)] = {
        "at": time.monotonic(),
        "inspect": inspect if isinstance(inspect, dict) else {},
                                                                
                                                                   
        "elements": _elements(list(elements or [])[:cap], cap),
        "hit": hit}
    while len(_BEFORE) > PENDING_CAP:
        _BEFORE.pop(next(iter(_BEFORE)))


def _pending(turn: str, app: str, step=None):
    snap = _BEFORE.pop((turn, app), None)
    if snap is None:
        snap = _BEFORE.pop((_turn_id(), app), None)
    if snap is None:
        return None
    at = snap.get("at")
    if at is None or time.monotonic() - at > _BEFORE_TTL_S:
        return None                                                
    aim = (step or {}).get("aim_mono")
    if aim is not None and at < aim - _BEFORE_GRACE_S:
        return None                                             
    return snap


def _abstain(detail: str) -> dict:
    from . import verify
    return verify._abstain(detail)


def _flat(v, prefix: str = "", out: dict | None = None,
          depth: int = 0) -> dict:
    if out is None:
        out = {}
    if len(out) >= FLAT_CAP or depth > 6:
        return out
    if isinstance(v, dict):
        for k, val in list(v.items())[:128]:
            key = f"{prefix}.{k}" if prefix else str(k)
            _flat(val, key, out, depth + 1)
    elif isinstance(v, (list, tuple)):
        out[prefix] = f"list[{len(v)}]"
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        out[prefix] = v if math.isfinite(v) else "nan"
    else:
        out[prefix] = v
    return out


def _ids(elements) -> dict:
    return {e["id"]: e for e in elements or []
            if isinstance(e, dict) and e.get("id")}


def _diff_vote(before: dict, after: dict) -> dict:
    changed = []
    fb, fa = _flat(before.get("inspect")), _flat(after.get("inspect"))
    for k in sorted(set(fb) | set(fa)):
        leaf = str(k).rsplit(".", 1)[-1].lower()
        if leaf in _VOLATILE:
            continue
        if fb.get(k, _MISSING) != fa.get(k, _MISSING):
            changed.append(str(k))
    be, ae = _ids(before.get("elements")), _ids(after.get("elements"))
    added = sorted(set(ae) - set(be))
    gone = sorted(set(be) - set(ae))
    moved = sorted(e for e in set(be) & set(ae)
                   if be[e].get("rect") != ae[e].get("rect"))
    if added:
        changed.append(f"+{len(added)} elements ({','.join(added[:3])})")
    if gone:
        changed.append(f"-{len(gone)} elements ({','.join(gone[:3])})")
    if moved:
        changed.append(f"~{len(moved)} moved ({','.join(moved[:3])})")
    if changed:
        return {"vote": "landed",
                "detail": _clean("; ".join(changed[:8]), 200)}
    return {"vote": "missed",
            "detail": "ui.inspect/elements identical"}


def _write_json(path: pathlib.Path, obj) -> None:
    try:
        text = json.dumps(_bounded(obj), ensure_ascii=False,
                          separators=(",", ":"))
        path.write_text(text[:EVIDENCE_CAP])
    except (OSError, ValueError, TypeError):
        pass


def verify_rung(ctx) -> dict:
    try:
        tdir = pathlib.Path(str(ctx.turn_dir))
    except Exception:
        return _abstain("no turn dir")
    ch = channel(getattr(ctx, "cfg", None))
    if ch is None:
        return _abstain("no control channel for the focused app")
    ep, _win = ch
    snap = _pending(tdir.parent.name, ep.app,
                    step=getattr(ctx, "step", None))
    if snap is None:
        return _abstain("no pre-dispatch snapshot")
    st = settings(getattr(ctx, "cfg", None))
    try:
        with ControlClient(ep.host, ep.port,
                           connect_s=min(st["connect_s"], 1.0),
                           read_s=st["read_s"],
                           element_cap=st["element_cap"]) as c:
            after = {"inspect": c.inspect(), "elements": c.elements()}
    except ControlError as e:
        return _abstain(f"channel {e.code}: {_clean(e)[:80]}")
    except Exception as e:
        return _abstain(f"channel error: {_clean(e)[:80]}")
                                                                  
                                                              
    _write_json(tdir / "control_before.json",
                {"inspect": snap["inspect"], "elements": snap["elements"],
                 "hit": snap.get("hit")})
    _write_json(tdir / "control_after.json", after)
    return _diff_vote(snap, after)


def _f(v, default: float) -> float:
    try:
        r = float(v)
    except (TypeError, ValueError):
        return default
    return r if math.isfinite(r) else default


def settings(cfg: dict | None) -> dict:
    c = (cfg or {}).get("control") or {}
    if not isinstance(c, dict):
        c = {}
    return {
        "connect_s": min(max(_f(c.get("connect_timeout_s"),
                             CONNECT_S), 0.05), 10.0),
        "read_s": min(max(_f(c.get("read_timeout_s"), READ_S), 0.1),
                      60.0),
        "slack_px": _f(c.get("rect_slack_px"), SLACK_PX),
        "element_cap": int(_f(c.get("element_cap"), ELEMENT_CAP)),
    }


def register() -> None:
    try:
        from . import verify
        verify.register_rung("control", verify_rung)
    except Exception:
        pass


register()
