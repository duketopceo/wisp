import contextlib
import json
import time
import urllib.request
import urllib.error
from urllib.parse import urlparse

from . import cancel, config, errors_codes, ledger, openrouter_sdk
from .openrouter_sdk import Unavailable
from . import region as _region

                                                                       
HEALTH = None

UA = "wisp/1.0"
APP_URL = "https://github.com/duketopceo/wisp"
APP_TITLE = "Wisp"


def app_headers(url: str) -> dict:
    u = url or ""
    return {"HTTP-Referer": APP_URL, "X-Title": APP_TITLE}\
        if "openrouter.ai" in u or "us.openrouter.ai" in u else {}

_BUILTINS = {
    "openrouter": {"kind": "openai_compat",
                   "base_url": "https://openrouter.ai/api/v1",
                   "key_env": "OPENROUTER_API_KEY",
                   "vision": "true", "tools": "true"},
    "ollama": {"kind": "ollama",
               "base_url": "http://localhost:11434",
               "key_env": "", "vision": "false", "tools": "false"},
    "ollama_vision": {"kind": "ollama",
                      "base_url": "http://localhost:11434",
                      "key_env": "", "vision": "true", "tools": "false"},
    "openai_compat": {"kind": "openai_compat", "base_url": "",
                      "key_env": "", "vision": "false",
                      "tools": "false"},
                                                                         
                                                                         
    "trial": {"kind": "openai_compat", "base_url": "", "key_env": "",
              "vision": "false", "tools": "false"},
    "cli": {"kind": "cli", "base_url": "cli://local", "key_env": "",
            "vision": "false", "tools": "false"},
    "mlx": {"kind": "openai_compat",
            "base_url": "http://localhost:8080/v1",
            "key_env": "", "vision": "false", "tools": "false"},
}


def _make(cfg: dict, name: str, model: str) -> dict:
    p = dict(_BUILTINS.get(name, _BUILTINS["openai_compat"]))
    p.update({k: v for k, v in cfg.get(f"brain.{name}", {}).items()})
    p["name"], p["model"] = name, model
    from . import region
    p["base_url"] = region.apply(cfg, p.get("base_url") or "")
    if name == "trial":
        from . import trial
        p["base_url"] = trial.url(cfg)                                
        p["paid"] = False
    if name == "cli":
        from . import clibrain
        p["paid"] = False
        p["enabled"] = clibrain.enabled(cfg)                              
    if "paid" in p:
        p["paid"] = str(p["paid"]).lower() == "true"
    else:
        p["paid"] = "openrouter.ai" in (p.get("base_url") or "")
    return p


def _split(cfg: dict, spec: str) -> tuple:
    if ":" in spec:
        name, model = spec.split(":", 1)
        return name.strip(), model.strip()
    return spec.strip(), cfg.get("agent", {})\
        .get("answer_model", "google/gemini-3.5-flash-lite")


def provider(cfg: dict) -> dict:
    default = cfg.get("brain", {}).get("default", "")
    name, model = _split(cfg, default or "openrouter")
    return _make(cfg, name, model)


_ROLE_KEYS = {"fast": "fast_model", "teach": "teach_model"}


def role_model(cfg: dict, role: str) -> str:
    key = _ROLE_KEYS.get(role)
    if key is None:
        return ""
    return str(cfg.get("brain", {}).get(key, "") or "").strip()


def with_role(cfg: dict, role: str) -> dict:
    model = role_model(cfg, role)
    if not model:
        return cfg
    default = cfg.get("brain", {}).get("default", "")
    name, _ = _split(cfg, default or "openrouter")
    if name != "openrouter":
        return cfg
    return {**cfg, "brain": {**cfg.get("brain", {}),
                             "default": f"openrouter:{model}"}}


def chain(cfg: dict) -> list:
    out = [provider(cfg)]
    for spec in cfg.get("brain", {}).get("fallback", "").split(","):
        if spec.strip():
            out.append(_make(cfg, *_split(cfg, spec)))
    return out


