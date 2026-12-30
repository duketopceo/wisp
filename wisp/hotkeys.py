"""Human-readable map of Wisp's global and in-turn keys."""

from __future__ import annotations

from typing import Any


def _section(cfg: dict | None, name: str) -> dict:
    value = (cfg or {}).get(name, {})
    return value if isinstance(value, dict) else {}


def _string(value: Any, fallback: str) -> str:
    text = str(value if value is not None else fallback).strip()
    return text or fallback


def _chord_setting(section: dict, key: str, fallback: str) -> str:
    """Apply the default only when the setting is absent."""
    if key not in section or section[key] is None:
        return fallback
    return str(section[key]).strip()


def talk_chord(cfg: dict | None) -> str:
    hk = _section(cfg, "hotkey")
    return f"{_string(hk.get('mod'), 'SUPER').upper()} + {_string(hk.get('key'), 'D').upper()}"


_ALT_TOKENS = frozenset({"ALT", "MOD1", "ALT_L", "ALT_R"})


def _has_alt_mod(mod: str) -> bool:
    return any(token in _ALT_TOKENS for token in
               (part.strip().upper() for part in mod.split("+")))


def rate_chord(cfg: dict | None) -> str:
    hk = _section(cfg, "hotkey")
    mod = _string(hk.get("mod"), "SUPER").upper()
    key = _string(hk.get("key"), "D").upper()
    extra = "CTRL" if _has_alt_mod(mod) else "ALT"
    return f"{mod} + {extra} + {key}"


def chord_identity(combo: str) -> tuple[int, str, tuple[str, ...]]:
    """Return mask, key, and side-specific modifiers independent of order."""
    return _combo_parts(combo)


def cancel_chord(cfg: dict | None) -> str:
    hk = _section(cfg, "hotkey")
    mod = _string(hk.get("mod"), "SUPER").upper()
    key = _string(hk.get("key"), "D").upper()
    cancel = _string(hk.get("cancel_key"), "C").upper()
    extra = "CTRL" if _has_alt_mod(mod) else "ALT"
    fallback_text = _chord_setting(
        _section(cfg, "composer"), "fallback_chord", "SUPER + ALT + X")
    fallback = chord_identity(fallback_text) if fallback_text else None
    rate = chord_identity(f"{mod} + {extra} + {key}")

    def usable(candidate: str) -> bool:
        chord = chord_identity(f"{mod} + {extra} + {candidate}")
        return chord not in (rate, fallback)

    if not usable(cancel):
        choices = [cancel] if cancel not in ("C", "X", "V", "B", "N") else []
        choices += ["C", "X", "V", "B", "N"]
        for candidate in choices:
            if usable(candidate):
                cancel = candidate
                break
    return f"{mod} + {extra} + {cancel}"


_MOD_BITS = {"SHIFT": 1, "CAPS": 2, "CTRL": 4, "CONTROL": 4,
             "ALT": 8, "MOD1": 8, "MOD2": 16, "MOD3": 32,
             "SUPER": 64, "WIN": 64, "MOD4": 64, "LOGO": 64,
             "MOD5": 128,
             "SHIFT_L": 1, "SHIFT_R": 1,
             "CTRL_L": 4, "CTRL_R": 4,
             "CONTROL_L": 4, "CONTROL_R": 4,
             "ALT_L": 8, "ALT_R": 8,
             "SUPER_L": 64, "SUPER_R": 64,
             "WIN_L": 64, "WIN_R": 64,
             "MOD4_L": 64, "MOD4_R": 64,
             "LOGO_L": 64, "LOGO_R": 64}
_SIDE_MODS = {
    "SHIFT_L": "SHIFT_L", "SHIFT_R": "SHIFT_R",
    "CTRL_L": "CTRL_L", "CONTROL_L": "CTRL_L",
    "CTRL_R": "CTRL_R", "CONTROL_R": "CTRL_R",
    "ALT_L": "ALT_L", "ALT_R": "ALT_R",
    "SUPER_L": "SUPER_L", "WIN_L": "SUPER_L",
    "MOD4_L": "SUPER_L", "LOGO_L": "SUPER_L",
    "SUPER_R": "SUPER_R", "WIN_R": "SUPER_R",
    "MOD4_R": "SUPER_R", "LOGO_R": "SUPER_R",
}
_NAMED_BITS = (("SUPER", 64), ("CTRL", 4), ("ALT", 8), ("SHIFT", 1))


def _combo_parts(chord: str) -> tuple[int, str, tuple[str, ...]]:
    parts = [p.strip().upper() for p in chord.split("+") if p.strip()]
    if not parts:
        return 0, "", ()
    mask = 0
    extra: list[str] = []
    for part in parts[:-1]:
        mask |= _MOD_BITS.get(part, 0)
        side = _SIDE_MODS.get(part)
        if side is not None:
            extra.append(side)
    return mask, parts[-1], tuple(sorted(set(extra)))


def _chord_matches(bind: dict, chord: str) -> bool:
    mask, key, _extra = _combo_parts(chord)
    live_key = str(bind.get("key", "")).strip().upper()
    if live_key and live_key != key:
        return False
    live_mask = bind.get("modmask")
    if isinstance(live_mask, (int, float)) and int(live_mask) != mask:
        return False
    return True


def _matches(binds: list[dict], *needles: str, chord: str = "") -> list[dict]:
    out = []
    for bind in binds:
        if not isinstance(bind, dict):
            continue
        if chord and not _chord_matches(bind, chord):
            continue
        blob = (str(bind.get("description", "")) + " "
                + str(bind.get("arg", ""))).lower()
        if any(needle.lower() in blob for needle in needles):
            out.append(bind)
    return out


