import threading

MODES = ("auto", "background", "pointer")

                                                                        
_BACKGROUND_TOOLS = frozenset({
    "type_text", "key", "fill", "scroll",
    "focus", "tab", "workspace", "launch", "close", "media",
})
_POINTER_TOOLS = frozenset({"click", "move"})

_LOCAL = threading.local()


def mode(cfg: dict | None) -> str:
    v = str(((cfg or {}).get("cua") or {}).get("delivery") or "")
    v = v.strip().lower()
    return v if v in MODES else "auto"


def note(d: str) -> None:
    _LOCAL.mode = d


def last() -> str:
    return getattr(_LOCAL, "mode", "") or ""


def clear() -> None:
    _LOCAL.mode = ""


def backend_delivery(backend: str | None, op: str) -> str:
    if backend in (None, "", "guide"):
        return "guide"
    if backend == "vpointer":
                                                                 
                                                                
        return "background"
    if backend == "cua" and op == "click":
                                                                     
                                                                 
        return "background"
    return "pointer"


def resolve_backend(cfg: dict | None, op: str) -> str | None:
    from . import platform
    b = platform.pointer_backend(cfg)
    if b is None:
        return None
    m = mode(cfg)
    from . import pointer
    pin = str(((cfg or {}).get("pointer") or {}).get("backend") or "")
                                                                      
                                                             
    auto_pin = pin.strip().lower() not in pointer.NAMES + ("none",)
    if m == "pointer" and op == "click" and b == "cua" and auto_pin:
                                                                   
                                                                    
        b = platform.pointer_backend(cfg, exclude=("cua",)) or b
    if m == "background" and backend_delivery(b, op) == "pointer":
        return None
    return b


def planned(name: str, cfg: dict | None) -> str:
    if name in _BACKGROUND_TOOLS:
        return "background"
    if name not in _POINTER_TOOLS:
        return ""
    if (cfg or {}).get("screen", {}).get("dom_page"):
        return "background"
    mode = (cfg or {}).get("pointer", {}).get("mode", "guide")
    if mode not in ("drive", "auto"):
        return "guide"
    return backend_delivery(resolve_backend(cfg, name), name)
