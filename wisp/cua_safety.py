"""CUA safety layer (W9): the gate every injected pointer/keyboard call
passes through between the act loop and the pointer registry.

Policy order (first match wins), evaluated per call by `Guard.run`:

  1. cancel     turn cancelled / interrupted        -> raises Cancelled
  2. kill       `[cua] kill_switch` or the kill file -> REFUSED
  3. deny       built-in + `[cua] deny` app/title    -> REFUSED
  4. allow      `[cua] allow` set, app not on it     -> REFUSED (fail closed)
  5. rate       per-window rolling 60 s cap, then per-turn cap -> REFUSED
  6. dry run    `[cua] dry_run` -> "DRYRUN ..." (nothing is invoked)
  7. dispatch   the caller's runner, exactly once; a failed click is
                never retried here (W1 rule); cancel is re-checked after

Confirmation tiers stay in act._gate (confirm-once per (tool, app));
`effective_tier` is the only mapping: `[cua] confirm = "always"` promotes
the interactive input tools to the mutating tier.

Audit: one JSON line per call in `$XDG_STATE_HOME/wisp/cua.jsonl`. Typed
text is never written: only its length and a salted hash (per-process
salt, so repeats correlate within a run but cannot be dictionary-
reversed). Click targets that are not coordinates (names) are never
written either. Audit failures never break an action.

U5: every record also carries `delivery` — the channel the call used
("background" | "pointer" | "guide"), stamped by the tool/dispatch
layer or `delivery.planned` for calls refused before a backend ran.
`Guard.last_delivery` exposes the same value to the act loop after
each `run` (guarded or not) for step/stream recording.
"""
import collections
import hashlib
import json
import os
import pathlib
import re
import threading
import time

from . import cancel, config
from . import delivery as _delivery

# input tools this layer gates. move is gated (kill/deny/dry-run) but not
# counted: it is idempotent and never changes state.
POINTER = ("click", "move", "scroll", "press_el", "focus_el")
KEYBOARD = ("type_text", "key", "type_el")
GUARDED = POINTER + KEYBOARD
COUNTED = ("click", "scroll", "type_text", "key", "press_el", "type_el",
           "focus_el")

WINDOW_S = 60.0
DEFAULT_MAX_PER_MIN = 30
DEFAULT_MAX_PER_TURN = 12

# substring match on the focused window class, lowercase
BUILTIN_DENY_APPS = (
    "1password", "bitwarden", "keepassxc", "keepass", "enpass", "lastpass",
    "seahorse", "gnome-keyring", "pinentry", "polkit", "policykit",
    "hyprpolkitagent", "omaseal", "kwalletmanager", "gcr-prompter")
# Financial / billing surfaces (Stripe, banking, brokerages) where reading,
# explaining, pointing, scrolling, and switching tabs are allowed, but
# mutating actions (click, type_text, key, fill) promote from T1 to T2
# (user confirmation required).
BUILTIN_SENSITIVE_SURFACES = (
    "stripe", "billing", "checkout", "plaid", "mercury", "brex",
    "robinhood", "coinbase")
SENSITIVE_SECRET_RE = re.compile(
    r"\b(?:sk_live_[A-Za-z0-9]{10,}|rk_live_[A-Za-z0-9]{10,}|whsec_[A-Za-z0-9]{10,})\b")
TERMINALS = ("ghostty", "kitty", "alacritty", "foot", "wezterm", "konsole",
             "gnome-terminal", "xterm", "terminator", "tilix", "st-256color")
_NAMED_KEYS = {"enter", "return", "tab", "esc", "escape", "space", "up",
               "down", "left", "right", "home", "end", "pageup", "pagedown",
               "backspace", "delete", "insert",
               *(f"f{i}" for i in range(1, 13))}
_XY = re.compile(r"^\s*(-?\d+)\s*,\s*(-?\d+)")
_VERB = re.compile(r"^[A-Za-z][A-Za-z_-]{0,15}")
_SALT = os.urandom(8)


