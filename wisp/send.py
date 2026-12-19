"""The one send boundary (KTD6, R11).

Every input Wisp posts (pointer move/click/scroll, typing, key chords)
goes through `send()`. It rechecks, after the caller's last blocking
step and immediately before the backend call, that

- the turn's `CancelToken` is not cancelled, and
- the stop generation has not moved since the input was queued.

A stop bumps the generation, so everything queued before it returns
`stopped_before_send` and posts nothing. Real user input bumps it too
(`bump()` is called from `realinput`).

Held keys and buttons are tracked in `$XDG_RUNTIME_DIR/wisp/held.json`
(0600, written atomically). They are released on stop, on a turn
exception, at atexit and on SIGTERM, and a hold never outlives its
5 s lease. `release_all()` reads the file, so `wispd release-all` clears
what a SIGKILLed or OOM-killed daemon left down.

Stdlib only. Release goes straight to the backend argv, never through
`send()`: a stop must not block its own release.
"""
import atexit
import contextlib
import contextvars
import json
import os
import signal
import subprocess
import tempfile
import threading
import time

from . import cancel as _cancel

STOPPED = "stopped_before_send"
LEASE_MAX_S = 5.0
_RELEASE_TIMEOUT_S = 2.0

_LOCK = threading.RLock()
_GEN = 0
_TIMERS: dict = {}
_HANDLERS = False


class SendOutcome:
    """`sent` is True when the backend was called; `value` is its return
    value. `reason` is `stopped_before_send` when it was not."""
    __slots__ = ("sent", "value", "reason")

    def __init__(self, sent: bool, value=None, reason: str = ""):
        self.sent, self.value, self.reason = sent, value, reason

    def __bool__(self) -> bool:
        return self.sent

    def __repr__(self) -> str:
        return f"SendOutcome(sent={self.sent}, reason={self.reason!r})"


# -- generation ---------------------------------------------------------

def generation() -> int:
    """Capture this when an input is queued; pass it to `send(gen=)`."""
    return _GEN


def bump() -> None:
    """Invalidate everything queued so far (a stop, or real user input)."""
    global _GEN
    with _LOCK:
        _GEN += 1


def on_stop() -> None:
    """A turn was cancelled: queued inputs die, held input comes up."""
    bump()
    release_all()


# -- send ---------------------------------------------------------------

_PINNED = contextvars.ContextVar("wisp_send_gen", default=None)


@contextlib.contextmanager
def pinned(gen=None):
    """Every send() inside defaults to `gen` (the generation when the
    command was dequeued), so a stop or real input that bumps mid-dispatch
    stops the rest of that dispatch's inputs."""
    tok = _PINNED.set(generation() if gen is None else gen)
    try:
        yield
    finally:
        _PINNED.reset(tok)


def send(fn, *args, gen=None, token=None, **kw) -> SendOutcome:
    """Run `fn(*args, **kw)` unless a stop got in first. `gen` is the
    generation captured at queue time (None: the pinned one, if any;
    else only the token is checked). `token` defaults to the turn's."""
    expire()
    if gen is None:
        gen = _PINNED.get()
    tok = token if token is not None else _cancel.current()
    if (tok is not None and tok.cancelled) or \
            (gen is not None and gen != _GEN):
        return SendOutcome(False, None, STOPPED)
    return SendOutcome(True, fn(*args, **kw))


# -- held input ---------------------------------------------------------

def _dir() -> str:
    base = os.environ.get("XDG_RUNTIME_DIR") or os.path.join(
        tempfile.gettempdir(), f"wisp-{os.getuid()}")
    return os.path.join(base, "wisp")


def held_path() -> str:
    return os.path.join(_dir(), "held.json")


def _read() -> list:
    try:
        with open(held_path(), encoding="utf-8") as f:
            data = json.load(f)
        return [e for e in data.get("held", []) if isinstance(e, dict)]
    except (OSError, ValueError, AttributeError):
        return []


