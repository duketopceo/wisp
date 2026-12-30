"""Human-readable map of Wisp's global and in-turn keys."""

from __future__ import annotations

from typing import Any


def _section(cfg: dict | None, name: str) -> dict:
    value = (cfg or {}).get(name, {})
    return value if isinstance(value, dict) else {}


def _string(value: Any, fallback: str) -> str:
    text = str(value if value is not None else fallback).strip()
    return text or fallback


def talk_chord(cfg: dict | None) -> str:
    hk = _section(cfg, "hotkey")
    return f"{_string(hk.get('mod'), 'SUPER').upper()} + {_string(hk.get('key'), 'D').upper()}"


def rate_chord(cfg: dict | None) -> str:
    hk = _section(cfg, "hotkey")
    mod = _string(hk.get("mod"), "SUPER").upper()
    key = _string(hk.get("key"), "D").upper()
    extra = "CTRL" if "ALT" in mod else "ALT"
    return f"{mod} + {extra} + {key}"


def _combo_key(combo: str) -> str:
    return " + ".join(part.strip().upper() for part in combo.split("+"))


def cancel_chord(cfg: dict | None) -> str:
    hk = _section(cfg, "hotkey")
    mod = _string(hk.get("mod"), "SUPER").upper()
    key = _string(hk.get("key"), "D").upper()
    cancel = _string(hk.get("cancel_key"), "C").upper()
    extra = "CTRL" if "ALT" in mod else "ALT"
    fallback = _combo_key(_string(
        _section(cfg, "composer").get("fallback_chord"),
        "SUPER + ALT + X"))
    rate = _combo_key(f"{mod} + {extra} + {key}")

    def usable(candidate: str) -> bool:
        chord = _combo_key(f"{mod} + {extra} + {candidate}")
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
             "ALT": 8, "MOD2": 16, "MOD3": 32, "SUPER": 64,
             "WIN": 64, "MOD4": 64, "MOD5": 128}


def _combo_parts(chord: str) -> tuple[int, str]:
    parts = [p.strip().upper() for p in chord.split("+") if p.strip()]
    if not parts:
        return 0, ""
    mask = 0
    for part in parts[:-1]:
        mask |= _MOD_BITS.get(part, 0)
    return mask, parts[-1]


def _chord_matches(bind: dict, chord: str) -> bool:
    mask, key = _combo_parts(chord)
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


def _composer_installed(binds: list[dict]) -> bool:
    for bind in binds:
        if not isinstance(bind, dict) or bind.get("submap"):
            continue
        description = str(bind.get("description", "")).lower()
        arg = str(bind.get("arg", "")).lower()
        if description.startswith("wisp:") and "tap" in arg:
            return True
    return False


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
    fallback = _string(composer_cfg.get("fallback_chord"), "SUPER + ALT + X")
    composer_live = _composer_installed(live)

    def global_state(found: list[dict], complete: bool = False) -> str:
        if not hyprland:
            return "unavailable"
        if complete:
            return "ready"
        if found:
            return "partial"
        return "not_installed"

    actions = [
        {
            "id": "talk",
            "title": "Hold to talk",
            "keys": talk,
            "description": "Hold to record. Release to send your words to Wisp.",
            "state": global_state(hold, bool(hold and release)),
            "detail": ("Hold and release binds registered" if hold and release else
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
            "detail": ("Registered with Hyprland" if cancel else
                       "Not registered with Hyprland"),
        },
        {
            "id": "composer",
            "title": "Type instead of talking",
            "keys": "Double-tap Control",
            "fallback": fallback,
            "description": "Open the one-line composer. Enter sends; Esc closes.",
            "state": ("disabled" if not composer_on else
                      "ready" if composer_live else
                      "unavailable" if not hyprland else "not_installed"),
            "detail": ("Turned off in Settings" if not composer_on else
                       "Double-Control binds registered" if composer_live else
                       "Restart wispd to install; fallback: " + fallback),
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
            "detail": ("Registered with Hyprland" if rate else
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
