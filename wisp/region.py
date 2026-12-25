import json
import urllib.error
import urllib.request
from urllib.parse import urlparse

GLOBAL_HOST = "openrouter.ai"
US_HOST = "us.openrouter.ai"
REGIONS = ("global", "us")
DEFAULT = "global"

NOTE = ('Optional: set [brain.openrouter] region = "us" to send every '
        "OpenRouter call to the US endpoint. It serves fewer models "
        "(for example no google/gemini-*); wispd doctor lists any "
        "configured model it cannot serve.")


def region(cfg: dict | None) -> str:
    raw = str(((cfg or {}).get("brain.openrouter") or {}).get("region", "")
              ).strip().lower()
    return raw if raw in REGIONS else DEFAULT


def apply(cfg: dict | None, url: str) -> str:
    if not url or region(cfg) != "us":
        return url
    p = urlparse(url)
    if p.hostname != GLOBAL_HOST:
        return url
    return p._replace(netloc=US_HOST + (f":{p.port}" if p.port else "")
                      ).geturl()


def base_url(cfg: dict | None) -> str:
    return apply(cfg, f"https://{GLOBAL_HOST}/api/v1")


def _spec_model(spec: str, default_name: str = "openrouter") -> str:
    spec = (spec or "").strip()
    if not spec:
        return ""
    name, sep, model = spec.partition(":")
    if sep and "/" not in name:
        return model.strip() if name.strip() == default_name else ""
    return spec


def configured_models(cfg: dict | None) -> list[tuple[str, str]]:
    cfg = cfg or {}
    b, g = cfg.get("brain", {}), cfg.get("ground", {})
    a, s = cfg.get("agent", {}), cfg.get("sense", {})
    found: list[tuple[str, str]] = []
    for setting, raw in (
            ("brain.default", b.get("default")
             or "openrouter:" + str(a.get("answer_model", "")
                                    or "google/gemini-3.5-flash-lite")),
            ("brain.fast_model", b.get("fast_model")),
            ("brain.teach_model", b.get("teach_model")),
            ("ground.vlm_brain", g.get("vlm_brain")),
            ("sense.model", s.get("model")),
            ("agent.model", a.get("model")),
            ("router.model", (cfg.get("router") or {}).get("model"))):
        m = _spec_model(str(raw or ""))
        if m:
            found.append((setting, m))
    for part in str(b.get("fallback", "") or "").split(","):
        m = _spec_model(part)
        if m:
            found.append(("brain.fallback", m))
    seen, out = set(), []
    for setting, m in found:
        if (setting, m) not in seen:
            seen.add((setting, m))
            out.append((setting, m))
    return out


def fetch_models(cfg: dict | None, key: str = "", timeout: float = 8.0,
                 opener=urllib.request.urlopen) -> set[str]:
    req = urllib.request.Request(
        base_url(cfg) + "/models",
                                                                    
                                                               
        headers={"User-Agent": "wisp/1.0",
                 **({"Authorization": f"Bearer {key}"} if key else {})})
    with opener(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return {str(m["id"]) for m in data.get("data", []) if m.get("id")}


def live_models(cfg: dict | None) -> list[str]:
    cfg = cfg or {}
    wanted = {"brain.default", "brain.fallback", "ground.vlm_brain"}
    found = [m for s, m in configured_models(cfg) if s in wanted]
    m = _spec_model(str((cfg.get("router") or {}).get("ambiguity_model", "")))
    if m:
        found.append(m)
    return list(dict.fromkeys(found))


def models_missing(cfg: dict | None, available) -> list[tuple[str, str]]:
    have = set(available)
    return [(setting, m) for setting, m in configured_models(cfg)
            if m not in have]
