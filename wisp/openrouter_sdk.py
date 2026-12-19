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

PINNED = "1.3.310"                                                   
VENV_REL = pathlib.Path(".local/share/wisp/venv")
LOCK_REL = pathlib.Path("requirements/openrouter.lock")
                                                                       
SYSTEM_PY = "/usr/bin/python3"

_Sdk = collections.namedtuple("_Sdk", "client_cls no_retry")


class Unavailable(Exception):


    pass


def _register_close(tok, fn):
    if tok is None:
        return
    reg = getattr(tok, "register_close", None)
    if callable(reg):
        reg(fn)


def _import_sdk() -> _Sdk:
    import openrouter
    from openrouter.utils import BackoffStrategy, RetryConfig
    return _Sdk(openrouter.OpenRouter,
                RetryConfig("none", BackoffStrategy(1, 1, 1.0, 1), False))


_LOCK = threading.Lock()
_STATE: dict = {}


def reset() -> None:
    with _LOCK:
        _STATE.clear()


def _sdk() -> _Sdk:
    if "missing" in _STATE:
        raise Unavailable(_STATE["missing"])
    if "sdk" not in _STATE:
        try:
            _STATE["sdk"] = _import_sdk()
        except Exception as e:                                       
            _STATE["missing"] = f"openrouter SDK not importable: {e}"
            raise Unavailable(_STATE["missing"]) from None
    return _STATE["sdk"]


class _Silent:

    def debug(self, *a, **k):
        pass

    info = warning = error = debug


def _close_client(client) -> None:
    if client is None:
        return
    for obj in (client,
                getattr(getattr(client, "sdk_configuration", None),
                        "client", None)):
        close = getattr(obj, "close", None)
        if callable(close):
            try:
                close()
            except Exception:                
                pass
            return


def get_client(key: str, base_url: str):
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
    py = venv_path(pathlib.Path.home()) / "bin" / "python"
    return py if py.exists() else None


def _probe_venv(py) -> str:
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
    except Exception:                                               
        return True, PINNED


def available() -> bool:
    try:
        with _LOCK:
            _sdk()
        return True
    except Unavailable:
        return False


def wanted(p: dict, web=None) -> bool:
    from . import brain
    return (p.get("kind") == "openai_compat" and brain.is_openrouter(p)
            and p.get("name") != "trial" and not web
            and urllib.request.urlopen is cancel._ORIG_URLOPEN
            and available())


def _redact(text: str, key: str) -> str:
    text = str(text)
    return text.replace(key, "[key]") if key else text


def translate(e: BaseException, key: str, url: str) -> BaseException:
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
                                                                         
                                                                       
    err = RuntimeError(f"OpenRouter SDK error: {type(e).__name__}")
    err.debug_detail = _redact(e, key)[:200]
    return err


def _abort(stream) -> None:
    try:
        net = stream.response.extensions.get("network_stream")
        net.get_extra_info("socket").shutdown(socket.SHUT_RDWR)
    except Exception:                
        pass
    try:
        stream.close()
    except Exception:                
        pass


def _open(client, kw: dict, tok, deadline_s: float):
    box = {"done": False, "abandon": False, "res": None, "exc": None}
    lock = threading.Lock()
    wake = threading.Event()

    def work():
        try:
            res, exc = client.chat.send(**kw), None
        except BaseException as e:                
            res, exc = None, e
        with lock:
            box.update(done=True, res=res, exc=exc)
            leaked = box["abandon"] and res is not None
        if leaked and hasattr(res, "close"):
            _abort(res)
        wake.set()

    threading.Thread(target=work, daemon=True, name="or-sdk-open").start()
    _register_close(tok, wake.set)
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
                                                                 
          "http_headers": {"X-Title": brain.APP_TITLE}}
                                                                         
                                                                       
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
    return v if isinstance(v, (int, float)) and not isinstance(v, bool)\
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
        _register_close(
            tok, lambda: None if state["finished"] else _abort(s))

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
        cancel.check()                                              
        if not acc and state["expired"]:
            raise TimeoutError(f"no first token within {first_token_s:g}s")
        clean = True                                                            
    except Exception as e:
        if cancel.is_cancelled():
            raise cancel.Cancelled() from e
        if state["expired"] and not acc:
            raise TimeoutError(
                f"no first token within {first_token_s:g}s") from None
        out = translate(e, key, url)
        if acc:                                                          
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
                try:                                                      
                    s.close()
                except Exception:                
                    pass
            else:
                _abort(s)                                                 
    lat_ms = round((time.monotonic() - t0) * 1000)
    if not usage:                                                       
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
    except Exception:                
        return {"content": _text(getattr(msg, "content", None))}


def chat(p: dict, key: str, messages: list, tools, timeout: float,
         prefs=None, response_format=None, max_tokens: int = 600) -> dict:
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
                                                                         
        time.sleep(0.05)
        resp = once()
        msg = message(resp)
    u = getattr(resp, "usage", None)
    return {"content": _text(msg.get("content")), "raw": msg,
            "usage": _usage_dict(u) if u is not None
            else ledger.usage_of({}),
            "ttft_ms": None,
            "latency_ms": round((time.monotonic() - t0) * 1000)}


def venv_path(home) -> pathlib.Path:
    return pathlib.Path(home) / VENV_REL


def ensure_venv(home, src, dry_run: bool = False, runner=None) -> list:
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
            return False, tail.splitlines()[-1][:160] if tail\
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
