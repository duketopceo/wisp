import datetime as _dt
import json
import os
import logging
import threading

from . import config

import fcntl


def _lock_append(fd) -> None:
    fcntl.flock(fd, fcntl.LOCK_EX)


def _unlock(fd) -> None:
    pass                                  

log = logging.getLogger(__name__)

                                                                   
PRICES = {
    "meta-llama/llama-4-maverick": (0.15, 0.60),
    "meta-llama/llama-4-scout": (0.08, 0.30),
    "google/gemini-2.5-flash": (0.30, 2.50),
    "google/gemini-2.5-flash-lite": (0.10, 0.40),
    "google/gemini-3.5-flash-lite": (0.30, 2.50),
    "openai/gpt-4o-mini": (0.15, 0.60),
    "openai/gpt-4.1-mini": (0.40, 1.60),
    "qwen/qwen3-235b-a22b": (0.13, 0.60),
    "x-ai/grok-4.7": (1.60, 4.80),
    "particle-ai/particle-1": (0.05, 0.25),
    "openrouter/particle-ai/particle-1": (0.05, 0.25),
    "deepseek/deepseek-v4-flash": (0.14, 0.28),
    "deepseek/deepseek-v4.1-flash": (0.14, 0.28),
    "openrouter/deepseek/deepseek-v4-flash": (0.14, 0.28),
    "openrouter/deepseek/deepseek-v4.1-flash": (0.14, 0.28),
}
UNKNOWN_PRICE = (10.0, 30.0)
                                                                     
                                
CHAR_PRICES = {"canopylabs/orpheus-v1-english": 22.0}
UNKNOWN_CHAR_PRICE = 22.0
DEFAULT_DAILY_USD = 8.0
DEFAULT_MONTHLY_USD = 160.0
LEGACY_NAME = "spend.jsonl"

                                                                        
ACTIVE = False

_LOCK = threading.Lock()
_BY_PROVIDER: dict = {}                                                  
_SESSION = {"cost": 0.0, "prompt_tokens": 0, "completion_tokens": 0,
            "calls": 0}
_HINTED = False
_BUS = None
_CFG = None


def path():
    return config.DATA_DIR / "usage.jsonl"


def _now():
    return _dt.datetime.now()


def price(model: str, tokens_in: int, tokens_out: int) -> float:
    pin, pout = PRICES.get(model, UNKNOWN_PRICE)
    return (tokens_in * pin + tokens_out * pout) / 1_000_000


def price_chars(model: str, chars: int) -> float:
    return chars * CHAR_PRICES.get(model, UNKNOWN_CHAR_PRICE) / 1_000_000


def record(provider: str, model: str, tokens_in: int, tokens_out: int,
           usd=None, paid: bool = False, now=None, p=None, path=None,
           ttft_ms: int | None = None, latency_ms: int | None = None):
    now = now or _now()
    if not paid:
        usd = 0.0
    elif usd is None:
        usd = price(model, int(tokens_in), int(tokens_out))
    row = {"ts": now.isoformat(timespec="seconds"), "provider": provider,
           "model": model, "in": int(tokens_in), "out": int(tokens_out),
           "usd": round(float(usd), 8), "paid": bool(paid)}
    if ttft_ms is not None:
        row["ttft_ms"] = int(ttft_ms)
    if latency_ms is not None:
        row["latency_ms"] = int(latency_ms)
    target = path or p or globals()["path"]()
    line = (json.dumps(row, separators=(",", ":")) + "\n").encode()
    target.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        fd = os.open(target, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            _lock_append(fd)
            try:
                os.write(fd, line)
            finally:
                _unlock(fd)
        finally:
            os.close(fd)                                     
    return row


def _lines(target):
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return
    for ln in text.splitlines():
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict):
            yield r


