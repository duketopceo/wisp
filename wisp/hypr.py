from __future__ import annotations

import atexit
import dataclasses
import json
import os
import pathlib
import re
import shlex
import socket
import threading
import time
import uuid

TIMEOUT_S = 0.3
RETRY_S = 30.0                                                          
HANDLE_PREFIX = "wisp:"

MODS = {"SUPER": 64, "MOD4": 64, "WIN": 64, "LOGO": 64,
        "SHIFT": 1, "CTRL": 4, "CONTROL": 4, "ALT": 8, "MOD1": 8}
_ORDER = (("SUPER", 64), ("CTRL", 4), ("ALT", 8), ("SHIFT", 1))
_KEY_RE = re.compile(r"[A-Za-z0-9_]+")


class HyprError(Exception):

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _sock_dir() -> pathlib.Path | None:
    rd = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    root = pathlib.Path(rd) / "hypr"
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if sig and (root / sig / ".socket.sock").exists():
        return root / sig
    if os.environ.get("WISP_ISOLATED_SESSION") == "1":
                                                                          
                                              
        return None
    try:                                                                  
        live = [d for d in root.iterdir() if (d / ".socket.sock").exists()]
    except OSError:
        return None
    return max(live, key=lambda d: d.stat().st_mtime) if live else None


def _path(name: str) -> str:
    d = _sock_dir()
    if d is None:
        raise HyprError("unavailable", "no Hyprland instance socket")
    return str(d / name)


def request(msg: str, timeout: float = TIMEOUT_S) -> str:
    deadline = time.monotonic() + timeout
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(timeout)
        s.connect(_path(".socket.sock"))
        s.sendall(msg.encode("utf-8", "replace"))
        chunks = []
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise HyprError("timeout", msg[:40])
            s.settimeout(left)
            data = s.recv(65536)
            if not data:
                break
            chunks.append(data)
        return b"".join(chunks).decode("utf-8", "replace")
    except socket.timeout:
        raise HyprError("timeout", msg[:40]) from None
    except OSError as e:
        raise HyprError("unavailable", str(e)) from None
    finally:
        s.close()


def query(name: str, timeout: float = TIMEOUT_S):
    if not re.fullmatch(r"[a-z]+", name or ""):
        raise ValueError(f"bad query name {name!r}")
    reply = request("j/" + name, timeout)
    try:
        return json.loads(reply)
    except json.JSONDecodeError:
        raise HyprError("protocol", reply[:80]) from None


def eval_lua(lua: str, timeout: float = TIMEOUT_S) -> str:
    if "\n" in lua or "\r" in lua:
        raise ValueError("eval takes a single line")
    reply = request("eval " + lua, timeout).strip()
    if reply.startswith("error"):
        raise HyprError("eval_failed", reply[:200])
    return reply


class LuaCmd(str):


    pass


def run_lua(lua: str) -> bool:
    try:
        return eval_lua(lua) == "ok"
    except HyprError:
        return False


_state = {"ok": None, "at": 0.0}
_lock = threading.Lock()


def reset() -> None:
    with _lock:
        _state.update(ok=None, at=0.0)


def probe() -> bool:
    try:
        query("monitors")
        ok = eval_lua("return 1") == "ok"
    except HyprError:
        ok = False
    with _lock:
        _state.update(ok=ok, at=time.monotonic())
    return ok


def available() -> bool:
    with _lock:
        ok, at = _state["ok"], _state["at"]
    if ok is None or (not ok and time.monotonic() - at > RETRY_S):
        return probe()
    return bool(ok)


def health() -> dict:
    with _lock:
        ok = _state["ok"]
    return {"ok": bool(ok), "code": None if ok else "hypr_unavailable"}


def lua_str(value) -> str:
    out = ['"']
    for ch in str(value):
        o = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif o < 32 or o == 127:
            out.append("\\%03d" % o)
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _int(v, minimum=None) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise TypeError(f"expected an integer, got {v!r}")
    n = int(v)                              
    if minimum is not None and n < minimum:
        raise ValueError(f"{n} < {minimum}")
    return n


def _cmd(cmd) -> str:
    return shlex.join([str(a) for a in cmd])\
        if isinstance(cmd, (list, tuple)) else str(cmd)


def focus_window(filt: str) -> str:
    return f"hl.dispatch(hl.dsp.focus({{window = {lua_str(filt)}}}))"


