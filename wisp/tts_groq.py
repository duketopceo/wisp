import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import namedtuple
from urllib.parse import urlparse

from . import cancel, config, ledger, platform

DEFAULT_MODEL = "canopylabs/orpheus-v1-english"
DEFAULT_VOICE = "hannah"
VOICES = ("autumn", "diana", "hannah", "austin", "daniel", "troy")
DEFAULT_BASE = "https://api.groq.com/openai/v1"
GROQ_KEY_REF = "omaseal://groq/default,GROQ_API_KEY"
MAX_CHARS = 200                                          
TERMS_BACKOFF_S = 3600                                           
RATE_DEFAULT_S = 60                                   
RATE_MAX_S = 86400
TIMEOUT_S = 30                                                        
FIRST_AUDIO_S = 4.0                                                       
                                                        
NET_BACKOFF_S = 60                                     
MAX_BYTES = 8 * 1024 * 1024
KEY_TTL_HIT_S = 600
KEY_TTL_MISS_S = 30
TERMS_LINK = ("https://console.groq.com/playground"
              "?model=canopylabs%2Forpheus-v1-english")

Audio = namedtuple("Audio", "data ms")


class GroqError(Exception):

    def __init__(self, kind: str, detail: str = "", retry_after: float = 0,
                 status: int = 0):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail
        self.retry_after = retry_after
        self.status = status


_LOCK = threading.Lock()
_KEYS: dict = {}                                              
_UNTIL = 0.0                                                      
_LAST: dict | None = None                                       
_LOADED = False
_RESERVED: set = set()                                                


def _now() -> float:
    return time.time()


def reset() -> None:
    global _UNTIL, _LAST, _LOADED
    with _LOCK:
        _KEYS.clear()
        _RESERVED.clear()
        _UNTIL, _LAST, _LOADED = 0.0, None, False


def _state_path():
    return config.DATA_DIR / "voice_groq.json"


def _read_state() -> dict | None:
    try:
        rec = json.loads(_state_path().read_text())
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and rec.get("class") else None


def _write_state(rec: dict) -> None:
    if not ledger.ACTIVE:
        return
    path = _state_path()
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(rec))
        os.replace(tmp, path)
    except OSError:
        pass


def _load() -> None:
    global _UNTIL, _LAST, _LOADED
    with _LOCK:
        if _LOADED:
            return
        _LOADED = True
        rec = _read_state() if _LAST is None else None
        if rec:
            _LAST = rec
            _UNTIL = max(_UNTIL, float(rec.get("until") or 0))


def last_error() -> dict | None:
    global _LAST
    _load()
    with _LOCK:
        if _LAST is None:
            _LAST = _read_state()
        return dict(_LAST) if _LAST else None


def backoff_until() -> float:
    _load()
    return _UNTIL


def fmt_time(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def _notified_path():
    return config.DATA_DIR / "voice_groq_notified.json"


def _notice_text(kind: str, until: float) -> str:
    tail = " Speaking in espeak until then."
    if kind == "terms":
        return ("Groq voice needs a one-time OK: accept the Orpheus terms "
                f"at {TERMS_LINK} and Wisp switches to it on its own."
                + tail)
    if kind == "rate_limit":
        return ("Groq voice hit its rate limit. Wisp speaks in espeak "
                f"until {fmt_time(until)}; a paid Groq tier lifts the "
                "limit.")
    if kind == "auth":
        return ("Groq rejected the key, so Wisp speaks in espeak. Fix the "
                "key in omaseal (groq/default) or GROQ_API_KEY.")
    return ("Groq voice failed once and Wisp fell back to espeak. Run "
            "wispd doctor to see why.")


def _announce(rec: dict, cfg) -> None:
    if not ledger.ACTIVE:
        return
    kind = rec["class"]
    path = _notified_path()
    with _LOCK:
        if kind in _RESERVED:
            return
        try:
            shown = json.loads(path.read_text())
            shown = shown if isinstance(shown, list) else []
        except (OSError, ValueError):
            shown = []
        if kind in shown:
            return
        _RESERVED.add(kind)
    try:
        from . import notify
        decision = notify.send(_notice_text(kind, rec["until"]),
                               "attention", cfg=cfg,
                               key=f"voice-groq-{kind}")
    except Exception:                                               
        decision = ""
    if decision not in ("sent", "held"):
        with _LOCK:
            _RESERVED.discard(kind)
        return
    with _LOCK:
        try:
            shown = json.loads(path.read_text())
            shown = shown if isinstance(shown, list) else []
        except (OSError, ValueError):
            shown = []
        if kind in shown:
            return
        tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(shown + [kind]))
            os.replace(tmp, path)
        except OSError:
            pass                                                        