def budget_ok(cfg: dict | None = None, primary: bool = False) -> bool:
    return ledger.paid_allowed(cfg if cfg is not None else {},
                               primary=primary)


def supports_vision(cfg: dict) -> bool:
    return provider(cfg).get("vision", "false") == "true"


def supports_tools(cfg: dict) -> bool:
    return provider(cfg).get("tools", "false") == "true"


def _tools_ok(p: dict) -> bool:
    return p.get("tools", "false") == "true"


def action_text(cfg: dict) -> bool:
    return provider(cfg).get("action_text", "false") == "true"


def _first_token_s(cfg: dict) -> float:
    try:
        return float(cfg.get("brain", {}).get("first_token_s", "3"))
    except ValueError:
        return 3.0


def http_error_message(e) -> str:
    if not isinstance(e, urllib.error.HTTPError):
        return ""
    text = ""
    try:
        err = json.loads(e.read(2048).decode("utf-8", "replace")).get("error")
        text = str(err.get("message", "") if isinstance(err, dict)
                   else err or "")
    except Exception:
        pass
    finally:
        e.close()
    from .report import scrub_text
    return scrub_text(" ".join(text.split()))[:200]


def _regional_denied(p: dict, e) -> bool:
    return isinstance(e, urllib.error.HTTPError) and e.code in (401, 403)\
        and urlparse(p.get("base_url") or "").hostname == _region.US_HOST


def _post(url: str, headers: dict, body: dict, timeout: float = 60) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"User-Agent": UA, "Content-Type": "application/json",
                 **headers}, method="POST")
    with cancel.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _headers(p: dict) -> dict:
    if p["name"] == "trial":
        from . import trial
        return {"Authorization": f"Bearer {trial.token()}"}
    key = config.require_key(p["key_env"]) if p.get("key_env") else ""
    headers = {}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    headers.update(app_headers(p["base_url"]))
    return headers


def _provider_prefs(p: dict) -> dict | None:
    raw_order = p.get("provider_order") or p.get("provider")
    order: list[str] = []
    if isinstance(raw_order, str):
        order = [s.strip() for s in raw_order.split(",") if s.strip()]
    elif isinstance(raw_order, (list, tuple)):
        order = [str(s).strip() for s in raw_order if str(s).strip()]
    sort = str(p.get("provider_sort", "")).strip()
    allow_fallbacks = p.get("allow_fallbacks")
    prefs: dict = {}
    if order:
        prefs["order"] = order
    if sort in ("price", "throughput", "latency"):
        prefs["sort"] = sort
    if isinstance(allow_fallbacks, bool):
        prefs["allow_fallbacks"] = allow_fallbacks
    elif isinstance(allow_fallbacks, str) and allow_fallbacks.lower() in ("true", "false"):
        prefs["allow_fallbacks"] = allow_fallbacks.lower() == "true"
    return prefs or None


def is_openrouter(p: dict) -> bool:
    return p.get("kind") == "openai_compat"\
        and "openrouter.ai" in (p.get("base_url") or "")


def _web_plugin(p: dict, web) -> list | None:
    if not web or not is_openrouter(p):
        return None
    n = web.get("max_results") if isinstance(web, dict) else None
    plugin: dict = {"id": "web"}
    if isinstance(n, int) and n > 0:
        plugin["max_results"] = n
    return [plugin]


def citations_of(msg: dict | None, extra: list | None = None) -> list:
    out, seen = [], set()
    for a in list((msg or {}).get("annotations") or []) + list(extra or []):
        c = a.get("url_citation") if isinstance(a, dict) else None
        url = (c or {}).get("url")
        if url and url not in seen:
            seen.add(url)
            out.append({"title": str(c.get("title") or ""), "url": url})
    return out


def _ollama_msgs(messages: list) -> list:
    msgs = []
    for m in messages:
        m = dict(m)
        if isinstance(m.get("content"), list):
            text = "".join(c.get("text", "") for c in m["content"]
                           if c.get("type") == "text")
            imgs = [c["image_url"]["url"].split(",", 1)[-1]
                    for c in m["content"] if c.get("type") == "image_url"]
            m["content"] = text
            if imgs:
                m["images"] = imgs
        msgs.append(m)
    return msgs


