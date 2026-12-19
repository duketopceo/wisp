"""Cancellable turns and prompt ids (backend U9).

A `CancelToken` is created per turn. Everything a turn starts that can
block registers with it:

- subprocesses (whisper-cli, tool shells, the TTS child) by pid — cancel
  SIGTERMs the process group, then SIGKILLs a straggler;
- HTTP calls by socket — cancel shuts the connection down so a blocked
  read returns at once and the late reply is never read;
- loops (act steps, the brain stream reader) poll `token.cancelled`.

`bind(token)` makes it the *current* token so deep helpers (`run`,
`urlopen`) need no extra parameter; a turn runs one at a time. With no
current token both helpers are exactly `subprocess.run` /
`urllib.request.urlopen`.

`PromptBroker` is the single-slot pending-prompt registry behind the
`choice` command: every offered prompt has an id, a pick for another id
is `stale_prompt`, a pick that was not offered is `not_offered`, and a
1-based `index` selects the nth offered option.
"""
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
    """The user stopped the turn. Never retried, never falls back."""

    def __init__(self, detail: str = "turn cancelled"):
        super().__init__("cancelled", detail)


def _signal_proc(proc, sig) -> None:
    try:
        # a child we started in its own session leads its group: take
        # the whole tree (sh -c "a | b") with it
        if os.getpgid(proc.pid) == proc.pid != os.getpgrp():
            os.killpg(proc.pid, sig)
        else:
            proc.send_signal(sig)
    except (ProcessLookupError, PermissionError, OSError,
            AttributeError):
        pass


def _kill(proc) -> None:
    """SIGTERM now; SIGKILL and reap in the background if it lingers."""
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

    def is_set(self) -> bool:  # Event-compatible, for `interrupted=`
        return self._ev.is_set()

    def check(self) -> None:
        if self._ev.is_set():
            raise Cancelled()

    def wait(self, timeout: float | None = None) -> bool:
        """Block until cancelled (True) or the timeout passes (False)."""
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
        # a stop kills queued inputs (generation) and lets held ones up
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
        # a turn that dies must not leave a key or button down
        from . import send as _send
        _safe(_send.release_all)
        raise
    finally:
        _CURRENT = prev


# -- subprocesses --------------------------------------------------------

def run(argv, *, input=None, capture_output=False, timeout=None,
        check=False, **kw):
    """`subprocess.run` that the current turn can kill. Raises
    `Cancelled` if the turn was cancelled while the child ran."""
    # shell=True string form must stay a string — list("echo hi")
    # char-splits to ['e',…] and execs `e` (rc=127). Sequence argv
    # only: copy + resolve the executable name.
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


# -- HTTP ----------------------------------------------------------------
#
# Every turn call goes through a keep-alive opener: a finished response
# hands its socket back to a small idle pool, so the next call to the same
# host (the second model call of a turn, the next turn, a key-down
# `preconnect`) skips DNS, TCP and TLS. Stop still works because each
# checkout registers the socket with *that call's* token under a lease: a
# stale token from an earlier turn finds its lease dead and leaves the
# socket alone, while the live token shuts it down so a blocked read
# returns at once.

POOLING = True
_IDLE_S = 20.0           # an idle pooled socket older than this is dropped
_MAX_IDLE = 2            # idle sockets kept per (scheme, host)
_DRAIN_S = 0.05          # most a closing response waits for its tail
_DRAIN_BYTES = 65536
_POOL: dict = {}         # (scheme, host) -> [(conn, idle_since)]
_POOL_LOCK = threading.Lock()


def _alive(conn) -> bool:
    """An idle socket that is readable has EOF'd (or sent junk): stale."""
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
    """The freshest live idle connection for `key`, or None."""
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
    """Take `conn` out of the idle pool. True only when it was there."""
    with _POOL_LOCK:
        lst = _POOL.get(key) or []
        found = any(c is conn for c, _ in lst)
        lst[:] = [(c, t) for c, t in lst if c is not conn]
        if not lst:
            _POOL.pop(key, None)
    return found


class _PooledResponse(http.client.HTTPResponse):
    """Returns its connection to the pool once the body has been read to
    the end. Closed early, it first tries a short drain (an SSE stream
    read up to `[DONE]` has only the terminator left); if that does not
    reach the end the connection is closed instead of reused."""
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
        except Exception:      # noqa: BLE001 - a failed drain just closes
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
        if r.isclosed():                      # no body to wait for
            r._conn = None
            self._release(not r.will_close)
        return r

    def _release(self, reusable: bool) -> None:
        tok, self._tok = self._tok, None
        if self._lease:
            self._lease[0] = False
        if reusable and POOLING and self.sock is not None \
                and not (tok is not None and tok.cancelled):
            _pool_put(self._key, self)
        else:
            _safe(self.close)


# the mixin comes first so its `connect` / `getresponse` wrap the base's
class _KeepAlive(_PoolMixin, http.client.HTTPConnection):
    pass


class _KeepAliveS(_PoolMixin, http.client.HTTPSConnection):
    pass


# kept for the proxy-tunnel path, which is not pooled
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
    return socket.getdefaulttimeout() \
        if t is socket._GLOBAL_DEFAULT_TIMEOUT else t


