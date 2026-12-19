import json
import os
import pathlib
import re
import shutil
import time

from . import cancel as _cancel
from . import config, cua
from . import trace as _trace

SESSION = cua.SESSION
REC_DIR = config.DATA_DIR / "rec"

CTRL_TIMEOUT_S = 5.0                                     
SESSION_TTL_S = 300.0                             
RENEW_AFTER_S = 240.0                                               
MATCH_WAIT_S = 1.5                                                 
MATCH_POLL_S = 0.05
_TS_SKEW_S = 2.0                                                   
_TURN_RE = re.compile(r"^turn-\d{5}$")
                                                               
_TS_KEYS = ("ts", "epoch")
_MS_KEYS = ("ms", "mono_ms", "mono")                                 


def _client(client=None, timeout_s: float = CTRL_TIMEOUT_S) -> cua.Cua:
    if client is not None:
        return client
    from .pipeline import hypr_env
    return cua.Cua(timeout_s=timeout_s, env=hypr_env())


def mint(client=None) -> dict:
    return _client(client).call("start_session", {"session": SESSION},
                                strict=False, timeout=CTRL_TIMEOUT_S)


def status(client=None) -> dict:
    return _client(client).call("get_recording_state",
                                {"session": SESSION},
                                timeout=CTRL_TIMEOUT_S)


def begin(turn: str, client=None) -> "Recorder":
    rec = Recorder(turn, client=client)
    rec.start()
    return rec


def _action_ts(action: dict) -> float | None:
    for k in _TS_KEYS:
        v = action.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return v / 1000.0 if v > 1e11 else float(v)
    return None


def _action_ms(action: dict) -> float | None:
    for k in _MS_KEYS:
        v = action.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def _read_action(path: pathlib.Path) -> dict | None:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _coord_ok(recorded, want) -> bool:
    if want is None or recorded is None:
        return True
    try:
        return int(recorded) == int(want)
    except (TypeError, ValueError):
        return True


class Recorder:

    def __init__(self, turn: str, client=None, output_dir=None):
        self.turn = turn
        self._client = client                                          
        self.dir = pathlib.Path(output_dir) if output_dir\
            else pathlib.Path(REC_DIR) / turn
        self.session = SESSION
        self.started = False
        self._dead = False
        self._touched = 0.0
        self._claimed: set = set()

    @property
    def client(self) -> cua.Cua:
        if self._client is None:
            self._client = _client()
        return self._client

                                                                        
    @property
    def active(self) -> bool:
        return self.started and not self._dead

    def start(self) -> bool:
        try:
            root = pathlib.Path(REC_DIR)
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(root, 0o700)
            self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(self.dir, 0o700)
        except OSError as e:
            self._unavailable("mkdir", e)
            return False
        try:
            self._mint()
            self.client.call(
                "start_recording",
                {"session": self.session, "output_dir": str(self.dir)},
                strict=False, timeout=CTRL_TIMEOUT_S)
                                                                        
                                                                       
        except Exception as e:
            self._unavailable("start", e)
            return False
        self.started = True
        self._emit("record", {"state": "start", "dir": str(self.dir)})
        return True

    def _mint(self) -> dict:
        r = self.client.call("start_session",
                             {"session": self.session},
                             strict=False, timeout=CTRL_TIMEOUT_S)
        self._touched = time.monotonic()
        return r

    def touch(self) -> None:
        self._touched = time.monotonic()

    def ensure(self) -> None:
        if not self.active:
            return
        if time.monotonic() - self._touched < RENEW_AFTER_S:
            return
        err = None
        for attempt in range(2):                                      
            try:
                self._mint()
                err = None
                break
            except _cancel.Cancelled:
                raise                                                    
            except Exception as e:
                err = e
                if attempt == 0:
                    time.sleep(0.2)
        if err is not None:
            self._dead = True
            self._unavailable("keepalive", err)
            return
        try:
            self.client.call(
                "start_recording",
                {"session": self.session, "output_dir": str(self.dir)},
                strict=False, timeout=CTRL_TIMEOUT_S)
        except Exception:
            pass                                              

    def stop(self) -> None:
        if not self.started:
            return
        self.started = False
        try:
            with _cancel.bind(None):
                self.client.call("stop_recording",
                                 {"session": self.session},
                                 strict=False, timeout=CTRL_TIMEOUT_S)
        except Exception as e:
            self._unavailable("stop", e)
        self._emit("record", {"state": "stop", "dir": str(self.dir)})

                                                                        
    def match_turn(self, cua_tool: str, x=None, y=None,
                   since: float = 0.0, wait_s: float = MATCH_WAIT_S,
                   poll_s: float = MATCH_POLL_S, since_mono=None):
        if not self.active:
            return None
        deadline = time.monotonic() + wait_s
        while True:
            hit = self._scan(cua_tool, x, y, since, since_mono)
            if hit is not None:
                self._claimed.add(str(hit[0]))
                return hit
            if time.monotonic() >= deadline:
                return None
            time.sleep(poll_s)

    def _scan(self, cua_tool, x, y, since, since_mono=None):
        try:
            dirs = sorted(d for d in self.dir.iterdir()
                          if d.is_dir() and _TURN_RE.match(d.name))
        except OSError:
            return None
        for d in dirs:
            if str(d) in self._claimed:
                continue
            a = _read_action(d / "action.json")
            if a is None or a.get("tool") != cua_tool:
                continue
            args = a.get("args") or {}
            if not _coord_ok(args.get("x"), x)\
                    or not _coord_ok(args.get("y"), y):
                continue
            ts = _action_ts(a)
            if ts is not None and ts < since - _TS_SKEW_S:
                continue
            if since_mono is not None:
                ms = _action_ms(a)
                if ms is not None\
                        and ms < since_mono * 1000.0 - _TS_SKEW_S * 1000.0:
                    continue                                          
            return d, a
        return None

                                                                        
    def _emit(self, step: str, data: dict) -> None:
        try:
            _trace.emit(self.turn, step, "rec", data)
        except Exception:
            pass

    def _unavailable(self, why: str, e) -> None:
        self._emit("record_unavailable",
                   {"why": why, "detail": str(e)[:200]})


def sweep_orphans(root=None) -> list:
    root = pathlib.Path(root if root is not None else REC_DIR)
    dropped = []
    try:
        kids = sorted(root.iterdir())
    except OSError:
        return dropped
    for p in kids:
                                                                  
                                                                
        if not p.is_dir() or p.is_symlink():
            continue
        try:
            shutil.rmtree(p)
        except OSError:
            continue
        dropped.append(p.name)
        try:
            _trace.emit("sys", "record", "rec",
                        {"state": "orphan_discarded", "dir": p.name})
        except Exception:
            pass
    return dropped


def probe(cfg: dict | None = None) -> dict:
    from . import probes_cua
    try:
        st = probes_cua.CuaProbe(cfg).check(version=False)
    except Exception as e:
        return {"ok": False, "skipped": False, "detail": f"probe: {e}"}
    state = st.get("state") or "absent"
    if state == "absent":
        return {"ok": False, "skipped": True,
                "detail": "cua-driver not installed, nothing to record"}
    if state != "running":
        return {"ok": False, "skipped": False,
                "detail": f"cua daemon {state} — recording unavailable"}
    try:
        mint()
        rs = status()
    except cua.CuaError as e:
        return {"ok": False, "skipped": False,
                "detail": f"{e.cua_code}: {e}"}
    return {"ok": True, "skipped": False,
            "detail": "recording" if rs.get("recording") else "idle"}
