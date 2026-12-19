import os
import re
import selectors
import threading
from pathlib import Path

import fcntl

from . import cancel as _cancel

INPUT_DIR = "/dev/input"
DRIFT_PX = 32
POLL_S = 0.1

_EVENT_RE = re.compile(r"^event\d+$")
                                                                     
                                                 
VIRTUAL_NAME = re.compile(
    r"ydotool|uinput|virtual|wisp|cua|wlrctl|wtype|xdotool|xtest|"
    r"qemu|vbox|vmware|parallels", re.I)
                                                  
_EVIOCGNAME = (2 << 30) | (256 << 16) | (ord("E") << 8) | 0x06


def _device_name(fd) -> str:
    if fcntl is None:
        return ""
    try:
        raw = fcntl.ioctl(fd, _EVIOCGNAME, bytes(256))
    except OSError:
        return ""
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


def real_devices(input_dir: str = INPUT_DIR) -> list:
    fds = []
    try:
        entries = os.listdir(input_dir)
    except OSError:
        return fds
    for e in sorted(entries):
        if not _EVENT_RE.match(e):
            continue
        try:
            fd = os.open(Path(input_dir) / e,
                         os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            continue
        if VIRTUAL_NAME.search(_device_name(fd)):
            os.close(fd)
            continue
        fds.append(fd)
    return fds


def _hypr_cursor_pos():
    try:
        from . import hypr
        p = hypr.query("cursorpos")
        return int(p["x"]), int(p["y"])
    except (ImportError, RuntimeError, KeyError, TypeError, ValueError):
        return None


class Watch:

    def __init__(self, input_dir: str = INPUT_DIR, devices=None,
                 cursor_pos=None, poll_s: float = POLL_S,
                 drift_px: int = DRIFT_PX):
        self._dir = input_dir
        self._devices = devices
        self._cursor_pos = cursor_pos or _hypr_cursor_pos
        self._poll_s = poll_s
        self._drift_px = drift_px
        self._armed = threading.Event()
        self._yield = threading.Event()
        self._expected = None
        self._stop = threading.Event()
        self._thread = None
        self._fds = []
        self.mode = "off"

                                                                        
    def start(self) -> str:
        fds = self._devices if self._devices is not None\
            else real_devices(self._dir)
        if fds:
            self._fds = list(fds)
            for fd in self._fds:
                try:
                    os.set_blocking(fd, False)                           
                except OSError:
                    pass
            self._thread = threading.Thread(target=self._evdev_loop,
                                            daemon=True)
            mode = "evdev"
        else:
                                                                 
            mode = "drift" if self._cursor_pos() is not None else "off"
            if mode == "off":
                return mode
            self._thread = threading.Thread(target=self._drift_loop,
                                            daemon=True)
        try:
            self._thread.start()
        except RuntimeError:
            return "off"
                                                                       
                                                    
        self.mode = mode
        return mode

    def begin(self) -> None:
        self._armed.clear()
        for fd in self._fds:
            try:
                while os.read(fd, 4096):
                    pass
            except (BlockingIOError, OSError):
                pass
        self._yield.clear()
        self._expected = None

    def finish(self) -> None:
        self._armed.clear()
        self._yield.clear()
        self._expected = None

    def close(self) -> None:
        self._stop.set()
        for fd in self._fds:
            try:
                os.close(fd)
            except OSError:
                pass
        self._fds = []
        if self._thread is not None:
            self._thread.join(timeout=1)

                                                                        
    def arm(self) -> None:
        self._armed.set()

    def arm_background(self, grace: float = 1.0) -> None:
        if self._expected is None:
            try:
                self._expected = self._cursor_pos()
            except Exception:
                self._expected = None

        def _go():
            if not self._stop.is_set():
                self._armed.set()
        if grace <= 0:
            _go()
            return
        t = threading.Timer(grace, _go)
        t.daemon = True
        t.start()

    def expect(self, x, y) -> None:
        self._armed.set()
        try:
            self._expected = (int(x), int(y))
        except (TypeError, ValueError):
            pass

    def yielded(self) -> bool:
        return self._yield.is_set()

    def check(self) -> None:
        if self._armed.is_set() and self._yield.is_set():
            raise _cancel.Cancelled("real input took the pointer")

    def _flag_yield(self) -> None:
        self._yield.set()
        from . import send as _send
        _send.bump()

                                                                         
    def _evdev_loop(self) -> None:
        sel = selectors.DefaultSelector()
        try:
            for fd in self._fds:
                sel.register(fd, selectors.EVENT_READ)
            while not self._stop.is_set():
                for key, _ev in sel.select(0.2):
                                                                       
                                                                        
                    try:
                        dead = not os.read(key.fd, 4096)
                    except OSError:
                        dead = True
                    if dead:
                        try:
                            sel.unregister(key.fd)
                        except (KeyError, ValueError):
                            pass
                        try:
                            os.close(key.fd)
                        except OSError:
                            pass
                        if key.fd in self._fds:
                            self._fds.remove(key.fd)
                        if not self._fds:
                            self.mode = "off"
                            return
                        continue
                    if self._armed.is_set():
                                                                      
                                                                
                        self._flag_yield()
        except Exception:
            self.mode = "off"                                            
        finally:
            sel.close()

    def _drift_loop(self) -> None:
        try:
            while not self._stop.is_set():
                                                                  
                if not self._armed.is_set():
                    self._armed.wait(0.5)
                    continue
                exp = self._expected
                if exp is not None:
                    pos = self._cursor_pos()
                    if pos is not None and (
                            abs(pos[0] - exp[0]) > self._drift_px
                            or abs(pos[1] - exp[1]) > self._drift_px):
                                                                      
                                                                
                        self._flag_yield()
                self._stop.wait(self._poll_s)
        except Exception:
            self.mode = "off"


_LOCK = threading.Lock()
_WATCH: Watch | None = None


def _create() -> Watch:
    w = Watch()
    w.start()
    return w


def _watch() -> Watch | None:
    global _WATCH
    with _LOCK:
        if _WATCH is None:
            _WATCH = _create()
    return _WATCH


def _isolated(cfg: dict | None) -> bool:
    from . import vpointer
    return vpointer.is_isolated(cfg)


def _watch_wanted(cfg: dict | None) -> bool:
    c = cfg or {}
    if (c.get("screen") or {}).get("dom_page"):
        return False
    if _isolated(c):
                                                                          
                                                                         
        return False
    return (c.get("pointer") or {}).get("mode") in ("drive", "auto")


BACKGROUND_GRACE_S = 1.0


def begin(cfg: dict | None) -> str:
    try:
        if _WATCH is not None:
            _WATCH.begin()
        if not _watch_wanted(cfg):
            return "off"
        w = _watch()
        if w is not None and w.mode != "off":
            w.arm_background(BACKGROUND_GRACE_S)            
        return w.mode
    except Exception:
        return "off"


def arm() -> None:
    w = _WATCH
    if w is not None:
        w.arm()


def expect(x, y) -> None:
    w = _WATCH
    if w is not None:
        w.expect(x, y)


def check() -> None:
    w = _WATCH
    if w is not None:
        w.check()


def yielded() -> bool:
    w = _WATCH
    return w is not None and w.yielded()


def finish() -> None:
    w = _WATCH
    if w is not None:
        w.finish()


def _stop_for_test() -> None:
    global _WATCH
    with _LOCK:
        w, _WATCH = _WATCH, None
    if w is not None:
        w.close()
