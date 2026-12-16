"""Instant command grammar: a fully consumed single-step request runs with
no model call (R16).

The grammar is anchored to the whole utterance. Filler words ("please",
"can you", "uh") are stripped first; any token left over means the request
is compound or unclear, and `match` returns None so the model decides.

A match is only a (tool, arg) pair. It never runs anything: the execute
stage sends it through `policy.gate` and `tools.run`, the same path as a
model-chosen action, so the name floor, hard stops and click-contract
refusals all still apply. `[brain] fast_path = "false"` turns it off
(checked by the caller, `stage_route.fast_route`).
"""
import re
import threading
from dataclasses import dataclass

# One scroll "notch" in the units `tools.scroll` takes (it defaults to 720).
NOTCH_PX = 240
MAX_SCROLL = 50

_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
              "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}

# Filler stripped from the front, repeatedly, then from the back.
_LEAD = ("wisp", "hey wisp", "hey", "okay", "ok", "so", "uh", "um", "uhh",
         "umm", "er", "well", "please", "can you", "could you",
         "would you", "will you", "can you please", "could you please",
         "i want you to", "i need you to", "go ahead and", "just", "now",
         "kindly")
_TRAIL = ("please", "for me", "now", "thanks", "thank you", "right now",
          "uh", "um")

_BROWSER_CLASSES = frozenset({
    "chromium-browser", "chromium", "browseros", "google-chrome",
    "firefox", "brave", "brave-browser",
})

_MODS = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt",
         "super": "super", "meta": "super", "cmd": "super",
         "command": "super"}
_NAMED_KEYS = {"enter": "enter", "return": "enter", "escape": "esc",
               "esc": "esc", "tab": "tab", "space": "space",
               "backspace": "backspace", "delete": "delete",
               "home": "home", "end": "end", "up": "up", "down": "down",
               "left": "left", "right": "right", "pageup": "pageup",
               "pagedown": "pagedown", "equals": "equal",
               "minus": "minus", "plus": "equal",
               **{f"f{i}": f"f{i}" for i in range(1, 13)}}

_URL = re.compile(r"^(?:https?://)?(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+"
                  r"[a-z]{2,}(?:/\S*)?$")


@dataclass(frozen=True)
class Instant:
    """One matched instant action: the tool and arg to dispatch."""
    tool: str
    arg: str
    rule: str
    browser: bool = False        # only valid while a browser is focused


_last: Instant | None = None
_lock = threading.Lock()


def remember(action: Instant | dict | None) -> None:
    """Record the last instant action that actually ran, for "again"."""
    global _last
    if isinstance(action, dict):
        action = Instant(str(action.get("tool", "")),
                         str(action.get("arg", "")),
                         str(action.get("rule", "instant")),
                         bool(action.get("browser", False)))
    with _lock:
        _last = action if isinstance(action, Instant) and action.tool \
            else None


def last() -> Instant | None:
    with _lock:
        return _last


def forget() -> None:
    remember(None)


def normalize(text: str) -> str:
    """Lower-case, punctuation to spaces, filler words removed from both
    ends. Commas and periods inside the text become spaces too, so
    "scroll down, next tab" keeps its second command as leftover words."""
    t = str(text or "").lower()
    t = t.replace("+", " + ")
    t = re.sub(r"[^a-z0-9+:/.\-\s]", " ", t)
    t = re.sub(r"(?<![a-z0-9])\.|\.(?![a-z0-9])", " ", t)   # sentence dots
    t = re.sub(r"\s+", " ", t).strip()
    changed = True
    while changed and t:
        changed = False
        for f in sorted(_LEAD, key=len, reverse=True):
            if t == f:
                return ""
            if t.startswith(f + " "):
                t = t[len(f) + 1:].lstrip()
                changed = True
                break
        for f in sorted(_TRAIL, key=len, reverse=True):
            if t.endswith(" " + f):
                t = t[:-len(f) - 1].rstrip()
                changed = True
                break
    return t


def _count(tok: str | None) -> int | None:
    if tok is None:
        return 1
    n = _NUM_WORDS.get(tok)
    if n is None and tok.isdigit():
        n = int(tok)
    if n is None or not 1 <= n <= MAX_SCROLL:
        return None
    return n


_N = r"(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten)"
_SCROLL = re.compile(
    rf"^scroll (up|down)(?: {_N}(?: times| notches| clicks| lines)?)?$")
_PAGE = re.compile(r"^(?:page (up|down)|(?:go )?(page ?up|page ?down))$")
_NEXT_TAB = re.compile(
    r"^(?:(?:go|switch|move) to )?(?:the )?next tab$|^tab right$")
_PREV_TAB = re.compile(
    r"^(?:(?:go|switch|move) to )?(?:the )?(?:previous|prev|last) tab$"
    r"|^tab left$")
