import contextlib
import http.client
import os
import secrets
import select
import signal
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

_SIGKILL = signal.SIGKILL

from . import errors_codes

_ORIG_URLOPEN = urllib.request.urlopen
_CURRENT = None


class Cancelled(errors_codes.WispError):

    def __init__(self, detail: str = "turn cancelled"):
        super().__init__("cancelled", detail)


def _signal_proc(proc, sig) -> None:
    try:
                                                                     
                                                
        if os.getpgid(proc.pid) == proc.pid != os.getpgrp():
            os.killpg(proc.pid, sig)
        else:
            proc.send_signal(sig)
    except (ProcessLookupError, PermissionError, OSError,
            AttributeError):
        pass


def _kill(proc) -> None:
    _signal_proc(proc, signal.SIGTERM)

    def reap():
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            _signal_proc(proc, _SIGKILL)
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
        except Exception:
            pass
    threading.Thread(target=reap, daemon=True).start()


def _hard_close(sock) -> None:
    for fn in (lambda: sock.shutdown(socket.SHUT_RDWR), sock.close):
        try:
            fn()
        except OSError:
            pass


class CancelToken:
    def __init__(self):
        self._ev = threading.Event()
        self._lock = threading.Lock()
        self._pids: list = []
        self._closers: dict = {}
        self._next = 0

    @property
    def cancelled(self) -> bool:
        return self._ev.is_set()

    def is_set(self) -> bool:                                        
        return self._ev.is_set()

    def check(self) -> None:
        if self._ev.is_set():
            raise Cancelled()

    def wait(self, timeout: float | None = None) -> bool:
        return self._ev.wait(timeout)

    def register_pid(self, proc) -> None:
        with self._lock:
            if not self._ev.is_set():
                self._pids.append(proc)
                return
        _kill(proc)

    def unregister_pid(self, proc) -> None:
        with self._lock:
            if proc in self._pids:
                self._pids.remove(proc)

    def register_close(self, fn) -> int:
        with self._lock:
            if not self._ev.is_set():
                self._next += 1
                self._closers[self._next] = fn
                return self._next
        _safe(fn)
        return 0

    def cancel(self) -> None:
        with self._lock:
            if self._ev.is_set():
                return
            self._ev.set()
            pids, self._pids = self._pids, []
            closers, self._closers = list(self._closers.values()), {}
        for proc in pids:
            _kill(proc)
        for fn in closers:
            _safe(fn)
                                                                       
        from . import send as _send
        _safe(_send.on_stop)


def _safe(fn) -> None:
    try:
        fn()
    except Exception:
        pass


def current():
    return _CURRENT


def is_cancelled() -> bool:
    return _CURRENT is not None and _CURRENT.cancelled


def check() -> None:
    if _CURRENT is not None:
        _CURRENT.check()


@contextlib.contextmanager
def bind(token):
    global _CURRENT
    prev, _CURRENT = _CURRENT, token
    try:
        yield token
    except BaseException:
                                                              
        from . import send as _send
        _safe(_send.release_all)
        raise
    finally:
        _CURRENT = prev


def run(argv, *, input=None, capture_output=False, timeout=None,
        check=False, **kw):
                                                                 
                                                                  
    if not isinstance(argv, (str, bytes)):
        argv = list(argv)
        if argv:
            from . import platform as _platform
            argv[0] = _platform.resolve_exe(argv[0])
    tok = _CURRENT
    if tok is None:
        return subprocess.run(argv, input=input,
                              capture_output=capture_output,
                              timeout=timeout, check=check, **kw)
    tok.check()
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    kw.setdefault("start_new_session", True)
    proc = subprocess.Popen(argv, **kw)
    tok.register_pid(proc)
    try:
        try:
            out, err = proc.communicate(input=input, timeout=timeout)
        except subprocess.TimeoutExpired as e:
            _signal_proc(proc, _SIGKILL)
            proc.communicate()
            raise subprocess.TimeoutExpired(argv, timeout, e.output,
                                            e.stderr) from None
    finally:
        tok.unregister_pid(proc)
    if tok.cancelled:
        raise Cancelled()
    cp = subprocess.CompletedProcess(argv, proc.returncode, out, err)
    if check:
        cp.check_returncode()
    return cp


