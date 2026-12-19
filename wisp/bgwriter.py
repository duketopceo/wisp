import atexit
import collections
import threading

DEFAULT_MAX = 256

_cv = threading.Condition()
_q: "collections.deque" = collections.deque()
_max = DEFAULT_MAX
_thread = None
_busy = False
_closing = False
_stats = {"submitted": 0, "written": 0, "dropped": 0, "failed": 0}


def configure(cfg: dict | None) -> None:
    global _max
    raw = ((cfg or {}).get("agents") or {}).get("writer_queue_max")
    try:
        n = int(raw) if raw not in (None, "") else DEFAULT_MAX
    except (TypeError, ValueError):
        n = DEFAULT_MAX
    with _cv:
        _max = max(1, min(n, 100000))


def submit(fn, *args, **kwargs) -> None:
    global _thread
    try:
        with _cv:
            if _closing:
                run_inline = True
            else:
                run_inline = False
                while len(_q) >= _max:
                    _q.popleft()
                    _stats["dropped"] += 1
                _q.append((fn, args, kwargs))
                _stats["submitted"] += 1
                if _thread is None or not _thread.is_alive():
                    _thread = threading.Thread(
                        target=_run, name="wisp-bgwriter", daemon=True)
                    _thread.start()
                _cv.notify_all()
        if run_inline:                                                  
            _call(fn, args, kwargs)
    except Exception:                                                      
        pass


def _call(fn, args, kwargs) -> None:
    try:
        fn(*args, **kwargs)
        with _cv:
            _stats["written"] += 1
    except Exception:                       
        with _cv:
            _stats["failed"] += 1


def _run() -> None:
    global _busy
    while True:
        with _cv:
            while not _q:
                if _closing:
                    _cv.notify_all()
                    return
                _cv.wait()
            fn, args, kwargs = _q.popleft()
            _busy = True
        _call(fn, args, kwargs)
        with _cv:
            _busy = False
            _cv.notify_all()


def flush(timeout: float = 5.0) -> bool:
    import time
    end = time.monotonic() + timeout
    with _cv:
        while _q or _busy:
            left = end - time.monotonic()
            if left <= 0:
                return False
            _cv.wait(left)
    return True


def stop(timeout: float = 5.0) -> bool:
    global _closing
    ok = flush(timeout)
    with _cv:
        _closing = True
        _cv.notify_all()
    return ok


def reopen() -> None:
    global _closing
    with _cv:
        _closing = False


def stats() -> dict:
    with _cv:
        return dict(_stats, queued=len(_q), max=_max)


atexit.register(stop, 2.0)
