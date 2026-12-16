"""OpenRouter inference through the official `openrouter` Python SDK
(U20, R22, KTD12).

`wisp/brain.py` keeps the provider chain, the budget gate, the retry rule
and the usage records; this module is only the transport for OpenRouter
entries. Everything else (Groq, local, other OpenAI-compatible hosts)
stays on urllib.

What the spike (docs/research/2026-12-openrouter-sdk-spike.md) taught:

- the SDK retries any 5XX with backoff for up to an hour, so the client is
  built with retries off and `brain._attempt` stays the only retry;
- `EventStream.close()` does not wake a blocked read, so a stream's closer
  shuts the socket down first, then closes it (the same thing
  `cancel.urlopen` does for urllib sockets);
- SDK exceptions carry the provider's error text, which can echo the
  request or the key, so they are translated to urllib-shaped errors with a
  fixed reason before anything can log them;
- `OPENROUTER_DEBUG` would make the SDK log, so a silent logger is always
  passed;
- the typed models drop `annotations`, so web-plugin calls (citations) stay
  on urllib.

The SDK is imported lazily. If the import fails, `wanted()` stays true but
`Unavailable` is raised before any request, and brain.py falls back to the
urllib path; `wispd doctor` reports `openrouter_sdk: missing`.
"""
import collections
import email.message
import hashlib
import io
import os
import pathlib
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from . import cancel, errors_codes, ledger

PINNED = "1.3.310"    # keep in step with pyproject.toml and the lock
VENV_REL = pathlib.Path(".local/share/wisp/venv")
LOCK_REL = pathlib.Path("requirements/openrouter.lock")
# the venv is built on the distro Python (it must see system PyGObject)
SYSTEM_PY = "/usr/bin/python3"

_Sdk = collections.namedtuple("_Sdk", "client_cls no_retry")


class Unavailable(Exception):
    """The SDK cannot be imported. Raised before any request is made."""


# -- the SDK import and the one client ------------------------------------

def _import_sdk() -> _Sdk:
    """The only place the SDK is imported. A test seam. Any failure
    (ImportError, or a broken install raising something else) means
    'unavailable', and brain.py falls back to urllib."""
    import openrouter
    from openrouter.utils import BackoffStrategy, RetryConfig
    return _Sdk(openrouter.OpenRouter,
                RetryConfig("none", BackoffStrategy(1, 1, 1.0, 1), False))


_LOCK = threading.Lock()
_STATE: dict = {}


def reset() -> None:
    """Forget the client and any cached import result (tests, key swap)."""
    with _LOCK:
        _STATE.clear()


def _sdk() -> _Sdk:
    if "missing" in _STATE:
        raise Unavailable(_STATE["missing"])
    if "sdk" not in _STATE:
        try:
            _STATE["sdk"] = _import_sdk()
        except Exception as e:   # noqa: BLE001  (any import failure)
            _STATE["missing"] = f"openrouter SDK not importable: {e}"
            raise Unavailable(_STATE["missing"]) from None
    return _STATE["sdk"]


class _Silent:
    """The SDK's debug logger, replaced: with OPENROUTER_DEBUG set the
    default one logs through `logging`."""

    def debug(self, *a, **k):
        pass

    info = warning = error = debug