POOLING = True
_IDLE_S = 20.0                                                             
_MAX_IDLE = 2                                                  
_DRAIN_S = 0.05                                                      
_DRAIN_BYTES = 65536
_POOL: dict = {}                                                 
_POOL_LOCK = threading.Lock()


def _alive(conn) -> bool:
    sock = conn.sock
    if sock is None:
        return False
    try:
        return not select.select([sock], [], [], 0)[0]
    except (OSError, ValueError):
        return False


def _pool_put(key, conn) -> None:
    now = time.monotonic()
    with _POOL_LOCK:
        lst = _POOL.setdefault(key, [])
        lst.append((conn, now))
        drop = [c for c, t in lst if now - t >= _IDLE_S]
        keep = [(c, t) for c, t in lst if now - t < _IDLE_S]
        drop += [c for c, _ in keep[:-_MAX_IDLE]]
        _POOL[key] = keep[-_MAX_IDLE:]
    for c in drop:
        _safe(c.close)


def _pool_take(key):
    while True:
        with _POOL_LOCK:
            lst = _POOL.get(key) or []
            if not lst:
                _POOL.pop(key, None)
                return None
            conn, t = lst.pop()
            if not lst:
                _POOL.pop(key, None)
        if time.monotonic() - t < _IDLE_S and _alive(conn):
            return conn
        _safe(conn.close)


def _pool_forget(key, conn) -> bool:
    with _POOL_LOCK:
        lst = _POOL.get(key) or []
        found = any(c is conn for c, _ in lst)
        lst[:] = [(c, t) for c, t in lst if c is not conn]
        if not lst:
            _POOL.pop(key, None)
    return found


class _PooledResponse(http.client.HTTPResponse):
    _conn = None
    _early = False

    def _drain(self) -> None:
        conn = self._conn
        tok = getattr(conn, "_tok", None)
        if conn.sock is None or (tok is not None and tok.cancelled):
            return
        try:
            conn.sock.settimeout(_DRAIN_S)
            n = 0
            while self.fp is not None and n < _DRAIN_BYTES:
                b = self.read(4096)
                if not b:
                    break
                n += len(b)
        except Exception:                                                 
            pass

    def close(self):
        if self.fp is not None and self._conn is not None:
            self._drain()
            if self.fp is not None:
                self._early = True
        super().close()

    def _close_conn(self):
        super()._close_conn()
        conn, self._conn = self._conn, None
        if conn is not None:
            conn._release(not self._early and not self.will_close)


class _PoolMixin:
    _tok = None
    _lease = None
    _key = None
    response_class = _PooledResponse

    def attach(self, tok) -> None:
        self._tok = tok
        self._lease = [True]
        if self.sock is not None:
            self._register()

    def _register(self) -> None:
        sock, lease = self.sock, self._lease

        def close():
            if lease[0]:
                _hard_close(sock)
        self._tok.register_close(close)

    def connect(self):
        super().connect()
        if self._tok is not None:
            self._register()

    def getresponse(self):
        r = super().getresponse()
        r._conn = self
        if r.isclosed():                                           
            r._conn = None
            self._release(not r.will_close)
        return r

    def _release(self, reusable: bool) -> None:
        tok, self._tok = self._tok, None
        if self._lease:
            self._lease[0] = False
        if reusable and POOLING and self.sock is not None\
                and not (tok is not None and tok.cancelled):
            _pool_put(self._key, self)
        else:
            _safe(self.close)


class _KeepAlive(_PoolMixin, http.client.HTTPConnection):
    pass


class _KeepAliveS(_PoolMixin, http.client.HTTPSConnection):
    pass


class _Tracked(http.client.HTTPConnection):
    token = None

    def connect(self):
        super().connect()
        sock = self.sock
        self.token.register_close(lambda: _hard_close(sock))


class _TrackedS(http.client.HTTPSConnection):
    token = None

    def connect(self):
        super().connect()
        sock = self.sock
        self.token.register_close(lambda: _hard_close(sock))


def _tracked(base, tok):
    return type("Tracked" + base.__name__, (base,), {"token": tok})


_RETRY_STALE = (http.client.RemoteDisconnected, ConnectionResetError,
                BrokenPipeError)