def _legacy_row(r: dict):
    try:
        ts = _dt.datetime.fromtimestamp(float(r["ts"]))
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    return {"ts": ts.isoformat(timespec="seconds"),
            "provider": "openrouter", "model": r.get("model") or "?",
            "in": int(_num(r.get("prompt_tokens"))),
            "out": int(_num(r.get("completion_tokens"))),
            "usd": _num(r.get("cost")), "paid": True,
            "source": LEGACY_NAME}


def _rows(target):
    yield from _lines(target)
    for r in _lines(target.with_name(LEGACY_NAME)):
        m = _legacy_row(r)
        if m is not None:
            yield m


def _num(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def totals(now=None, path=None) -> dict:
    now = now or _now()
    day, month = now.date().isoformat(), now.strftime("%Y-%m")
    t = {"today_usd": 0.0, "month_usd": 0.0, "calls_today": 0,
         "tokens_in": 0, "tokens_out": 0, "by_model": {}}
    for r in _rows(path or globals()["path"]()):
        ts = str(r.get("ts", ""))
        usd = _num(r.get("usd"))
        if ts[:7] == month:
            t["month_usd"] += usd
        if ts[:10] != day:
            continue
        t["today_usd"] += usd
        t["calls_today"] += 1
        t["tokens_in"] += int(_num(r.get("in")))
        t["tokens_out"] += int(_num(r.get("out")))
        key = f"{r.get('provider', '?')}:{r.get('model', '?')}"
        m = t["by_model"].setdefault(
            key, {"calls": 0, "usd": 0.0, "in": 0, "out": 0})
        m["calls"] += 1
        m["usd"] += usd
        m["in"] += int(_num(r.get("in")))
        m["out"] += int(_num(r.get("out")))
    t["today_usd"] = round(t["today_usd"], 6)
    t["month_usd"] = round(t["month_usd"], 6)
    for m in t["by_model"].values():
        m["usd"] = round(m["usd"], 6)
    return t


def _cap(v):
    try:
        c = float(v)
    except (TypeError, ValueError):
        return None
    return c if c >= 0 else None


def caps(cfg: dict) -> tuple:
    global _HINTED
    cfg = cfg or {}
    b = cfg.get("budget", {})
    if "daily_usd" in b:
        daily = _cap(b["daily_usd"])
    elif "daily_cap_usd" in cfg.get("brain", {}):
        daily = _cap(cfg["brain"]["daily_cap_usd"])
        if not _HINTED:
            _HINTED = True
            log.warning("[brain] daily_cap_usd is deprecated; "
                        "use [budget] daily_usd")
    else:
        daily = DEFAULT_DAILY_USD
    monthly = _cap(b["monthly_usd"]) if "monthly_usd" in b\
        else DEFAULT_MONTHLY_USD
    return daily, monthly


def gate_primary(cfg: dict) -> bool:
    return str((cfg or {}).get("budget", {}).get(
        "gate_primary", "false")).strip().lower() == "true"


def window(days: int, now=None, path=None) -> dict:
    now = now or _now()
    first = (now.date() - _dt.timedelta(days=max(1, days) - 1)).isoformat()
    last = now.date().isoformat()
    usd, calls = 0.0, 0
    for r in _rows(path or globals()["path"]()):
        day = str(r.get("ts", ""))[:10]
        if first <= day <= last:
            usd += _num(r.get("usd"))
            calls += 1
    return {"usd": round(usd, 6), "calls": calls, "days": max(1, days)}


def last_call(now=None, path=None) -> dict | None:
    best = None
    for r in _rows(path or globals()["path"]()):
        if best is None or str(r.get("ts", "")) >= str(best.get("ts", "")):
            best = r
    if best is None:
        return None
    return {"provider": str(best.get("provider", "?")),
            "model": str(best.get("model", "?")),
            "ts": str(best.get("ts", ""))}


def status(cfg: dict, now=None, path=None) -> dict:
    t = totals(now, path)
    daily, monthly = caps(cfg)
    reason = None
    if daily is not None and t["today_usd"] >= daily:
        reason = "daily_cap"
    elif monthly is not None and t["month_usd"] >= monthly:
        reason = "monthly_cap"
    return {**t, "cap_usd": daily, "monthly_cap_usd": monthly,
            "blocked": reason is not None, "reason": reason}


def paid_allowed(cfg: dict, now=None, path=None,
                 primary: bool = False) -> bool:
    try:
        if not status(cfg, now, path)["blocked"]:
            return True
    except Exception:                
        pass
    return primary and not gate_primary(cfg)


def spend_field(cfg: dict, now=None, path=None) -> dict:
    try:
        s = status(cfg, now, path)
    except Exception:                
        daily, monthly = caps(cfg)
        return {"today_usd": 0.0, "cap_usd": daily, "month_usd": 0.0,
                "monthly_cap_usd": monthly, "blocked": True}
    return {"today_usd": round(s["today_usd"], 4), "cap_usd": s["cap_usd"],
            "month_usd": round(s["month_usd"], 4),
            "monthly_cap_usd": s["monthly_cap_usd"],
            "blocked": s["blocked"]}


def attach(bus, cfg) -> None:
    global _BUS, _CFG
    _BUS, _CFG = bus, cfg
    publish()


def publish() -> None:
    if _BUS is None or _CFG is None:
        return
    try:
        _BUS.publish(None, spend=spend_field(_CFG))
    except Exception:                
        pass


def health_hook(cfg: dict, path=None, clock=None):
    def probe():
        now = clock() if clock else None
        spend = spend_field(cfg, now, path)
        if _BUS is not None and _CFG is cfg:
            try:
                _BUS.publish(None, spend=spend)
            except Exception:                
                pass
        if spend["blocked"]:
            return {"ok": False, "code": "budget_exceeded"}
        return {"ok": True, "code": None}
    return probe


def usage_of(resp: dict) -> dict:
    resp = resp or {}
    u = resp.get("usage") or ({k: resp[k] for k in (
        "prompt_eval_count", "eval_count") if k in resp})
    if not isinstance(u, dict):
        u = {}
    tin = u.get("prompt_tokens", u.get("input_tokens", u.get("prompt_eval_count")))
    tout = u.get("completion_tokens",
                 u.get("output_tokens", u.get("eval_count")))
    cost = u.get("cost")
    return {"in": int(_num(tin)), "out": int(_num(tout)),
            "cost": None if cost is None else _num(cost)}


def reset_session() -> None:
    for k in _SESSION:
        _SESSION[k] = 0
    with _LOCK:
        _BY_PROVIDER.clear()


def provider_totals() -> dict:
    with _LOCK:
        return dict(_BY_PROVIDER)


def session_totals() -> dict:
    return dict(_SESSION)


def note(provider: str, model: str, paid: bool, usage: dict,
         ttft_ms: int | None = None, latency_ms: int | None = None):
    try:
        tin = usage.get("in", usage.get("prompt_tokens", 0))
        tout = usage.get("out", usage.get("completion_tokens", 0))
        cost = usage.get("cost")
        usd = 0.0 if not paid else (
            price(model, int(_num(tin)), int(_num(tout)))
            if cost is None else _num(cost))
        with _LOCK:
            _SESSION["calls"] += 1
            _SESSION["prompt_tokens"] += int(_num(tin))
            _SESSION["completion_tokens"] += int(_num(tout))
            _SESSION["cost"] += usd
            _BY_PROVIDER[provider] = _BY_PROVIDER.get(provider, 0.0) + usd
    except Exception:                
        pass
    if not ACTIVE:
        return None
    try:
        row = record(provider, model, tin, tout, usd=usage.get("cost"),
                     paid=paid, ttft_ms=ttft_ms, latency_ms=latency_ms)
    except Exception:                
        return None
    publish()
    return row


def note_chars(provider: str, model: str, chars: int):
    return note(provider, model, True,
                {"in": int(chars), "out": 0,
                 "cost": price_chars(model, int(chars))})