def _sdk_key(p: dict) -> str:
    return config.require_key(p["key_env"]) if p.get("key_env") else ""


def _chat_one(p: dict, messages: list, tools, timeout, web=None,
              response_format=None) -> dict:
    if p["kind"] == "cli":
        from . import clibrain
        return clibrain.chat(p, messages)
    if p["name"] == "trial":
        from . import trial
        messages, tools = trial.text_only(messages), None
    if openrouter_sdk.wanted(p, web):
        key = _sdk_key(p)
        try:
            return openrouter_sdk.chat(
                p, key, messages, tools if _tools_ok(p) else None, timeout,
                prefs=_provider_prefs(p), response_format=response_format)
        except Unavailable:
            pass                                                      
    base = p["base_url"].rstrip("/")
    if p["kind"] == "ollama":
        body = {"model": p["model"], "messages": _ollama_msgs(messages),
                "stream": False}
        if tools and _tools_ok(p):
            body["tools"] = tools
        t0 = time.monotonic()
        resp = _post(f"{base}/api/chat", {}, body, timeout)
        lat_ms = round((time.monotonic() - t0) * 1000)
        msg = resp.get("message", {})
        return {"content": msg.get("content", ""), "raw": msg,
                "usage": ledger.usage_of(resp),
                "ttft_ms": None, "latency_ms": lat_ms}
    body = {"model": p["model"], "messages": messages, "max_tokens": 600,
            "usage": {"include": True}}                                 
    if response_format:
        body["response_format"] = response_format
    if tools and _tools_ok(p):
        body["tools"] = tools
        body["tool_choice"] = "auto"
    prefs = _provider_prefs(p)
    if prefs:
        body["provider"] = prefs
    plugins = _web_plugin(p, web)
    if plugins:
        body["plugins"] = plugins
    t0 = time.monotonic()
    resp = _post(f"{base}/chat/completions", _headers(p), body, timeout)
    msg = (resp.get("choices") or [{}])[0].get("message", {})
    if not msg.get("content") and not msg.get("tool_calls"):
                                                                          
                                                                          
        time.sleep(0.05)
        resp = _post(f"{base}/chat/completions", _headers(p), body, timeout)
        msg = (resp.get("choices") or [{}])[0].get("message", {})
    lat_ms = round((time.monotonic() - t0) * 1000)
    out = {"content": msg.get("content", ""), "raw": msg,
           "usage": ledger.usage_of(resp),
           "ttft_ms": None, "latency_ms": lat_ms}
    if plugins:
        out["citations"] = citations_of(msg)
    return out


def trace_stream(p: dict, headers_ms, ttft_ms, lat_ms, usage) -> None:
    from . import trace
    with contextlib.suppress(Exception):                                
        trace.stream_spans(headers_ms, ttft_ms, lat_ms,
                           int((usage or {}).get("out") or 0),
                           provider=p.get("name"), model=p.get("model"))


def _relax(r, timeout) -> None:
    try:
        r.fp.raw._sock.settimeout(timeout)
    except Exception:
        pass