def _timeout_of(req):
    t = req.timeout
    return socket.getdefaulttimeout()\
        if t is socket._GLOBAL_DEFAULT_TIMEOUT else t


def _open_pooled(tok, req, scheme, make):
    host = req.host
    if not host:
        raise urllib.error.URLError("no host given")
    key = (scheme, host)
    headers = dict(req.unredirected_hdrs)
    headers.update({k: v for k, v in req.headers.items()
                    if k not in headers})
    headers = {n.title(): v for n, v in headers.items()}
    timeout = _timeout_of(req)
    for attempt in (0, 1):
        if tok is not None and tok.cancelled:
            raise Cancelled()
        conn = _pool_take(key) if attempt == 0 else None
        reused = conn is not None
        if conn is None:
            conn = make(host, req.timeout)
            conn._key = key
        elif conn.sock is not None:
            conn.sock.settimeout(timeout)
        conn.timeout = timeout
        conn.attach(tok)
        try:
            try:
                conn.request(req.get_method(), req.selector, req.data,
                             headers,
                             encode_chunked=req.has_header(
                                 "Transfer-encoding"))
            except OSError as err:
                if reused and isinstance(err, _RETRY_STALE)\
                        and not tok.cancelled:
                    conn._release(False)
                    continue
                raise urllib.error.URLError(err)
            return _finish(conn, req)
        except _RETRY_STALE:
                                                                        
                                                                        
            conn._release(False)
            raise
        except BaseException:
            conn._release(False)
            raise
    raise urllib.error.URLError("connection failed")                     


def _finish(conn, req):
    r = conn.getresponse()
    r.url = req.get_full_url()
    r.msg = r.reason
    return r


class _HTTP(urllib.request.HTTPHandler):
    def __init__(self, tok):
        super().__init__()
        self._tok = tok
        self._cls = _tracked(_Tracked, tok)

    def http_open(self, req):
        if getattr(req, "_tunnel_host", None) or not POOLING:
            return self.do_open(self._cls, req)
        return _open_pooled(
            self._tok, req, "http",
            lambda host, timeout: _KeepAlive(host, timeout=timeout))


class _HTTPS(urllib.request.HTTPSHandler):
    def __init__(self, tok):
        super().__init__()
        self._tok = tok
        self._cls = _tracked(_TrackedS, tok)

    def https_open(self, req):
        if getattr(req, "_tunnel_host", None) or not POOLING:
            return self.do_open(self._cls, req, context=self._context)
        ctx = self._context
        return _open_pooled(
            self._tok, req, "https",
            lambda host, timeout: _KeepAliveS(host, timeout=timeout,
                                              context=ctx))


def urlopen(req, *a, **kw):
    tok = _CURRENT
    if tok is None or urllib.request.urlopen is not _ORIG_URLOPEN:
        return urllib.request.urlopen(req, *a, **kw)
    return urlopen_with(tok, req, *a, **kw)


def urlopen_with(tok, req, *a, handlers=(), **kw):
    tok.check()
    opener = urllib.request.build_opener(_HTTP(tok), _HTTPS(tok), *handlers)
    try:
        return opener.open(req, *a, **kw)
    except Exception as e:
        if tok.cancelled:
            raise Cancelled() from e
        raise


class Preconnected:

    def __init__(self, key, conn):
        self.key, self._conn = key, conn

    def close(self) -> None:
                                                                        
                                                             
        if _pool_forget(self.key, self._conn):
            _safe(self._conn.close)


def _proxied(scheme: str, host: str) -> bool:
    try:
        return bool(urllib.request.getproxies().get(scheme))\
            and not urllib.request.proxy_bypass(host.split(":")[0])
    except Exception:                        
        return False


def preconnect(base_url: str, timeout: float = 5.0):
    u = urllib.parse.urlparse(str(base_url or ""))
    if u.scheme not in ("http", "https") or not u.netloc or not POOLING\
            or _proxied(u.scheme, u.netloc):
        return None
    hostport = u.netloc.rpartition("@")[2]
    host = u.hostname or hostport.split(":")[0]
    port = u.port
    key = (u.scheme,
           f"{host}:{port}" if port is not None else host)
    if u.scheme == "https":
        conn = _KeepAliveS(key[1], timeout=timeout,
                           context=ssl.create_default_context())
    else:
        conn = _KeepAlive(key[1], timeout=timeout)
    conn._key = key
    conn.connect()
    _pool_put(key, conn)
    return Preconnected(key, conn)