def _trip(err: GroqError, cfg=None) -> None:
    global _UNTIL, _LAST
    now = _now()
    until = 0.0
    secret = key(cfg) if cfg is not None else ""
    if secret and secret in err.detail:
        err.detail = err.detail.replace(secret, "[key]")
        err.args = (f"{err.kind}: {err.detail}",)
    if err.kind == "terms":
        until = now + TERMS_BACKOFF_S
    elif err.kind == "rate_limit":
        wait = err.retry_after or RATE_DEFAULT_S
        until = now + min(float(wait), RATE_MAX_S)
    elif err.kind == "net" or (err.kind == "http" and err.status >= 500):
        until = now + NET_BACKOFF_S
    rec = {"class": err.kind, "ts": now, "until": until,
           "detail": err.detail[:300]}
    with _LOCK:
        _LAST = rec
        if until:
            _UNTIL = max(_UNTIL, until)
    _write_state(rec)
    _announce(rec, cfg)


def _voice_cfg(cfg) -> dict:
    return (cfg or {}).get("voice") or {}


def provider(cfg) -> str:
    return str(_voice_cfg(cfg).get("provider", "groq")).strip().lower()\
        or "groq"


def model(cfg) -> str:
    return str(_voice_cfg(cfg).get("tts_model", "")).strip() or DEFAULT_MODEL


def voice(cfg) -> str:
    return (str(_voice_cfg(cfg).get("tts_voice", "")).strip()
            or DEFAULT_VOICE)


def base_url(cfg) -> str:
    return (str(_voice_cfg(cfg).get("tts_base_url", "")).strip()
            or DEFAULT_BASE).rstrip("/")


def _key_ref(cfg) -> str:
    stt = (cfg or {}).get("stt") or {}
    host = urlparse(str(config.stt_settings(cfg)["base_url"])).hostname or ""
    if stt.get("key_env") and host.split(".")[-2:] == ["groq", "com"]:
        return str(stt["key_env"])
    return GROQ_KEY_REF


def _safe_url(url: str) -> bool:
    u = urlparse(url)
    return u.scheme == "https" or (
        u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost",
                                              "::1"))


def key(cfg) -> str:
    ref = _key_ref(cfg)
    now = time.monotonic()
    with _LOCK:
        hit = _KEYS.get(ref)
        if hit and hit[1] > now:
            return hit[0]
    value = config.load_env_key(ref)
    with _LOCK:
        _KEYS[ref] = (value, now + (KEY_TTL_HIT_S if value
                                    else KEY_TTL_MISS_S))
    return value


def player_argv(path: str) -> list | None:
    pre = platform.audio_player()
    return pre + [path] if pre else None


def available(cfg) -> bool:
    return provider(cfg) == "groq" and bool(key(cfg))\
        and player_argv("x") is not None


def usable(cfg) -> bool:
    return available(cfg) and _now() >= backoff_until()


_CLAUSE = re.compile(r"(?<=[,;:—–])\s+")


def _words(part: str, limit: int) -> list:
    out, cur = [], ""
    for w in part.split():
        while len(w) > limit:
            if cur:
                out.append(cur)
                cur = ""
            out.append(w[:limit])
            w = w[limit:]
        if cur and len(cur) + 1 + len(w) > limit:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        out.append(cur)
    return out


def chunks(text: str, limit: int = MAX_CHARS) -> list:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return [text] if text else []
    pieces = []
    for clause in _CLAUSE.split(text):
        pieces += _words(clause, limit)
    out, cur = [], ""
    for p in pieces:
        if cur and len(cur) + 1 + len(p) <= limit:
            cur = f"{cur} {p}"
        else:
            if cur:
                out.append(cur)
            cur = p
    if cur:
        out.append(cur)
    return out


def wav_ms(data: bytes) -> int:
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV")
    rate = ch = bits = 0
    i = 12
    while i + 8 <= len(data):
        cid = data[i:i + 4]
        size = int.from_bytes(data[i + 4:i + 8], "little")
        body = i + 8
        if cid == b"fmt " and body + 16 <= len(data):
            ch = int.from_bytes(data[body + 2:body + 4], "little")
            rate = int.from_bytes(data[body + 4:body + 8], "little")
            bits = int.from_bytes(data[body + 14:body + 16], "little")
        elif cid == b"data":
            avail = len(data) - body
            if size == 0 or size > avail:
                size = avail
            if not (rate and ch and bits) or size <= 0:
                raise ValueError("no audio")
            return round(size * 8 * 1000 / (rate * ch * bits))
        i = body + size + (size & 1)
    raise ValueError("no data chunk")