def _bind_chord(bind: dict) -> str:
    mask = bind.get("modmask")
    try:
        bits = int(mask) if isinstance(mask, (int, float)) else 0
    except (TypeError, ValueError):
        bits = 0
    key = str(bind.get("key", "")).strip().upper()
    mods = [name for name, bit in _NAMED_BITS if bits & bit]
    return " + ".join(mods + ([key] if key else []))


def _composer_binds(binds: list[dict]) -> dict:
    found: dict[str, list[dict]] = {"down": [], "up": [], "fallback": []}
    for bind in binds:
        if not isinstance(bind, dict) or bind.get("submap"):
            continue
        description = str(bind.get("description", "")).lower()
        if not description.startswith("wisp:"):
            continue
        arg = str(bind.get("arg", "")).lower().rstrip()
        if arg.endswith("tap open"):
            found["fallback"].append(bind)
        elif arg.endswith("tap down"):
            found["down"].append(bind)
        elif arg.endswith("tap up"):
            found["up"].append(bind)
    return found


def inventory(cfg: dict | None, binds: list[dict] | None,
              hyprland: bool) -> dict:
    """Return the key catalogue with live registration state."""
    live = binds if isinstance(binds, list) else []
    talk = talk_chord(cfg)
    hold = _matches(live, "push-to-talk (hold)", "wisp-trigger start",
                    chord=talk)
    release = _matches(live, "push-to-talk (release)", "wisp-trigger stop",
                       chord=talk)
    cancel = _matches(live, "cancel listening", "wisp-trigger cancel",
                      chord=cancel_chord(cfg))
    rate = _matches(live, "rate last answer wrong", "label set incorrect",
                    chord=rate_chord(cfg))
    composer_cfg = _section(cfg, "composer")
    composer_on = _string(composer_cfg.get("enabled"), "true").lower() != "false"
    fallback = _chord_setting(composer_cfg, "fallback_chord",
                              "SUPER + ALT + X")
    composer_live = _composer_binds(live)
    double_ready = bool(composer_live["down"] and composer_live["up"])

    def global_state(found: list[dict], complete: bool = False) -> str:
        if not hyprland:
            return "unavailable"
        if complete:
            return "ready"
        if found:
            return "partial"
        return "not_installed"

    if not composer_on:
        composer_state = "disabled"
        composer_keys = "Double-tap Control"
        composer_detail = "Turned off in Settings"
    elif not hyprland:
        composer_state = "unavailable"
        composer_keys = "Double-tap Control"
        composer_detail = "Not verified in this session"
    elif double_ready:
        composer_state = "ready"
        composer_keys = "Double-tap Control"
        composer_detail = "Double-Control binds registered"
    elif composer_live["down"] or composer_live["up"]:
        composer_state = "partial"
        composer_keys = "Double-tap Control"
        composer_detail = ("Only one Double-Control phase is registered; "
                           "restart wispd to repair")
    elif composer_live["fallback"]:
        composer_state = "ready"
        composer_keys = (_bind_chord(composer_live["fallback"][0])
                         or fallback)
        composer_detail = ("Double-Control unavailable; fallback chord "
                           "registered")
    else:
        composer_state = "not_installed"
        composer_keys = "Double-tap Control"
        composer_detail = ("Restart wispd to install; fallback: " + fallback
                           if fallback else "Restart wispd to install")

    actions = [
        {
            "id": "talk",
            "title": "Hold to talk",
            "keys": talk,
            "description": "Hold to record. Release to send your words to Wisp.",
            "state": global_state(hold + release, bool(hold and release)),
            "detail": ("Not verified in this session" if not hyprland else
                       "Hold and release binds registered" if hold and release else
                       "Hold registered; release bind missing" if hold else
                       "Release registered; hold bind missing" if release else
                       "Not registered with Hyprland"),
        },
        {
            "id": "cancel",
            "title": "Cancel or stop",
            "keys": cancel_chord(cfg),
            "description": "Cancel listening. During work, stop Wisp's current turn.",
            "state": global_state(cancel, bool(cancel)),
            "detail": ("Not verified in this session" if not hyprland else
                       "Registered with Hyprland" if cancel else
                       "Not registered with Hyprland"),
        },
        {
            "id": "composer",
            "title": "Type instead of talking",
            "keys": composer_keys,
            "fallback": ("" if composer_state == "ready" and not double_ready
                         and composer_live["fallback"] else fallback),
            "description": "Open the one-line composer. Enter sends; Esc closes.",
            "state": composer_state,
            "detail": composer_detail,
        },
        {
            "id": "escape",
            "title": "Stop while working",
            "keys": "Esc",
            "description": "Cancel the current turn or close a choice prompt.",
            "state": "in_turn",
            "detail": "Active while Wisp is working or asking",
        },
        {
            "id": "choices",
            "title": "Answer a choice",
            "keys": "1–9  /  Enter",
            "description": "Pick a numbered option, or confirm the highlighted one.",
            "state": "in_turn",
            "detail": "Active while Wisp shows options",
        },
        {
            "id": "rate",
            "title": "Flag a wrong answer",
            "keys": rate_chord(cfg),
            "description": "Mark the last answer wrong so Wisp can learn from it.",
            "state": global_state(rate, bool(rate)),
            "detail": ("Not verified in this session" if not hyprland else
                       "Registered with Hyprland" if rate else
                       "Not registered with Hyprland"),
        },
    ]
    return {
        "hotkey": {"mod": _string(_section(cfg, "hotkey").get("mod"), "SUPER"),
                   "key": _string(_section(cfg, "hotkey").get("key"), "D"),
                   "chord": talk.replace(" + ", "+")},
        "hyprland": bool(hyprland),
        "binds": live,
        "actions": actions,
    }
