from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

CLICK = "click"
HOVER = "hover"
AREA = "area"
HANDLE = "handle"
MOTION = "motion"
VOICE_CONFIRM = "voice-confirm"

KINDS = (CLICK, HOVER, AREA, HANDLE, MOTION, VOICE_CONFIRM)

                                                                         
TABLE = {
    CLICK: ("ring with radius", "click in radius"),
    HOVER: ("dashed ring", "pointer rest"),
    AREA: ("soft highlight region", "settle or voice"),
    HANDLE: ("small marker", "settle or voice"),
    MOTION: ("arrow or curve", "settle or voice"),
    VOICE_CONFIRM: ("none, caption chip", "continue"),
}

                                                                      
DEFAULT_CLICK_RADIUS = 30

_RADIUS_MIN, _RADIUS_MAX = 4, 400

_warned: set = set()

                                                                         
_FIELD_LABEL = re.compile(
    r"\b(search|text|input|address|url|password|name|email|filename|file name)"
    r"\s*(box|field|bar|entry|input)\b|\btextbox\b|\btext area\b",
    re.IGNORECASE)
_ENTRY_VERB = re.compile(r"^\s*(type|paste|write)\b", re.IGNORECASE)


def parse_kind(raw) -> str:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return CLICK
    name = str(raw).strip().lower().replace("_", "-").replace(" ", "-")
    if name == "voice":
        name = VOICE_CONFIRM
    if name in KINDS:
        return name
    if name not in _warned:
        _warned.add(name)
        log.warning("unknown step kind %r, using voice-confirm", str(raw)[:40])
    return VOICE_CONFIRM


def parse_radius(raw) -> int | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    r = int(raw)
    return r if _RADIUS_MIN <= r <= _RADIUS_MAX else None


def is_text_entry(text: str, label: str) -> bool:
    return bool(_FIELD_LABEL.search(label or "")
                or _ENTRY_VERB.match(text or ""))


def settle_kind(kind: str, text: str = "", label: str = "") -> str:
    if kind == CLICK and is_text_entry(text, label):
        return VOICE_CONFIRM
    return kind


def effective_radius(kind: str, radius: int | None) -> int | None:
    if radius is not None:
        return radius
    return DEFAULT_CLICK_RADIUS if kind in (CLICK, HOVER) else None


def _reset_warned() -> None:
    _warned.clear()
