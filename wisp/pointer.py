import dataclasses
import logging
import os
import struct
import subprocess

from . import cancel as _cancel
from . import cua as _cua
from . import delivery as _delivery
from . import hypr
from . import platform
from . import realinput
from . import send as _send
from . import vpointer as _vp

NAMES = ("cua", "hyprcursor", "ydotool", "wlrctl", "vpointer", "guide")
_ARGV_TIMEOUT_S = 10


@dataclasses.dataclass(frozen=True)
class Outcome:
    ok: bool
    backend: str | None = None                                         
    error: str = ""                                                    
    delivery: str = ""                                                


class Backend:
    name = ""
    capabilities: frozenset = frozenset()
    coordinate_space = "logical"
    drives = True

    def available(self) -> bool:
        raise NotImplementedError

    def health(self) -> dict:
        ok = self.available()
        return {"name": self.name, "ok": ok,
                "detail": "" if ok else self.unavailable_hint()}

    def unavailable_hint(self) -> str:
        return f"{self.name} not available"

    def move(self, x: int, y: int) -> bool:
        return False

    def click(self, x: int, y: int) -> bool:
        return False

    def scroll(self, dx: int, dy: int) -> bool:
        return False

    def cancel(self) -> None:


        pass


class CuaBackend(Backend):
    name = "cua"
                                                                     
                                                              
    capabilities = frozenset({"background", "no_focus_steal"})
    coordinate_space = "desktop"

    def __init__(self, client: _cua.Cua | None = None,
                 timeout_s: float = _cua.CLICK_TIMEOUT_S):
        self._client = client
        self._timeout_s = timeout_s
        self.last_error = ""

    @property
    def client(self) -> _cua.Cua:
        if self._client is None:
            from .pipeline import hypr_env
            self._client = _cua.Cua(timeout_s=self._timeout_s,
                                    env=hypr_env())
        return self._client

    def available(self) -> bool:
        return bool(platform._cua_live())

    def unavailable_hint(self) -> str:
        return "cua-driver not on PATH or its socket is missing"

    def _do(self, fn, x, y, **kw) -> bool:
        self.last_error = ""
        try:
            fn(x, y, **kw)
            return True
        except _cua.CuaError as e:
            self.last_error = e.cua_code
            return False

                                                                      
    def move(self, x, y) -> bool:
        return self._do(self.client.move_cursor, x, y,
                        session=_cua.SESSION)

    def click(self, x, y) -> bool:
        return self._do(self.client.click, x, y, session=_cua.SESSION)


def _run_argv(cmds: list) -> bool:
    from .pipeline import hypr_env
    for c in cmds:
        realinput.check()                                             
        try:
            out = _send.send(_cancel.run, c, capture_output=True,
                             env=hypr_env(), timeout=_ARGV_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError):
            return False
        if not out.sent:                             
            return False
        r = out.value
        if r.returncode != 0:
            return False
    return True


class ArgvBackend(Backend):
    def move(self, x, y) -> bool:
        return _run_argv(platform.pointer_cmds(x, y, self.name,
                                               click=False))

    def click(self, x, y) -> bool:
        return _run_argv(platform.pointer_cmds(x, y, self.name,
                                               click=True))


class HyprcursorBackend(ArgvBackend):
    name = "hyprcursor"

    def available(self) -> bool:
        return bool(platform._which("hyprctl") and platform._which("ydotool"))

    def unavailable_hint(self) -> str:
        return "needs hyprctl and ydotool"


class YdotoolBackend(ArgvBackend):
    name = "ydotool"
    capabilities = frozenset({"scroll"})

    def available(self) -> bool:
        return bool(platform._which("ydotool"))

    def scroll(self, dx, dy) -> bool:
        return _run_argv([["ydotool", "mousemove", "--wheel",
                           "-x", str(int(dx)), "-y", str(int(dy))]])


class WlrctlBackend(ArgvBackend):
    name = "wlrctl"

    def available(self) -> bool:
        return bool(platform._which("wlrctl"))


class VpointerBackend(Backend):
    name = "vpointer"
    capabilities = frozenset({"background", "scroll"})

    def __init__(self, env=None, layout=None):
        self._env = env
        self._layout = layout                                        

    def _env_now(self) -> dict:
        return _vp.isolated_env(self._env)

    def _bbox(self):
        if self._layout is not None:
            return self._layout()
        from . import points
        return points.logical_bbox(points.monitors())

    def available(self) -> bool:
        try:
            return os.path.exists(_vp.socket_path(self._env_now()))
        except (_vp.UinputRefused, _vp.VPointerError):
            return False

    def unavailable_hint(self) -> str:
        return ("the isolated instance's Wayland socket is not set or "
                "missing (scripts/isolated_session.py start)")

    def _geom(self):
        x, y, w, h = self._bbox()
        if w <= 0 or h <= 0:
            raise _vp.VPointerError("instance layout unreadable")
        return (w, h), (x, y)

    def _do(self, fn, *a, **kw) -> bool:
        self.last_error = ""
        try:
            fn(*a, env=self._env_now(), **kw)
            return True
        except (_vp.VPointerError, _vp.UinputRefused, struct.error) as e:
            self.last_error = str(e)[:80]
            return False

    def _at(self, fn, x, y) -> bool:
        try:
            ext, org = self._geom()
        except _vp.VPointerError as e:
            self.last_error = str(e)
            return False
        return self._do(fn, x, y, ext, origin=org)

    def move(self, x, y) -> bool:
        return self._at(_vp.move, x, y)

    def click(self, x, y) -> bool:
        return self._at(_vp.click, x, y)

    def scroll(self, dx, dy) -> bool:
        return self._do(_vp.scroll, dx, dy)