def _open_pooled(tok, req, scheme, make):
    """`AbstractHTTPHandler.do_open` with a keep-alive connection."""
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
                if reused and isinstance(err, _RETRY_STALE) \
                        and not tok.cancelled:
                    conn._release(False)
                    continue
                raise urllib.error.URLError(err)
            return _finish(conn, req)
        except _RETRY_STALE:
            # the request was fully written: never send it again (a POST
            # could run twice). Only a failed *send* on a reused socket,
            # handled above, is retried.
            conn._release(False)
            raise
        except BaseException:
            conn._release(False)
            raise
    raise urllib.error.URLError("connection failed")   # pragma: no cover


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
    """`urllib.request.urlopen` whose connection the current turn can
    close. Cancel shuts the socket down (a blocked read returns at once,
    a late reply is never read) and the call raises `Cancelled`. The
    connection is kept alive and reused by the next call to the same host
    (see the HTTP note above)."""
    tok = _CURRENT
    if tok is None or urllib.request.urlopen is not _ORIG_URLOPEN:
        return urllib.request.urlopen(req, *a, **kw)
    return urlopen_with(tok, req, *a, **kw)


def urlopen_with(tok, req, *a, handlers=(), **kw):
    """`urlopen` against an explicit token instead of the current turn's:
    for a worker thread that outlives the turn's `bind` and owns its own
    token. Cancelling `tok` shuts the connection down."""
    tok.check()
    opener = urllib.request.build_opener(_HTTP(tok), _HTTPS(tok), *handlers)
    try:
        return opener.open(req, *a, **kw)
    except Exception as e:
        if tok.cancelled:
            raise Cancelled() from e
        raise


class Preconnected:
    """A warm idle connection: `close()` discards it."""

    def __init__(self, key, conn):
        self.key, self._conn = key, conn

    def close(self) -> None:
        # only a connection still idle in the pool is ours to close: one
        # another call has taken is in flight and is not ours
        if _pool_forget(self.key, self._conn):
            _safe(self._conn.close)


def _proxied(scheme: str, host: str) -> bool:
    try:
        return bool(urllib.request.getproxies().get(scheme)) \
            and not urllib.request.proxy_bypass(host.split(":")[0])
    except Exception:          # noqa: BLE001
        return False


def preconnect(base_url: str, timeout: float = 5.0):
    """Open (TCP, and TLS for https) a connection to `base_url`'s host and
    park it in the idle pool, sending nothing. The next `urlopen` to that
    host picks it up. Returns a `Preconnected`, or None when the URL is not
    http(s), the host is behind a proxy (the real call would tunnel), or
    pooling is off. Raises OSError when the host cannot be reached."""
    u = urllib.parse.urlparse(str(base_url or ""))
    if u.scheme not in ("http", "https") or not u.netloc or not POOLING \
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


# -- prompts -------------------------------------------------------------

def new_prompt_id() -> str:
    return "p" + secrets.token_hex(4)


_UNSET = object()


# U9 (R12): a hover on the countdown pill holds the confirm clock, but
# the holds add up to at most this many seconds, then the confirm is a no.
PAUSE_CAP_S = 30.0


class PromptBroker:
    """One pending prompt at a time (a turn offers one, waits, moves on).
    The turn calls `waiter(token)(timeout, prompt_id=, options=)`; the
    daemon's `choice` handler calls `offer(...)` from another thread.
    `pause`/`resume` hold the deadline (U9): the deadline shifts by the
    paused time, total pause is capped at PAUSE_CAP_S, and at the cap the
    prompt resolves to no. `wait.reason` names how the last wait ended
    ("pick", "timeout", "pause_cap", "cancelled")."""

    def __init__(self, clock=time.monotonic):
        # `clock` is injectable so tests drive the deadline without sleeping
        self._clock = clock
        self._cv = threading.Condition()
        self._pending = None
        self._pick = _UNSET

    @property
    def pending_id(self) -> str:
        with self._cv:
            return self._pending["id"] if self._pending else ""

    def pending(self) -> dict | None:
        """The live prompt {"id", "options"} or None — a voice-answer
        path needs the offered options to map an utterance onto."""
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
                    # single slot: a second concurrent waiter would
                    # overwrite the parked prompt and the two turns
                    # would cross-deliver each other's picks — refuse
                    # instead of corrupting both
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
                            # held: the deadline does not run, but the
                            # hold budget does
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
        """Timing of the live prompt: {paused, remaining_s, pause_left_s}
        or None. `remaining_s` is frozen while paused."""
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
                pick = ""           # dismiss: same as no answer
            elif opts is not None and pick not in opts:
                return no("not_offered")
            if pick == "always" and not prompt_id:
                # the wildcard grant (confirm.ALWAYS -> the session's
                # ("*","*") key) must come from a client that read the
                # live card's id — any same-UID process can send a bare
                # "always" pick, but it can't mint a session-wide grant
                # without seeing the published prompt id first
                return no("prompt_id_required")
            self._pick = pick
            self._cv.notify_all()
            return {"ok": True}