def focus_class(cls: str) -> str:
    return focus_window("class:^" + cls)


def close_window(cls: str = "") -> str:
    if not cls:
        return "hl.dispatch(hl.dsp.window.close())"
    return ("hl.dispatch(hl.dsp.window.close({window = "
            f"{lua_str('class:^' + cls)}}}))")


def move_window_monitor(name: str) -> str:
    return f"hl.dispatch(hl.dsp.window.move({{monitor = {lua_str(name)}}}))"


def send_key_state(mods: str, key: str, state: str) -> str:
    return ("hl.dispatch(hl.dsp.send_key_state({ mods = "
            f"{lua_str(mods)}, key = {lua_str(key)}, state = "
            f"{lua_str(state)} }}))")


def focus_workspace(n) -> str:
    return f"hl.dispatch(hl.dsp.focus({{workspace = {_int(n, 1)}}}))"


def exec_cmd(cmd) -> str:
    return f"hl.dispatch(hl.dsp.exec_cmd({lua_str(_cmd(cmd))}))"


def cursor_move(x, y) -> str:
    return f"hl.dispatch(hl.dsp.cursor.move({{x = {_int(x)}, y = {_int(y)}}}))"


_LONE_KEY = {4: "CONTROL_L", 8: "ALT_L", 1: "SHIFT_L", 64: "SUPER_L"}


def parse_chord(chord: str, lone: bool = False) -> tuple[int, str, str]:
    toks = [t.strip(" ") for t in str(chord or "").split("+")]
    toks = [t for t in toks if t != ""]
    if not toks:
        raise ValueError("chord needs a modifier")
    for t in toks:
        if not _KEY_RE.fullmatch(t):
            raise ValueError(f"bad chord token {t!r}")
    if lone:
        if len(toks) != 1 or toks[0].upper() not in MODS:
            raise ValueError("a lone-modifier chord is one modifier")
        mask = MODS[toks[0].upper()]
        key = _LONE_KEY[mask]
        canon = [n for n, bit in _ORDER if mask & bit] + [key]
        return mask, key, " + ".join(canon)
    *mods, key = toks
    if key.upper() in MODS:
        raise ValueError("chord has no key")
    if not mods:
        raise ValueError("chord needs a modifier")
    mask = 0
    for m in mods:
        if m.upper() not in MODS:
            raise ValueError(f"unknown modifier {m!r}")
        mask |= MODS[m.upper()]
    canon = [n for n, bit in _ORDER if mask & bit] + [key.upper()]
    return mask, key.upper(), " + ".join(canon)


def bind_lua(handle: str, chord: str, action, release: bool = False,
             non_consuming: bool = False) -> str:
    c, h = lua_str(chord), lua_str(handle)
    opts = [f"description = {h}"]
    if release:
        opts.append("release = true")
    if non_consuming:
        opts.append("non_consuming = true")
    return ("_G.wisp_binds = _G.wisp_binds or {}; "
            f"hl.bind({c}, hl.dsp.exec_cmd({lua_str(_cmd(action))}), "
            f"{{{', '.join(opts)}}}); _G.wisp_binds[{h}] = {c}")


def unbind_lua(handle: str) -> str:
    h = lua_str(handle)
    return (f"local c = _G.wisp_binds and _G.wisp_binds[{h}]; "
            f"if c then hl.unbind(c); _G.wisp_binds[{h}] = nil end")


def clear_stale_lua() -> str:
    return ("local t = _G.wisp_binds or {}; "
            "for h, c in pairs(t) do "
            f"if string.sub(h, 1, {len(HANDLE_PREFIX)}) == "
            f"{lua_str(HANDLE_PREFIX)} then hl.unbind(c); t[h] = nil end end")


_binds: dict[str, str] = {}
_exit_hooked = False


def _clashes(mask: int, key: str, release: bool = False) -> bool:
    for b in query("binds"):
        if (b.get("submap") or "") != "":
            continue                                               
        if b.get("modmask") == mask and str(b.get("key", "")).upper() == key:
            if bool(b.get("release")) != release:
                continue                                         
            return True
    return False


def bind(chord: str, action, *, lone: bool = False, release: bool = False,
         non_consuming: bool = False) -> str:
    global _exit_hooked
    mask, key, canon = parse_chord(chord, lone=lone)
    if _clashes(mask, key, release):
        raise HyprError("bind_clash", canon)
    handle = HANDLE_PREFIX + uuid.uuid4().hex[:8]
    eval_lua(bind_lua(handle, canon, action, release=release,
                      non_consuming=non_consuming))
    _binds[handle] = canon
    if not _exit_hooked:
        _exit_hooked = True
        atexit.register(shutdown)
    return handle