class GuideBackend(Backend):
    name = "guide"
    drives = False

    def available(self) -> bool:
        return True


class Registry:
    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg or {}
        self.isolated = _vp.is_isolated(self.cfg)
        if self.isolated:
                                                                
                                                                       
            self._b = {b.name: b for b in (VpointerBackend(),
                                           GuideBackend())}
        else:
            self._b = {b.name: b for b in (
                CuaBackend(timeout_s=self._cua_timeout()),
                HyprcursorBackend(), YdotoolBackend(),
                WlrctlBackend(), GuideBackend())}

    def _cua_timeout(self) -> float:
        try:
            ms = float((self.cfg.get("cua", {}) or {}).get(
                "timeout_ms", _cua.CLICK_TIMEOUT_S * 1000))
        except (TypeError, ValueError):
            ms = _cua.CLICK_TIMEOUT_S * 1000
        return min(max(ms, 100.0), 10000.0) / 1000.0

    def names(self) -> list:
        return list(self._b)

    def get(self, name: str) -> Backend:
        return self._b[name]

    @property
    def pin(self) -> str:
        return (self.cfg.get("pointer", {}) or {}).get("backend", "auto")

    def select(self, exclude: tuple = ()) -> Backend | None:
        auto = [b for b in self._b.values() if b.drives]
        if exclude:
            return next((b for b in auto
                         if b.name not in exclude and b.available()), None)
        want = self.pin
        if self.isolated and want in NAMES and want not in self._b:
            return None                                                      
        if want in self._b and self._b[want].drives:
            b = self._b[want]
            return b if b.available() else None
        if want == "none":
            return None
        return next((b for b in auto if b.available()), None)

                                                                        
    def _pick(self, name: str | None) -> Backend | None:
        if name:
            b = self._b.get(name)
            return b if b is not None and b.drives else None
        return self.select()

    def move(self, x: int, y: int, backend: str | None = None) -> Outcome:
        _cancel.check(); realinput.check()
        b = self._pick(backend)
        if b is None:
            return Outcome(False, None, "no_backend", "guide")
        if b.name == "vpointer":
                                                                        
            return Outcome(b.move(x, y), b.name,
                           getattr(b, "last_error", ""), "background")
                                                                     
                                                                 
        realinput.arm()
        if b.name == "cua":
            if b.move(x, y):
                realinput.expect(x, y)
                return Outcome(True, "cua", delivery="pointer")
            err = b.last_error
            _cancel.check(); realinput.check()
            return self._move_fallback(x, y, err)
        if platform.uses_hypr() and hypr.run_lua(hypr.cursor_move(x, y)):
            realinput.expect(x, y)
            return Outcome(True, "hypr", delivery="pointer")
        _cancel.check(); realinput.check()
        ok = b.move(x, y)
        if ok:
            realinput.expect(x, y)
        return Outcome(ok, b.name, delivery="pointer")

    def _move_fallback(self, x, y, err: str) -> Outcome:
        if platform.uses_hypr() and hypr.run_lua(hypr.cursor_move(x, y)):
            realinput.expect(x, y)
            return Outcome(True, "hypr", delivery="pointer")
        _cancel.check(); realinput.check()
        nxt = self.select(exclude=("cua",))
        if nxt is not None and nxt.move(x, y):
            realinput.expect(x, y)
            return Outcome(True, nxt.name, delivery="pointer")
        return Outcome(False, nxt.name if nxt else "cua", err, "pointer")

    def click(self, x: int, y: int, backend: str | None = None) -> Outcome:
        _cancel.check(); realinput.check()
        b = self._pick(backend)
        if b is None:
            return Outcome(False, None, "no_backend", "guide")
        d = _delivery.backend_delivery(b.name, "click")
        if d == "pointer":
            realinput.arm()
        ok = b.click(x, y)
        if ok and d == "pointer":
            realinput.expect(x, y)
        return Outcome(ok, b.name,
                       "" if ok else getattr(b, "last_error", "")
                       or "click_failed", d)

    def scroll(self, dx: int, dy: int) -> Outcome:
        _cancel.check(); realinput.check()
        b = self.select()
        if b is None or "scroll" not in b.capabilities:
            return Outcome(False, b.name if b else None, "unsupported",
                           "guide" if b is None else "background")
                                                                   
                                 
        return Outcome(b.scroll(dx, dy), b.name, delivery="background")

    def health(self) -> list:
        return [b.health() for b in self._b.values()]


_log = logging.getLogger("wisp.pointer")
_downgrade_logged = False


def teaching_backend(cfg: dict | None = None,
                     reg: Registry | None = None) -> Backend:
    global _downgrade_logged
    reg = reg or Registry(cfg)
                                                               
                                                                        
    got = reg._b.get(reg.pin)
    if got is not None and got.drives and got.available():
        if os.environ.get("WISP_STRICT_TEACH") == "1":
            raise AssertionError(
                f"teaching asked for a click-capable backend: {got.name}")
        if not _downgrade_logged:
            _downgrade_logged = True
            _log.warning("teaching pointer downgraded to guide "
                         "(%s can click)", got.name)
    return reg.get("guide")


def registry(cfg: dict | None = None) -> Registry:
    return Registry(cfg)
