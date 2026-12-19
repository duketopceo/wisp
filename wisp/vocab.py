import json

from . import config

CACHE = config.DATA_DIR / "vocab.txt"
ACTIVITY = config.DATA_DIR / "activity.jsonl"
_MAX_TERMS = 14                                         
_MAX_CHARS = 160
_TOP_APPS = 3
                                                                       
CORE_TERMS = ("Wisp", "Omarchy", "Hyprland", "OpenRouter")

                                                      
_STOP = {"the", "and", "for", "with", "this", "that", "com", "www",
         "mozilla", "firefox", "untitled", "home", "new", "tab",
         "http", "https", "file", "google", "search", "page"}


def _jsonl_tail(path, n: int) -> list:
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return []
    out = []
    for l in lines[-n:]:
        try:
            out.append(json.loads(l))
        except ValueError:
            pass
    return out


def _app_terms() -> list:
    out = []
    try:
        from . import platform
        app = (platform.active_window() or {}).get("app", "")
        if app:
            out.append(app)
    except Exception:
        pass
    counts = {}
    for rec in _jsonl_tail(ACTIVITY, 200):
        app = ((rec.get("window") or {}).get("app") or "").strip()
        if app:
            counts[app] = counts.get(app, 0) + 1
    out += sorted(counts, key=lambda a: (-counts[a], a))[:_TOP_APPS]
    return out


def collect(cfg: dict) -> list:
    terms, seen = [], set()
    size = 0

    def add(term: str):
        nonlocal size
        t = term.strip()
        k = t.lower()
        if len(t) > 2 and k not in seen and k not in _STOP\
                and len(terms) < _MAX_TERMS\
                and size + len(t) + 2 <= _MAX_CHARS:
            seen.add(k)
            terms.append(t)
            size += len(t) + 2

    for t in (cfg.get("stt", {}).get("prompt") or "").split(","):
        add(t)
    for t in CORE_TERMS:
        add(t)
    for t in _app_terms():
        add(t)
    return terms


def build(cfg: dict) -> str:
    static = cfg.get("stt", {}).get("prompt", "")
    if cfg.get("stt", {}).get("vocab_dynamic", "true") == "false":
        return static
    terms = collect(cfg)
    text = ", ".join(terms) if terms else static
    try:
        CACHE.write_text(text + "\n")
    except OSError:
        pass
    return text