def _close_client(client) -> None:
    """Release a replaced client's pooled sockets (key or host rotated)."""
    if client is None:
        return
    for obj in (client,
                getattr(getattr(client, "sdk_configuration", None),
                        "client", None)):
        close = getattr(obj, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
            return


def get_client(key: str, base_url: str):
    """The one SDK client per daemon (connection pool included). Rebuilt
    when the key or the host changes, so a rotated key or a region switch
    takes effect on the next call."""
    from . import brain
    fp = (hashlib.sha256(key.encode()).hexdigest(), base_url)
    with _LOCK:
        sdk = _sdk()
        if _STATE.get("fp") != fp or "client" not in _STATE:
            _close_client(_STATE.pop("client", None))
            _STATE["client"] = sdk.client_cls(
                api_key=key or None, server_url=base_url,
                http_referer=brain.APP_URL,
                x_open_router_title=brain.APP_TITLE,
                retry_config=sdk.no_retry, debug_logger=_Silent())
            _STATE["fp"] = fp
        return _STATE["client"], sdk


def _venv_python():
    """The Wisp venv's interpreter when it exists, else None. A seam."""
    py = venv_path(pathlib.Path.home()) / "bin" / "python"
    return py if py.exists() else None


def _probe_venv(py) -> str:
    """The SDK version the venv's own interpreter reports, or '' when it
    cannot import it. Runs in a child process with a short timeout, so the
    SDK is never imported into the CLI's interpreter. A seam."""
    try:
        r = subprocess.run(
            [str(py), "-c",
             "import openrouter; print(openrouter.__version__)"],
            capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    lines = (r.stdout or "").strip().splitlines()
    return lines[-1][:40] if r.returncode == 0 and lines else ""


def status() -> tuple:
    """(ok, detail) for `wispd doctor`: the SDK version, or 'missing'.
    With the Wisp venv present the venv's interpreter is asked; the SDK
    is not imported into this process."""
    py = _venv_python()
    if py is not None:
        v = _probe_venv(py)
        return (True, v) if v else (False, "missing")
    try:
        with _LOCK:
            _sdk()
    except Unavailable:
        return False, "missing"
    try:
        import importlib.metadata as md
        return True, md.version("openrouter")
    except Exception:  # noqa: BLE001  (a fake or a source checkout)
        return True, PINNED


def available() -> bool:
    """Can the SDK be imported? (Cached; no request.)"""
    try:
        with _LOCK:
            _sdk()
        return True
    except Unavailable:
        return False


def wanted(p: dict, web=None) -> bool:
    """Does this call go through the SDK? OpenRouter hosts only, not the
    web plugin (citations), and not while a test has replaced
    `urllib.request.urlopen` (the long-standing urllib test seam)."""
    from . import brain
    return (p.get("kind") == "openai_compat" and brain.is_openrouter(p)
            and p.get("name") != "trial" and not web
            and urllib.request.urlopen is cancel._ORIG_URLOPEN
            and available())


# There is deliberately no preconnect here. The SDK's httpx pool has no
# public way to park a connection it would reuse, and a hand-built one is
# never picked up nor evicted (an fd leaked per key press), so `warm`
# does nothing for OpenRouter (docs/CONFIG.md, `voice.preconnect`).


# -- errors ---------------------------------------------------------------

def _redact(text: str, key: str) -> str:
    text = str(text)
    return text.replace(key, "[key]") if key else text


def translate(e: BaseException, key: str, url: str) -> BaseException:
    """An SDK/httpx exception as the urllib-shaped error brain.py already
    handles. The provider's text never reaches `str()` of the result: an
    HTTP error carries a fixed reason, with the (key-scrubbed) body only on
    `.read()`, which `http_error_message` scrubs again for doctor --live."""
    if isinstance(e, (errors_codes.WispError, TimeoutError, OSError)):
        return e
    names = {c.__name__ for c in type(e).__mro__}
    code = getattr(e, "status_code", None)
    if isinstance(code, int) and hasattr(e, "body"):
        body = _redact(getattr(e, "body", "") or "", key).encode()
        return urllib.error.HTTPError(url, code, "OpenRouter SDK error",
                                      email.message.Message(),
                                      io.BytesIO(body))
    if "TimeoutException" in names:
        return TimeoutError("OpenRouter request timed out")
    if "ConnectError" in names:
        return ConnectionRefusedError("OpenRouter connection failed")
    if names & {"ReadError", "RemoteProtocolError", "WriteError",
                "NetworkError", "TransportError", "CloseError",
                "NoResponseError"}:
        return ConnectionResetError("OpenRouter connection dropped")
    # a fixed message: a pydantic ValidationError can echo the reply text
    # and other exceptions the key. The detail stays on `debug_detail`,
    # which nothing prints.
    err = RuntimeError(f"OpenRouter SDK error: {type(e).__name__}")
    err.debug_detail = _redact(e, key)[:200]
    return err


# -- the call -------------------------------------------------------------

def _abort(stream) -> None:
    """Make a blocked read return now. Socket shutdown first (closing
    alone leaves another thread's read blocked, see the spike), then the
    stream. Idempotent; never raises."""
    try:
        net = stream.response.extensions.get("network_stream")
        net.get_extra_info("socket").shutdown(socket.SHUT_RDWR)
    except Exception:  # noqa: BLE001
        pass
    try:
        stream.close()
    except Exception:  # noqa: BLE001
        pass


def _open(client, kw: dict, tok, deadline_s: float):
    """`client.chat.send(**kw)` on a worker thread so the caller can give
    up at the deadline or on stop. An abandoned open that completes later
    has its stream closed by the worker."""
    box = {"done": False, "abandon": False, "res": None, "exc": None}
    lock = threading.Lock()
    wake = threading.Event()

    def work():
        try:
            res, exc = client.chat.send(**kw), None
        except BaseException as e:  # noqa: BLE001
            res, exc = None, e
        with lock:
            box.update(done=True, res=res, exc=exc)
            leaked = box["abandon"] and res is not None
        if leaked and hasattr(res, "close"):
            _abort(res)
        wake.set()

    threading.Thread(target=work, daemon=True, name="or-sdk-open").start()
    if tok is not None:
        tok.register_close(wake.set)
    end = time.monotonic() + deadline_s
    while True:
        wake.wait(max(0.0, end - time.monotonic()))
        with lock:
            if box["done"]:
                break
            if tok is not None and tok.cancelled:
                box["abandon"] = True
                raise cancel.Cancelled()
            if time.monotonic() >= end:
                box["abandon"] = True
                raise TimeoutError(f"no response within {deadline_s:g}s")
        wake.clear()
    if box["exc"] is not None:
        raise box["exc"]
    return box["res"]


def _request(p: dict, sdk: _Sdk, messages: list, *, stream: bool,
             max_tokens: int, timeout: float, tools=None, prefs=None,
             response_format=None) -> dict:
    from . import brain
    kw = {"model": p["model"], "messages": messages,
          "max_tokens": int(max_tokens), "stream": stream,
          "timeout_ms": int(timeout * 1000), "retries": sdk.no_retry,
          # the SDK sends X-OpenRouter-Title; the legacy name too
          "http_headers": {"X-Title": brain.APP_TITLE}}
    # the urllib path also sends `usage: {include: true}`; the SDK has no
    # parameter for it (spike doc), and OpenRouter reports `usage.cost`
    # without it. Unknown cost is already handled by the ledger.
    if stream:
        kw["stream_options"] = {"include_usage": True}
    if tools:
        kw["tools"] = tools
        kw["tool_choice"] = "auto"
    if prefs:
        kw["provider"] = prefs
    if response_format:
        kw["response_format"] = response_format
    return kw


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) \
        else None


def _usage_dict(u) -> dict:
    d = {"prompt_tokens": _num(getattr(u, "prompt_tokens", None)),
         "completion_tokens": _num(getattr(u, "completion_tokens", None)),
         "cost": _num(getattr(u, "cost", None))}
    return ledger.usage_of({"usage": {k: v for k, v in d.items()
                                      if v is not None}})


def _text(v) -> str:
    return v if isinstance(v, str) else ""


def stream(p: dict, key: str, messages: list, on_delta, timeout: float,
           first_token_s: float, max_tokens: int, prefs=None,
           response_format=None) -> dict:
    """Streaming chat for one OpenRouter entry. Same result as
    `brain._stream_one`: accumulated text to `on_delta`, usage, timings."""
    from . import brain
    cancel.check()
    client, sdk = get_client(key, p["base_url"].rstrip("/"))
    kw = _request(p, sdk, messages, stream=True, max_tokens=max_tokens,
                  timeout=timeout, prefs=prefs,
                  response_format=response_format)
    tok = cancel.current()
    url = p["base_url"].rstrip("/") + "/chat/completions"
    t0 = time.monotonic()
    pc0 = time.perf_counter()
    state = {"expired": False, "finished": False}
    clean = False
    timer = None
    acc, usage, ttft_ms = "", None, None
    headers_ms = None
    s = None
    try:
        s = _open(client, kw, tok, first_token_s)
        headers_ms = round((time.perf_counter() - pc0) * 1000)
        if tok is not None:
            # a stale token must not shut down a socket this stream has
            # already handed back to the pool
            tok.register_close(
                lambda: None if state["finished"] else _abort(s))

        def expire():
            state["expired"] = True
            _abort(s)
        timer = threading.Timer(
            max(0.0, first_token_s - (time.monotonic() - t0)), expire)
        timer.daemon = True
        timer.start()
        for chunk in s:
            cancel.check()
            err = getattr(chunk, "error", None)
            if err is not None and not isinstance(err, bool) and err:
                raise RuntimeError(
                    f"stream error {getattr(err, 'code', '')}")
            u = getattr(chunk, "usage", None)
            if u is not None and hasattr(u, "prompt_tokens"):
                usage = _usage_dict(u)
            for choice in getattr(chunk, "choices", None) or []:
                piece = _text(getattr(getattr(choice, "delta", None),
                                      "content", None))
                if piece:
                    if not acc:
                        ttft_ms = round((time.monotonic() - t0) * 1000)
                        timer.cancel()
                    acc += piece
                    if on_delta:
                        on_delta(acc)
        cancel.check()          # a hard-closed stream ends like EOF
        if not acc and state["expired"]:
            raise TimeoutError(f"no first token within {first_token_s:g}s")
        clean = True            # fully consumed, nothing cancelled or timed out
    except Exception as e:
        if cancel.is_cancelled():
            raise cancel.Cancelled() from e
        if state["expired"] and not acc:
            raise TimeoutError(
                f"no first token within {first_token_s:g}s") from None
        out = translate(e, key, url)
        if acc:                 # the caller saw text: never splice a 2nd
            err = errors_codes.classify(out, "brain_down")
            err.committed = True
            raise err from None
        if out is e:
            raise
        raise out from None
    finally:
        if timer is not None:
            timer.cancel()
        state["finished"] = True
        if s is not None:
            if clean:
                try:            # a plain close keeps the socket for reuse
                    s.close()
                except Exception:  # noqa: BLE001
                    pass
            else:
                _abort(s)       # cancel, expiry, error, or not fully read
    lat_ms = round((time.monotonic() - t0) * 1000)
    if not usage:               # none sent: estimate (~4 chars a token)
        usage = {"in": sum(len(str(m.get("content", "")))
                           for m in messages) // 4,
                 "out": len(acc) // 4, "cost": None}
    brain.trace_stream(p, headers_ms, ttft_ms, lat_ms, usage)
    return {"content": acc, "raw": {"content": acc}, "usage": usage,
            "ttft_ms": ttft_ms, "latency_ms": lat_ms}


def _dump(msg) -> dict:
    if isinstance(msg, dict):
        return msg
    try:
        return msg.model_dump(mode="json", by_alias=True, exclude_none=True)
    except Exception:  # noqa: BLE001
        return {"content": _text(getattr(msg, "content", None))}


def chat(p: dict, key: str, messages: list, tools, timeout: float,
         prefs=None, response_format=None, max_tokens: int = 600) -> dict:
    """Non-streaming chat for one OpenRouter entry, shaped like
    `brain._chat_one`'s OpenAI-compatible branch."""
    cancel.check()
    client, sdk = get_client(key, p["base_url"].rstrip("/"))
    kw = _request(p, sdk, messages, stream=False, max_tokens=max_tokens,
                  timeout=timeout, tools=tools, prefs=prefs,
                  response_format=response_format)
    tok = cancel.current()
    url = p["base_url"].rstrip("/") + "/chat/completions"
    t0 = time.monotonic()

    def once():
        try:
            return _open(client, kw, tok, timeout)
        except Exception as e:
            if cancel.is_cancelled():
                raise cancel.Cancelled() from e
            out = translate(e, key, url)
            if out is e:
                raise
            raise out from None

    def message(resp):
        ch = (getattr(resp, "choices", None) or [None])[0]
        return _dump(getattr(ch, "message", None) or {})
    resp = once()
    msg = message(resp)
    if not msg.get("content") and not msg.get("tool_calls"):
        # empty assistant message = upstream flake: retry once, as urllib
        time.sleep(0.05)
        resp = once()
        msg = message(resp)
    u = getattr(resp, "usage", None)
    return {"content": _text(msg.get("content")), "raw": msg,
            "usage": _usage_dict(u) if u is not None
            else ledger.usage_of({}),
            "ttft_ms": None,
            "latency_ms": round((time.monotonic() - t0) * 1000)}


# -- the Wisp-owned venv (`wispd install`) ---------------------------------

def venv_path(home) -> pathlib.Path:
    return pathlib.Path(home) / VENV_REL


def ensure_venv(home, src, dry_run: bool = False, runner=None) -> list:
    """Create ~/.local/share/wisp/venv (--system-site-packages, because
    AT-SPI comes from system PyGObject) and install the hash-locked SDK
    into it with --require-hashes. Nothing goes into system Python. Never
    fatal: on any failure OpenRouter keeps the urllib path and the lines
    returned say so. The venv is made with /usr/bin/python3 when it exists
    (else this interpreter); pip takes wheels only, 15 s per network try.
    `runner` defaults to `subprocess.run`."""
    lock = pathlib.Path(src) / LOCK_REL
    if not lock.is_file():
        return []
    vp = venv_path(home)
    if dry_run:
        return [f"would create {vp} and install the OpenRouter SDK from "
                f"{LOCK_REL} (hash-locked)"]
    if runner is None and os.environ.get("WISP_SKIP_SDK_VENV"):
        return ["OpenRouter SDK venv skipped (WISP_SKIP_SDK_VENV)"]
    run = runner or subprocess.run
    py = vp / "bin" / "python"
    base_py = SYSTEM_PY if os.path.exists(SYSTEM_PY) else sys.executable
    fail = ("OpenRouter SDK not installed ({}); OpenRouter stays on the "
            "urllib path")

    def go(argv):
        try:
            r = run(argv, capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.SubprocessError) as e:
            return False, type(e).__name__
        if r.returncode != 0:
            tail = str(getattr(r, "stderr", "") or "").strip()
            return False, tail.splitlines()[-1][:160] if tail \
                else f"exit {r.returncode}"
        return True, ""
    if not py.exists():
        ok, why = go([base_py, "-m", "venv",
                      "--system-site-packages", str(vp)])
        if not ok:
            return [fail.format(f"could not create {vp}: {why}")]
    ok, why = go([str(py), "-m", "pip", "install", "--require-hashes",
                  "--only-binary=:all:", "--no-input", "--timeout", "15",
                  "--retries", "1", "-r", str(lock)])
    if not ok:
        return [fail.format(f"pip install failed: {why}")]
    return [f"installed the OpenRouter SDK into {vp}"]