def new_prompt_id() -> str:
    return "p" + secrets.token_hex(4)


_UNSET = object()


PAUSE_CAP_S = 30.0


class PromptBroker:

    def __init__(self, clock=time.monotonic):
                                                                            
        self._clock = clock
        self._cv = threading.Condition()
        self._pending = None
        self._pick = _UNSET

    @property
    def pending_id(self) -> str:
        with self._cv:
            return self._pending["id"] if self._pending else ""

    def pending(self) -> dict | None:
        with self._cv:
            if self._pending is None:
                return None
            return {"id": self._pending["id"],
                    "options": list(self._pending["options"] or [])}

    def waiter(self, token=None):
        def wait(timeout, prompt_id=None, options=None):
            pid = prompt_id or new_prompt_id()
            wait.reason = ""
            with self._cv:
                if self._pending is not None:
                                                                   
                                                                   
                    return None
                p = self._pending = {
                    "id": pid,
                    "options": None if options is None else list(options),
                    "end": self._clock() + timeout,
                    "paused_at": None, "paused_total": 0.0}
                self._pick = _UNSET
                wait.reason = ""
                try:
                    while self._pick is _UNSET:
                        if token is not None and token.cancelled:
                            wait.reason = "cancelled"
                            return None
                        now = self._clock()
                        if p["paused_at"] is not None:
                                                                      
                                              
                            if self._pause_left(p, now) <= 0:
                                wait.reason = "pause_cap"
                                return None
                            self._cv.wait(0.02)
                            continue
                        left = p["end"] - now
                        if left <= 0:
                            wait.reason = "timeout"
                            return None
                        self._cv.wait(min(left, 0.02))
                    wait.reason = "pick"
                    return self._pick or None
                finally:
                    self._pending = None
        wait.reason = ""
        return wait

    @staticmethod
    def _pause_left(p, now) -> float:
        used = p["paused_total"]
        if p["paused_at"] is not None:
            used += now - p["paused_at"]
        return max(0.0, PAUSE_CAP_S - used)

    def snapshot(self) -> dict | None:
        with self._cv:
            p = self._pending
            if p is None:
                return None
            now = self._clock()
            ref = p["paused_at"] if p["paused_at"] is not None else now
            return {"paused": p["paused_at"] is not None,
                    "remaining_s": max(0.0, p["end"] - ref),
                    "pause_left_s": self._pause_left(p, now)}

    def _hold(self, prompt_id, paused: bool) -> dict:
        with self._cv:
            p = self._pending
            if p is None or (prompt_id and prompt_id != p["id"]):
                return {"ok": False, "error": "stale_prompt"}
            now = self._clock()
            if paused and p["paused_at"] is None:
                if self._pause_left(p, now) <= 0:
                    return {"ok": False, "error": "pause_exhausted"}
                p["paused_at"] = now
            elif not paused and p["paused_at"] is not None:
                held = now - p["paused_at"]
                p["end"] += held
                p["paused_total"] += held
                p["paused_at"] = None
            self._cv.notify_all()
        snap = self.snapshot() or {}
        return {"ok": True, **snap}

    def pause(self, prompt_id=None) -> dict:
        return self._hold(prompt_id, True)

    def resume(self, prompt_id=None) -> dict:
        return self._hold(prompt_id, False)

    def offer(self, pick=None, prompt_id=None, index=None) -> dict:
        def no(code):
            return {"ok": False, "error": code}
        with self._cv:
            p = self._pending
            if p is None:
                return no("stale_prompt")
            if prompt_id and prompt_id != p["id"]:
                return no("stale_prompt")
            opts = p["options"]
            if index is not None:
                if opts is None or not 1 <= index <= len(opts):
                    return no("bad_index")
                pick = opts[index - 1]
            elif not pick:
                pick = ""                                       
            elif opts is not None and pick not in opts:
                return no("not_offered")
            if pick == "always" and not prompt_id:
                                                                     
                                                                      
                return no("prompt_id_required")
            self._pick = pick
            self._cv.notify_all()
            return {"ok": True}