def _stream_one(p: dict, messages: list, on_delta, timeout,
                first_token_s: float, web=None,
                max_tokens: int = 600, response_format=None) -> dict:
    if p["kind"] == "cli" or p["name"] == "trial":
                                                                       
                               
        res = _chat_one(p, messages, None, timeout)
        if on_delta and res.get("content"):
            on_delta(res["content"])
        return res
    if openrouter_sdk.wanted(p, web):
        key = _sdk_key(p)
        try:
            return openrouter_sdk.stream(
                p, key, messages, on_delta, timeout, first_token_s,
                max_tokens, prefs=_provider_prefs(p),
                response_format=response_format)
        except Unavailable:
            pass                                                      
    base = p["base_url"].rstrip("/")
    ollama = p["kind"] == "ollama"
    if ollama:
        body = {"model": p["model"], "messages": _ollama_msgs(messages),
                "stream": True}
        url, headers = f"{base}/api/chat", {}
    else:
        body = {"model": p["model"], "messages": messages,
                "max_tokens": max_tokens, "stream": True,
                "stream_options": {"include_usage": True},
                "usage": {"include": True}}
        if response_format:
            body["response_format"] = response_format
        prefs = _provider_prefs(p)
        if prefs:
            body["provider"] = prefs
        plugins = _web_plugin(p, web)
        if plugins:
            body["plugins"] = plugins
        url, headers = f"{base}/chat/completions", _headers(p)
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"User-Agent": UA, "Content-Type": "application/json",
                 **headers}, method="POST")
    t0 = time.monotonic()
    pc0 = time.perf_counter()                                         
    ttft_ms = headers_ms = None                                  
    acc, msg, usage, notes = "", {}, {}, []
    try:
        with cancel.urlopen(req, timeout=first_token_s) as r:
            headers_ms = round((time.perf_counter() - pc0) * 1000)
            for raw in r:
                cancel.check()
                line = raw.decode("utf-8", "replace").strip()
                if ollama:
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    piece = (chunk.get("message") or {}).get("content")\
                        or ""
                    done = bool(chunk.get("done"))
                    if done:
                        usage = ledger.usage_of(chunk)
                else:
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("usage"):
                        usage = ledger.usage_of(chunk)
                    choice = (chunk.get("choices") or [{}])[0]
                    piece = (choice.get("delta") or {}).get("content")\
                        or ""
                    notes.extend((choice.get("delta") or {})
                                 .get("annotations") or [])
                    if choice.get("message"):
                        msg = choice["message"]
                    done = False
                if piece:
                    if not acc:
                        ttft_ms = round((time.monotonic() - t0) * 1000)
                        _relax(r, timeout)
                    acc += piece
                    if on_delta:
                        on_delta(acc)
                elif not acc and time.monotonic() - t0 > first_token_s:
                    raise TimeoutError(
                        f"no first token within {first_token_s:g}s")
                if done:
                    break
        cancel.check()                                          
    except Exception as e:
        if cancel.is_cancelled():
            raise cancel.Cancelled() from e
        if acc:                                                          
            err = errors_codes.classify(e, "brain_down")
            err.committed = True
            raise err from e
        raise
    lat_ms = round((time.monotonic() - t0) * 1000)
    if not usage:                                                   
        usage = {"in": sum(len(str(m.get("content", "")))
                           for m in messages) // 4,
                 "out": len(acc) // 4, "cost": None}
    out = {"content": acc, "raw": msg or {"content": acc},
           "usage": usage, "ttft_ms": ttft_ms, "latency_ms": lat_ms}
    trace_stream(p, headers_ms, ttft_ms, lat_ms, usage)
    if not ollama and _web_plugin(p, web):
        out["citations"] = citations_of(msg, notes)
    return out


def _describe(p: dict, e: Exception) -> str:
    if p["name"] == "trial":
        from . import trial
        if trial.limit_reached(e):
            return f"brain provider 'trial': {trial.LIMIT_LINE}"
                                                                    
                                                                      
    if _regional_denied(p, e):
        return (f"brain provider '{p['name']}' was refused by the "
                f"{_region.US_HOST} region (HTTP {e.code}); run "
                f"`wispd doctor --live` for OpenRouter's reason")
    if errors_codes.is_connection_failure(e):
        return (f"brain provider '{p['name']}' unreachable at "
                f"{p['base_url']} ({e})")
    if errors_codes.is_timeout(e):
        return f"brain provider '{p['name']}' timed out ({e})"
    return f"brain provider '{p['name']}' failed ({e})"


def _transient_http(e) -> bool:
    return isinstance(e, urllib.error.HTTPError)\
        and e.code in (502, 503, 504)


def _attempt(p: dict, fn):
    try:
        return fn(p)
    except Exception as e:
        if cancel.is_cancelled():
            raise cancel.Cancelled() from e
        if getattr(e, "committed", False)\
                or not (errors_codes.is_connection_failure(e)
                        or _transient_http(e)):
            raise
        time.sleep(0.05 if not _transient_http(e) else 1.0)
        return fn(p)


def _run_chain(cfg: dict, fn, tools=None) -> dict:
    from . import trace
    allow_paid = cfg.get("brain", {}).get("allow_paid", "false") == "true"
    failures: list = []
    first_failed = None
    capped = errored = False
                                                                    
                                                                     
    attempted = denied = 0
    missing = None
    for i, p in enumerate(chain(cfg)):
        cancel.check()                                                  
        if not p["base_url"] and p["name"] == "trial":
            failures.append("brain provider 'trial' is off")
        elif not p["base_url"]:
            failures.append(f"brain provider '{p['name']}' needs "
                            f"brain.{p['name']}.base_url")
        elif p["paid"] and not budget_ok(cfg, primary=not i):
                                                                       
                                                                      
            capped = True
            failures.append(f"{p['name']}: spend cap reached, skipped")
        elif i and p["paid"] and not allow_paid:
            failures.append(f"{p['name']}: paid entry skipped")
            continue
        elif i and tools and not _tools_ok(p):
            failures.append(f"{p['name']}: no tool support, skipped")
            continue
        elif HEALTH is not None and HEALTH.known_down(
                f"brain_{p['name']}"):
            failures.append(f"{p['name']}: known down, skipped")
        else:
            try:
                res = _attempt(p, fn)
            except Exception as e:
                if getattr(e, "committed", False)\
                        or isinstance(e, cancel.Cancelled):
                    raise
                failures.append(_describe(p, e))
                if getattr(e, "code", "") == "key_missing":
                                                                        
                                                                       
                    missing = missing or e
                else:
                    attempted += 1
                    if _regional_denied(p, e):
                        denied += 1
                    errored = True
                    if HEALTH is not None:
                        HEALTH.report_failure(f"brain_{p['name']}",
                                              "brain_down")
            else:
                res["provider"] = p["name"]
                res["model"] = p["model"]
                res["fallback_from"] = first_failed
                ledger.note(p["name"], p["model"], p["paid"],
                            res.get("usage") or {},
                            ttft_ms=res.get("ttft_ms"),
                            latency_ms=res.get("latency_ms"))
                if first_failed:
                    trace.emit(trace.current(), "brain_fallback", "brain",
                               {"fallback_from": first_failed,
                                "to": p["name"], "model": p["model"],
                                "tried": failures[-3:]})
                return res
        if first_failed is None:
            first_failed = p["name"]
                                                                
    if missing and not errored:
        raise missing
    if capped and not errored:
        raise errors_codes.WispError("budget_exceeded",
                                     "; ".join(failures))
                                                                         
                                                
    if denied and denied == attempted:
                                                                       
        raise errors_codes.WispError("region_denied", "; ".join(failures))
    raise errors_codes.WispError("brain_down", "; ".join(failures))


def chat(messages: list, cfg: dict, tools: list | None = None,
         timeout: float = 60, web: bool | dict = False,
         response_format: dict | None = None) -> dict:
    kw = {"web": web} if web else {}
    if response_format:
        kw["response_format"] = response_format
    return _run_chain(
        cfg, lambda p: _chat_one(p, messages, tools, timeout, **kw), tools)


def chat_stream(messages: list, cfg: dict, on_delta=None,
                timeout: float = 60, web: bool | dict = False,
                first_token_s: float | None = None,
                max_tokens: int | None = None,
                response_format: dict | None = None) -> dict:
    ft = min(_first_token_s(cfg) if first_token_s is None
             else float(first_token_s), timeout)
    kw = {"web": web} if web else {}
    if max_tokens is not None:
        kw["max_tokens"] = int(max_tokens)
    if response_format:
        kw["response_format"] = response_format
    return _run_chain(
        cfg, lambda p: _stream_one(p, messages, on_delta, timeout, ft, **kw))