def classify(status: int, headers, body: bytes) -> GroqError:
    try:
        err = (json.loads(body.decode("utf-8", "replace")) or {}).get(
            "error") or {}
    except (ValueError, AttributeError):
        err = {}
    if not isinstance(err, dict):
        err = {}
    msg = str(err.get("message", ""))
    code = str(err.get("code", ""))
    if status == 400 and (code == "model_terms_required"
                          or "requires terms acceptance" in msg):
        return GroqError("terms", msg or "model terms not accepted")
    if status == 429:
        raw = None
        try:
            raw = headers.get("retry-after") or headers.get("Retry-After")
        except AttributeError:
            pass
        try:
            wait = float(raw)
        except (TypeError, ValueError):
            wait = 0.0
        return GroqError("rate_limit", msg or "rate limited",
                         wait if wait > 0 else RATE_DEFAULT_S)
    if status in (401, 403):
        return GroqError("auth", msg or f"HTTP {status}")
    return GroqError("http", msg or f"HTTP {status}", status=status)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def _open(req, timeout, token):
    return cancel.urlopen_with(token, req, timeout=timeout,
                               handlers=(_NoRedirect(),))


class Fetcher:

    def __init__(self, cfg):
        self.cfg = cfg
        self.token = cancel.CancelToken()
        self._resps: set = set()
        self._lock = threading.Lock()

    def synth(self, text: str, on_headers=None) -> Audio:
        self.token.check()
        cfg = self.cfg
        if not available(cfg):
            raise GroqError("nokey", "no Groq key or no player")
        if _now() < backoff_until():
            raise GroqError("backoff", "waiting out a Groq backoff")
        if not ledger.paid_allowed(cfg):
            raise GroqError("budget", "daily spend cap reached")
        if not _safe_url(base_url(cfg)):
            err = GroqError("config", "tts_base_url must be https")
            _trip(err, cfg)
            raise err
        body = json.dumps({"model": model(cfg), "input": text,
                           "voice": voice(cfg),
                           "response_format": "wav"}).encode()
        req = urllib.request.Request(
            base_url(cfg) + "/audio/speech", data=body, method="POST",
            headers={"Authorization": "Bearer " + key(cfg),
                     "Content-Type": "application/json",
                     "User-Agent": "wisp/1.0"})
        resp = None
        try:
            try:
                resp = _open(req, TIMEOUT_S, self.token)
                                                                         
                                                                 
                ledger.note_chars("groq", model(cfg), len(text))
                if on_headers is not None:
                    on_headers()
                with self._lock:
                    self._resps.add(resp)
                data = resp.read(MAX_BYTES + 1)
            except urllib.error.HTTPError as e:
                if self.token.cancelled:
                    raise cancel.Cancelled() from e
                try:
                    detail = e.read(4096)
                except Exception:                 
                    detail = b""
                e.close()
                err = classify(e.code, e.headers, detail)
                _trip(err, cfg)
                raise err from None
            except cancel.Cancelled:
                raise
            except (urllib.error.URLError, OSError,
                    http.client.HTTPException) as e:
                if self.token.cancelled:
                    raise cancel.Cancelled() from e
                err = GroqError("net", str(e))
                _trip(err, cfg)
                raise err from None
        finally:
            if resp is not None:
                with self._lock:
                    self._resps.discard(resp)
                try:
                    resp.close()
                except Exception:                 
                    pass
        self.token.check()
        try:
            if len(data) > MAX_BYTES:
                raise ValueError("response too large")
            ms = wav_ms(data)
        except ValueError as e:
            err = GroqError("bad_audio", str(e))
            _trip(err, cfg)
            raise err from None
        self._recovered()
        return Audio(data, ms)

    @staticmethod
    def _recovered() -> None:
        global _LAST
        with _LOCK:
            if _LAST is None or _now() < _UNTIL:
                return
            _LAST = None
        if ledger.ACTIVE:
            try:
                _state_path().unlink()
            except OSError:
                pass

    def close(self) -> None:
        self.token.cancel()
        with self._lock:
            resps, self._resps = list(self._resps), set()
        for r in resps:
            try:
                r.close()
            except Exception:                 
                pass