def unbind(handle: str) -> None:
    if handle not in _binds:
        return
    try:
        eval_lua(unbind_lua(handle))
    finally:
        _binds.pop(handle, None)


def clear_stale() -> None:
    eval_lua(clear_stale_lua())


def shutdown() -> None:
    try:
        leave_submap()
    except HyprError as e:
        if e.code in ("timeout", "unavailable"):
            _binds.clear()
            _submaps.clear()
            return
    for handle in list(_binds):
        try:
            unbind(handle)
        except HyprError as e:
            if e.code in ("timeout", "unavailable"):
                break
    _binds.clear()
    _submaps.clear()


@dataclasses.dataclass(frozen=True)
class SubmapBind:
    key: str                                                       
    argv: list                                        
    then_reset: bool = False                                    


_submaps: dict[str, str] = {}                          
_entered: list = []                                                


def _submap_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_]+", str(name or "")):
        raise ValueError(f"bad submap name {name!r}")
    return name


def _submap_key(key: str) -> str:
    if not _KEY_RE.fullmatch(str(key or "")) or key.upper() in MODS:
        raise ValueError(f"bad submap key {key!r}")
    return key


def define_submap_lua(name: str, binds) -> str:
    name = _submap_name(name)
    parts = []
    for b in binds:
        key = _submap_key(b.key)
        body = f"hl.dispatch(hl.dsp.exec_cmd({lua_str(_cmd(b.argv))}))"
        if b.then_reset:
            body += '; hl.dispatch(hl.dsp.submap("reset"))'
        desc = lua_str(f"{HANDLE_PREFIX}sub:{name}:{key}")
        parts.append(f"hl.bind({lua_str(key)}, function() {body} end, "
                     f"{{description = {desc}}})")
    return (f"hl.define_submap({lua_str(name)}, function() "
            + "; ".join(parts) + " end)")


def enter_submap_lua(name: str) -> str:
    return f"hl.dispatch(hl.dsp.submap({lua_str(_submap_name(name))}))"


def leave_submap_lua() -> str:
    return 'hl.dispatch(hl.dsp.submap("reset"))'


def submap_conflicts(name: str) -> list:
    name = _submap_name(name)
    return [b for b in query("binds")
            if (b.get("submap") or "") == name
            and not str(b.get("description") or "").startswith(HANDLE_PREFIX)]


def define_submap(name: str, binds, check: bool = True) -> str:
    global _exit_hooked
    binds = list(binds)
    lua = define_submap_lua(name, binds)
    if check:
        clash = submap_conflicts(name)
        if clash:
            raise HyprError("bind_clash", ", ".join(
                str(b.get("key", "?")) for b in clash))
    eval_lua(lua)
    handle = f"{HANDLE_PREFIX}sub-{name}"
    _submaps[handle] = name
    if not _exit_hooked:
        _exit_hooked = True
        atexit.register(shutdown)
    return handle


def enter_submap(handle: str) -> None:
    name = _submaps.get(handle)
    if name is None:
        raise ValueError(f"unknown submap handle {handle!r}")
    eval_lua(enter_submap_lua(name))
    _entered[:] = [name]


def leave_submap(force: bool = False) -> None:
    if not (_entered or force):
        return
    try:
        eval_lua(leave_submap_lua())
    finally:
        _entered.clear()


def parse_event(line: str):
    name, sep, data = line.partition(">>")
    if not sep or not name:
        return None
    return name, data


def events(stop: threading.Event | None = None, poll: float = 0.5):
    if not hasattr(socket, "AF_UNIX"):
        return
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        try:
            s.settimeout(TIMEOUT_S)
            s.connect(_path(".socket2.sock"))
        except OSError as e:
            raise HyprError("unavailable", str(e)) from None
        s.settimeout(poll)
        buf = b""
        while not (stop and stop.is_set()):
            try:
                data = s.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            buf += data
            *lines, buf = buf.split(b"\n")
            for raw in lines:
                ev = parse_event(raw.decode("utf-8", "replace"))
                if ev:
                    yield ev
                if stop and stop.is_set():
                    return
    finally:
        s.close()