def _truthy(v, default=False) -> bool:
    if v is None or v == "":
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _num(v, default: int) -> int:
    try:
        return max(0, int(float(v)))
    except (TypeError, ValueError):
        return default


def _csv(v) -> list:
    return [s.strip().lower() for s in str(v or "").split(",") if s.strip()]


def settings(cfg: dict | None) -> dict:
    c = (cfg or {}).get("cua", {}) or {}
    return {
        "safety": _truthy(c.get("safety"), True),
        "allow": _csv(c.get("allow")),
        "deny": _csv(c.get("deny")),
        "deny_titles": _csv(c.get("deny_titles")),
        "deny_builtin": _truthy(c.get("deny_builtin"), True),
        "sensitive": _csv(c.get("sensitive")),
        "sensitive_builtin": _truthy(c.get("sensitive_builtin"), True),
        "per_min": _num(c.get("max_clicks_per_min"), DEFAULT_MAX_PER_MIN),
        "per_turn": _num(c.get("max_per_turn"), DEFAULT_MAX_PER_TURN),
        "dry_run": _truthy(c.get("dry_run")),
        "kill": _truthy(c.get("kill_switch")),
        "audit": _truthy(c.get("audit"), True),
        "confirm": str(c.get("confirm", "tier")).strip().lower(),
    }


def sensitive_surface(cfg: dict | None = None, state=None,
                      window: dict | None = None) -> str:
    """Return the matched sensitive token, 'unknown' if live identity
    cannot be established, or '' for a known non-sensitive surface.
    Never authorize a mutation from the turn-start state.focus snapshot.
    Sensitive surfaces allow observation and navigation (T0, scroll, move)
    while promoting mutating pointer/keyboard actions (click, type_text,
    key, fill) from T1 to T2 confirmation."""
    s = settings(cfg)
    if not s["safety"]:
        return ""
    tokens = list(s["sensitive"])
    if s["sensitive_builtin"]:
        tokens += list(BUILTIN_SENSITIVE_SURFACES)
    if not tokens:
        return ""
    if window is None:
        # state.focus is a turn-start snapshot, not the current surface.
        window = _live_window()
    if not (window.get("app") or window.get("class")) or not window.get("title"):
        return "unknown"
    hay = f"{window.get('app') or window.get('class') or ''} {window.get('title') or ''}".lower()
    for tok in tokens:
        if tok and re.search(rf"\b{re.escape(tok)}\b", hay):
            return tok
    return ""


def effective_tier(name: str, cfg: dict | None) -> str:
    """Confirm tier for a tool: the registry tier, except that
    `[cua] confirm = "always"` promotes interactive input tools to
    mutating (so act._gate asks once per (tool, app))."""
    from . import tools
    tier = tools.risk_of(name)
    if tier == "interactive" and name in GUARDED \
            and settings(cfg)["confirm"] == "always":
        return "mutating"
    return tier


def audit_default_path() -> pathlib.Path:
    base = os.environ.get("XDG_STATE_HOME") \
        or str(pathlib.Path.home() / ".local" / "state")
    return pathlib.Path(base) / "wisp" / "cua.jsonl"


def audit_event(tool: str, app: str, cfg: dict | None = None, *,
                turn: str = "", path=None, **extra) -> None:
    """One audit line for a change that is not a guarded call (a spoken
    setting). Same file and shape as the guarded calls, so the Panel and
    `wispd cua log --audit` list it; honours `[cua] audit`."""
    if not settings(cfg)["audit"]:
        return
    rec = {"ts": round(time.time(), 3), "turn": turn, "tool": tool,
           "app": app, "decision": "allow", "dry_run": False,
           "result": "OK", "ms": 0, **extra}
    p = pathlib.Path(path) if path else audit_default_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")
    except OSError:
        pass