_ZOOM = re.compile(r"^zoom (in|out)$")
_BACK = re.compile(r"^(?:go )?back(?: a page)?$|^navigate back$")
_FORWARD = re.compile(r"^(?:go )?forward(?: a page)?$|^navigate forward$")
_RELOAD = re.compile(r"^(?:reload|refresh)(?: the| this)?(?: page| tab)?$")
_NEW_TAB = re.compile(r"^(?:open |make |create )?(?:a )?new tab$")
_OPEN = re.compile(r"^(?:open|launch|start)(?: up)? (.+)$")
_PRESS = re.compile(r"^(?:press|hit|push|send)(?: the)? (.+)$")
_AGAIN = re.compile(
    r"^(?:(?:do|say|run) (?:it|that) )?again$|^repeat(?: that| it)?$"
    r"|^(?:do|run) (?:it|that) (?:again|once more)$"
    r"|^once more$|^one more time$|^(?:do )?(?:it|that) again$")


def _chord(rest: str) -> str | None:
    """'control shift t' or 'ctrl + shift + t' -> 'ctrl+shift+t'; None
    when any token is not a known modifier or key."""
    toks = [t for t in rest.replace("+", " ").split()
            if t not in ("plus", "and", "key", "button")]
    if not toks or len(toks) > 4:
        return None
    *mods, key = toks
    if any(m not in _MODS for m in mods):
        return None
    if key in _NAMED_KEYS:
        key = _NAMED_KEYS[key]
    elif key in _MODS or not re.fullmatch(r"[a-z0-9]", key):
        return None
    out = [_MODS[m] for m in mods]
    if len(set(out)) != len(out):
        return None
    return "+".join(out + [key])


def _focus_class(focus_class) -> str:
    if callable(focus_class):
        focus_class = focus_class()
    if focus_class is None:
        try:
            from . import platform
            focus_class = (platform.active_window() or {}).get("class")
        except Exception:   # noqa: BLE001 - no window info: not a browser
            focus_class = ""
    return str(focus_class or "").strip().lower()


def _browser_ok(a: Instant, focus_class) -> bool:
    return not a.browser or _focus_class(focus_class) in _BROWSER_CLASSES


def match(text: str, apps: dict | None = None, focus_class=None
          ) -> Instant | None:
    """The instant action for a request the grammar fully consumes, else
    None. `focus_class` is the focused window class (str, callable, or
    None to look it up when a browser-only command needs it)."""
    t = normalize(text)
    if not t:
        return None
    a = _match(t, apps)
    if a is None:
        return None
    if a.rule == "again":
        prev = last()
        if prev is None:
            return None
        a = prev
    return a if _browser_ok(a, focus_class) else None


def _match(t: str, apps: dict | None) -> Instant | None:
    if _AGAIN.match(t):
        return Instant("", "", "again")
    m = _SCROLL.match(t)
    if m:
        n = _count(m.group(2))
        if n is None:
            return None
        arg = m.group(1) if m.group(2) is None \
            else f"{m.group(1)} {n * NOTCH_PX}"
        return Instant("scroll", arg, "scroll")
    m = _PAGE.match(t)
    if m:
        d = (m.group(1) or m.group(2)).replace(" ", "")
        return Instant("key", "pageup" if d.endswith("up") else "pagedown",
                       "page")
    if _NEXT_TAB.match(t):
        return Instant("key", "ctrl+pagedown", "next_tab", True)
    if _PREV_TAB.match(t):
        return Instant("key", "ctrl+pageup", "previous_tab", True)
    m = _ZOOM.match(t)
    if m:
        return Instant("key", "ctrl+equal" if m.group(1) == "in"
                       else "ctrl+minus", "zoom")
    if _BACK.match(t):
        return Instant("key", "alt+left", "back", True)
    if _FORWARD.match(t):
        return Instant("key", "alt+right", "forward", True)
    if _RELOAD.match(t):
        return Instant("key", "ctrl+r", "reload", True)
    if _NEW_TAB.match(t):
        return Instant("key", "ctrl+t", "new_tab", True)
    m = _PRESS.match(t)
    if m:
        chord = _chord(m.group(1))
        return Instant("key", chord, "chord") if chord else None
    m = _OPEN.match(t)
    if m:
        return _open(m.group(1), apps)
    return None


def _open(target: str, apps: dict | None) -> Instant | None:
    target = re.sub(r"^(?:the |my )", "", target.strip())
    target = re.sub(r" app$", "", target)
    if _URL.match(target):
        return Instant("launch", target, "open_url")
    if apps and target in {str(k).lower() for k in apps}:
        return Instant("launch", target, "open_app")
    return None