def _write(entries: list) -> None:
    d = _dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    tmp = os.path.join(d, f".held.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"held": entries}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, held_path())
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def held() -> list:
    """The held entries on disk: {id, release, deadline}."""
    with _LOCK:
        return _read()


def key_release_argv(code: int) -> list:
    return ["ydotool", "key", f"{int(code)}:0"]


def button_release_argv(button: int = 0) -> list:
    """ydotool click: 0x80 is the 'up' flag, the low bits the button."""
    return ["ydotool", "click", hex(0x80 | int(button))]


def hold(hold_id: str, fn, *args, release, gen=None, token=None,
         lease_s: float = LEASE_MAX_S, **kw) -> SendOutcome:
    """A `send()` that leaves a key or button down. `release` is the argv
    that lets it up. It is recorded before the press so a crash between
    the two still has something to release, and auto-released after
    `lease_s` (never more than 5 s)."""
    lease = min(float(lease_s), LEASE_MAX_S)
    with _LOCK:
        tok = token if token is not None else _cancel.current()
        if (tok is not None and tok.cancelled) or \
                (gen is not None and gen != _GEN):
            return SendOutcome(False, None, STOPPED)
        entries = [e for e in _read() if e.get("id") != hold_id]
        entries.append({"id": hold_id, "release": list(release),
                        "deadline": time.time() + lease})
        _write(entries)
    _install_handlers()
    try:
        out = send(fn, *args, gen=gen, token=token, **kw)
    except BaseException:
        release_one(hold_id)
        raise
    if not out.sent:
        release_one(hold_id)
        return out
    t = threading.Timer(lease, release_one, (hold_id,))
    t.daemon = True
    with _LOCK:
        old = _TIMERS.pop(hold_id, None)
        _TIMERS[hold_id] = t
    if old:
        old.cancel()
    t.start()
    return out


def _run_release(argv) -> bool:
    """True when the release ran and exited 0."""
    if not argv:
        return True
    try:
        from .pipeline import hypr_env
        env = hypr_env()
    except Exception:
        env = None
    try:
        return subprocess.run(argv, capture_output=True, env=env,
                              timeout=_RELEASE_TIMEOUT_S).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


_RUNNER = _run_release   # tests swap this for a recorder


def release_one(hold_id: str) -> bool:
    with _LOCK:
        t = _TIMERS.pop(hold_id, None)
        entries = _read()
        mine = [e for e in entries if e.get("id") == hold_id]
        if mine:
            _write([e for e in entries if e.get("id") != hold_id])
    if t:
        t.cancel()
    if not mine:
        return False
    ok = True
    for e in mine:
        if _RUNNER(e.get("release") or []) is False:
            ok = False
    return ok


def release_all() -> int:
    """Let up everything in held.json. Returns how many were released."""
    with _LOCK:
        timers = list(_TIMERS.values())
        _TIMERS.clear()
        entries = _read()
    for t in timers:
        t.cancel()
    failed, ok = [], []
    for e in entries:
        (failed if _RUNNER(e.get("release") or []) is False else ok).append(e)
    if entries:
        with _LOCK:
            ids = {e.get("id") for e in ok}
            _write([e for e in _read() if e.get("id") not in ids])
    return len(ok)


def expire(now: float | None = None) -> int:
    """Release holds past their lease (the Timer does it too; this
    covers a Timer that never ran)."""
    now = time.time() if now is None else now
    with _LOCK:
        late = [e["id"] for e in _read()
                if e.get("deadline", 0) <= now and "id" in e]
    return sum(release_one(i) for i in late)


# -- exit paths ---------------------------------------------------------

def _install_handlers() -> None:
    global _HANDLERS
    if _HANDLERS:
        return
    _HANDLERS = True
    atexit.register(release_all)
    if threading.current_thread() is not threading.main_thread():
        return
    try:
        prev = signal.getsignal(signal.SIGTERM)

        def _term(signum, frame):
            release_all()
            if prev in (signal.SIG_DFL, signal.SIG_IGN):
                signal.signal(signal.SIGTERM, signal.SIG_DFL)
                os.kill(os.getpid(), signal.SIGTERM)
            elif callable(prev):
                prev(signum, frame)
            else:
                signal.signal(signal.SIGTERM, signal.SIG_DFL)
                os.kill(os.getpid(), signal.SIGTERM)
        signal.signal(signal.SIGTERM, _term)
    except (ValueError, OSError):
        pass


def release_all_cli() -> int:
    """`wispd release-all`: ExecStopPost and daemon start. Never fails
    the unit."""
    try:
        n = release_all()
    except Exception as e:  # noqa: BLE001
        print(f"wispd release-all: {e}")
        return 0
    if n:
        print(f"released {n} held input(s)")
    return 0