def killed(cfg: dict | None = None, path=None) -> bool:
    """True while the kill switch is armed (config or the kill file)."""
    p = pathlib.Path(path) if path else kill_default_path()
    return settings(cfg)["kill"] or p.exists()


# -- fields wisp never fills (B14) -----------------------------------------
# A browser field holding a password, a one-time code or a card number is
# read (its label shows) but never filled, whatever the model asks for.
# browser-extension/src/fieldrule.ts carries the same rule for the page side;
# a test in each language runs both over tests/fixtures/sensitive_fields.json
# so they cannot drift.
SENSITIVE_TYPES = ("password",)
SENSITIVE_AUTOCOMPLETE = re.compile(
    r"(?:^|\s)(?:one-time-code|current-password|new-password|cc-[a-z-]+)"
    r"(?:\s|$)", re.I)
SENSITIVE_HINT = re.compile(
    r"(?:pass(?:word|code|phrase)|\bpin\b|one[\s_-]?time|\botp\b|\b2fa\b|"
    r"\bmfa\b|verification[\s_-]?code|security[\s_-]?code|auth(?:entication)?"
    r"[\s_-]?code|\bcvv\b|\bcvc\b|card[\s_-]?(?:number|no)|credit[\s_-]?card|"
    r"\bcc[\s_-]?num)", re.I)


def sensitive_field(f: dict) -> bool:
    """True for a form field that must never be filled: type=password,
    an autocomplete token for a password, one-time code or card, or a
    name, id, label or placeholder that says so."""
    f = f or {}
    if str(f.get("type", "")).strip().lower() in SENSITIVE_TYPES:
        return True
    if SENSITIVE_AUTOCOMPLETE.search(str(f.get("autocomplete", ""))):
        return True
    hint = " ".join(str(f.get(k, "")) for k in
                    ("name", "id", "label", "placeholder", "ariaLabel"))
    return bool(SENSITIVE_HINT.search(hint))


def kill_default_path() -> pathlib.Path:
    return pathlib.Path(config.RUN_DIR) / "cua.kill"


def kill(path=None) -> None:
    """Arm the kill switch (all guarded calls refused until resume)."""
    p = pathlib.Path(path) if path else kill_default_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("")


def resume(path=None) -> None:
    p = pathlib.Path(path) if path else kill_default_path()
    p.unlink(missing_ok=True)


class Limiter:
    """Rolling-window call counter per key; clock injectable."""

    def __init__(self, clock=time.monotonic, window_s: float = WINDOW_S):
        self.clock, self.window_s = clock, window_s
        self._hits = collections.defaultdict(collections.deque)
        self._lock = threading.Lock()

    def _prune(self, key) -> collections.deque:
        q = self._hits[key]
        cutoff = self.clock() - self.window_s
        while q and q[0] <= cutoff:
            q.popleft()
        return q

    def count(self, key) -> int:
        with self._lock:
            return len(self._prune(key))

    def record(self, key) -> None:
        with self._lock:
            self._prune(key).append(self.clock())


_LIMITER = Limiter()


def _match(app: str, title: str, s: dict) -> str:
    """Deny reason or '' — the class/title policy Guard._denied applies
    to the focused window, shared with deny_match so the same rules can
    be asked of ANY compositor client (R9 capture suppression)."""
    names = list(s["deny"])
    if s["deny_builtin"]:
        names += BUILTIN_DENY_APPS
    hay = app.lower()
    for n in names:
        if n and n in hay:
            return f"app {app or '?'} is denied"
    if s["deny_builtin"] and any(t in hay for t in TERMINALS) \
            and "sudo" in (title or "").lower():
        return "terminal running sudo is denied"
    low = (title or "").lower()
    for t in s["deny_titles"]:
        if t and t in low:
            return f"window title matches {t!r}"
    return ""


def deny_match(app: str, title: str = "", cfg: dict | None = None,
               s: dict | None = None) -> bool:
    """Is `app`/`title` on the deny list? — Guard's policy evaluated
    for any window, not just the focused one. verify's suppression
    check runs it over every mapped client on a visible workspace;
    `s` is a precomputed settings() for that per-client loop."""
    return bool(_match((app or "").lower(), title or "",
                       s or settings(cfg)))


def _live_window(state=None) -> dict:
    try:
        from . import platform
        w = platform.active_window() or {}
    except Exception:
        w = {}
    app = (w.get("class") or w.get("app") or "").lower()
    title = w.get("title") or ""
    if not app and state is not None:
        f = getattr(state, "focus", None)
        if isinstance(f, dict):
            app = (f.get("app") or "").lower()
            title = title or f.get("title", "")
    return {"app": app, "title": title}



def capture_blocked(cfg: dict | None = None, window: dict | None = None) -> str:
    """Why a screenshot must not be taken right now, or ''. The focused
    window is checked against the same deny policy that gates input (the
    password managers, keyring prompts and a terminal running sudo, plus
    `[cua] deny`), so a secret on screen never rides into a model
    payload. Off with `[cua] safety = false`."""
    s = settings(cfg if cfg is not None else config.load_config())
    if not s["safety"]:
        return ""
    w = window if window is not None else _live_window()
    return _match((w.get("app") or "").lower(), w.get("title") or "", s)


class Guard:
    """One per act-loop run: holds the per-turn count; the rolling
    per-window counts live in the (shared) limiter."""

    def __init__(self, cfg: dict | None, state=None, window=None,
                 interrupted=None, clock=time.monotonic, limiter=None,
                 audit_path=None, kill_path=None, turn: str | None = None):
        self.s = settings(cfg)
        self.cfg = cfg or {}
        self.pointer_mode = (self.cfg.get("pointer", {}) or {}).get(
            "mode", "guide")
        self.state = state
        self._window = window or (lambda: _live_window(state))
        self.interrupted = interrupted
        self.clock = clock
        self.limiter = limiter or _LIMITER
        self.audit_path = pathlib.Path(audit_path) if audit_path \
            else audit_default_path()
        self.kill_path = pathlib.Path(kill_path) if kill_path \
            else kill_default_path()
        self.turn = turn or _turn_id()
        self.turn_count = 0
        self.last_delivery = ""

    # -- scope ---------------------------------------------------------
    def applies(self, name: str) -> bool:
        if not self.s["safety"] or name not in GUARDED:
            return False
        if name in POINTER and self.pointer_mode not in ("drive", "auto"):
            return False   # guide mode only moves the ghost cursor
        if name in ("click", "move") and self.pointer_mode == "auto" \
                and not self.cfg.get("screen", {}).get("dom_page", ""):
            # Match tools.system._pointer's real delivery decision. Missing
            # native injection is NOT enough: Cua may still deliver the input.
            from . import delivery
            if delivery.resolve_backend(self.cfg, name) is None:
                return False  # actual auto fallback is guidance, not input
        return True

    # -- policy --------------------------------------------------------
    def _killed(self) -> bool:
        return self.s["kill"] or self.kill_path.exists()

    def _denied(self, app: str, title: str) -> str:
        return _match(app, title, self.s)

    def check(self, name: str, app: str, title: str) -> str:
        """Refusal reason, or '' when allowed (rate counted separately
        so a refused call never consumes budget)."""
        if self._killed():
            return "cua kill switch is on"
        why = self._denied(app, title)
        if why:
            return why
        if self.s["allow"] and not any(a in app for a in self.s["allow"]
                                       if a):
            return f"app {app or '?'} is not on the cua allow list"
        if name in COUNTED:
            if self.s["per_min"] and \
                    self.limiter.count(app or "?") >= self.s["per_min"]:
                return (f"rate limit: {self.s['per_min']} input calls "
                        f"per minute in {app or 'this window'}")
            if self.s["per_turn"] and self.turn_count >= self.s["per_turn"]:
                return f"rate limit: {self.s['per_turn']} input calls per turn"
        return ""

    def preflight(self, name: str) -> str:
        """Refusal reason for `name` against the live window, or ''.
        Side-effect free (no audit, no rate count): lets a caller skip
        work that ships pixels to a model (grounding) when `run` would
        refuse anyway."""
        if not self.applies(name):
            return ""
        w = self._window() or {}
        return self.check(name, (w.get("app") or "").lower(),
                          w.get("title") or "")

    # -- the single entry point ----------------------------------------
    def run(self, name: str, arg: str, runner) -> str:
        _delivery.clear()
        self.last_delivery = ""
        if not self.applies(name):
            try:
                return runner()
            finally:
                self.last_delivery = self._delivered(name)
        self._stopped()
        w = self._window() or {}
        app, title = (w.get("app") or "").lower(), w.get("title") or ""
        t0 = time.monotonic()
        why = self.check(name, app, title)
        if why:
            self.last_delivery = _delivery.planned(name, self.cfg)
            self._audit(name, arg, app, "deny", f"REFUSED ({why})", t0,
                        self.last_delivery)
            return f"REFUSED ({why})"
        if name in COUNTED:
            self.limiter.record(app or "?")
            self.turn_count += 1
        if self.s["dry_run"]:
            msg = f"DRYRUN would {name} {_describe(name, arg)}"
            self.last_delivery = _delivery.planned(name, self.cfg)
            self._audit(name, arg, app, "dry_run", msg, t0,
                        self.last_delivery)
            return msg
        try:
            result = runner()
        except cancel.Cancelled:
            self._audit(name, arg, app, "cancelled", "CANCELLED", t0,
                        self._delivered(name))
            raise
        self.last_delivery = self._delivered(name)
        self._audit(name, arg, app, "allow", result, t0,
                    self.last_delivery)
        self._stopped()   # a stop that landed mid-call ends the turn now
        return result

    def _delivered(self, name: str) -> str:
        """The delivery the dispatch actually used (its stamp), else
        the mode it would have used — for refusals that never reached
        a backend."""
        return _delivery.last() or _delivery.planned(name, self.cfg)

    def _stopped(self) -> None:
        cancel.check()
        if self.interrupted and self.interrupted():
            raise cancel.Cancelled()

    # -- audit ---------------------------------------------------------
    def _audit(self, name, arg, app, decision, result, t0,
               delivery="") -> None:
        if not self.s["audit"]:
            return
        rec = {"ts": round(time.time(), 3), "turn": self.turn, "tool": name,
               "app": app, "decision": decision,
               "dry_run": self.s["dry_run"],
               "result": _verb(result),
               "ms": int((time.monotonic() - t0) * 1000)}
        if delivery:
            rec["delivery"] = delivery
        arg = arg or ""
        m = _XY.match(arg)
        if name in ("click", "move", "scroll") and m:
            rec["x"], rec["y"] = int(m.group(1)), int(m.group(2))
        elif name == "key" and ("+" in arg or arg.lower() in _NAMED_KEYS):
            rec["key"] = arg.lower()[:32]
        elif name in KEYBOARD or (name in POINTER and arg and not m):
            rec["len"] = len(arg)
            if name in KEYBOARD:
                rec["sha"] = hashlib.sha256(
                    _SALT + arg.encode("utf-8", "replace")).hexdigest()[:12]
        try:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.audit_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, separators=(",", ":")) + "\n")
        except OSError:
            pass


def _verb(result) -> str:
    m = _VERB.match(str(result or ""))
    return m.group(0).upper() if m else "?"


def _describe(name: str, arg: str) -> str:
    m = _XY.match(arg or "")
    if name in POINTER and m:
        return f"at {m.group(1)},{m.group(2)}"
    if name in KEYBOARD:
        return f"({len(arg or '')} chars)"
    return ""


def _turn_id() -> str:
    try:
        from . import trace
        t = trace.current()
        if t:
            return str(t)
    except Exception:
        pass
    return f"act-{int(time.time())}"
