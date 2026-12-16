"""Early-done and replan watch for act loop v3 (U6, R9, KTD4).

Two guards, both fed by the typed decider (`wisp.decide`) and both
fail-closed:

EarlyDone  `[act] early_done = "true"`. After an acting turn whose frame
           changed, `step_done` runs on a thread beside the next model
           call (the stream never waits for it). At p >= 0.8, and only
           while nothing of the next reply has been dispatched, the turn's
           commands are discarded and the loop runs its ordinary
           verify-before-done. The task ends only if that passes.

ReplanWatch  `[act] replan_watch` (default "true"). Armed only when the
           decider can reach a model: with no key or `[decider] enabled =
           "false"` the offline rules always say "ask", which would drop
           the queue on every screen change. While one reply's commands
           run, poll the frame at the settle interval. A change that is not
           small, more than QUIET_S after the last dispatch, asks
           `needs_replan` on a thread (the loop keeps checking stop while
           it waits). At p >= 0.6 - or when the decider fails, times out or
           answers oddly - the rest of the reply is dropped and the model
           is told. At most MAX_DROPS drops per run; then the watch is off
           for the run. A change inside the post-dispatch window belongs to
           Wisp's own action: it only moves the baseline.

Neither guard can lift a confirm, a hard stop or a name floor. They only
drop commands or hand `done` to the existing checks.
"""
from __future__ import annotations

import threading
import time

from .. import settle

EARLY_DONE_P = 0.8
REPLAN_P = 0.6
QUIET_S = 1.0           # own-action window after the last dispatch
MAX_DROPS = 2           # replan drops per run, then the watch is off
ASK_WAIT_S = 15.0       # real-time ceiling on one needs_replan ask
REPLAN_DIFF = 0.02      # "not small": 4x the settle threshold, a dropdown is 0.08

REPLAN_FEEDBACK = ("The screen changed unexpectedly while your commands "
                   "were running (a popup, a dialog or a new page?), so "
                   "the rest of that reply was dropped. Look at the "
                   "screen and plan again.")
EARLY_SUMMARY = "finished (the screen shows the task is done)"


def _on(cfg, section, key, default="false") -> bool:
    raw = ((cfg or {}).get(section) or {}).get(key, default)
    return str(raw).strip().lower() in ("true", "1", "yes", "on")


def early_done_on(cfg) -> bool:
    return _on(cfg, "act", "early_done")


def replan_watch_on(cfg) -> bool:
    return _on(cfg, "act", "replan_watch", "true")


def replan_armed(cfg, dec) -> bool:
    """The setting is on and the decider can reach a model. A decider
    that only has the offline fallback always says "ask"."""
    if not replan_watch_on(cfg):
        return False
    local_only = getattr(dec, "local_only", None)
    try:
        return not (callable(local_only) and local_only(cfg))
    except Exception:  # noqa: BLE001 - cannot tell: do not arm
        return False


def risk_check_on(cfg) -> bool:
    return _on(cfg, "decider", "risk_check")


def shot_url(shot_fn):
    """A model-ready data URL for the screen now, or None. `shot_fn`
    returns the screenshot tool's result string."""
    try:
        res = str(shot_fn() or "")
        if not res.startswith("SHOT "):
            return None
        import pathlib
        from ..tools.system import model_image
        return model_image(pathlib.Path(res[5:].strip()))
    except Exception:  # noqa: BLE001 - no image, table only
        return None


def _p(verdict):
    """The probability of a verdict, or None when it is not a clean one."""
    p = getattr(verdict, "p", None)
    if isinstance(p, bool) or not isinstance(p, (int, float)) or p != p:
        return None
    return float(p)


class EarlyDone:
    """`step_done` on a thread. `base` is the frame the question was
    asked about; `hit()` never blocks."""

    def __init__(self, ask, base):
        self.base = base
        self._box: dict = {}
        self._t = threading.Thread(target=self._run, args=(ask,),
                                   daemon=True, name="early-done")

    def start(self):
        self._t.start()
        return self

    def _run(self, ask):
        try:
            self._box["v"] = ask()
        except BaseException:  # noqa: BLE001 - a failure is "not done"
            self._box["v"] = None

    def hit(self) -> bool:
        v = self._box.get("v")
        p = _p(v)
        return v is not None and bool(getattr(v, "ok", False)) \
            and p is not None and p >= EARLY_DONE_P

    def unchanged(self, fresh) -> bool:
        """True when `fresh` is still the frame that was judged. An
        unreadable frame cannot confirm it."""
        if self.base is None or fresh is None:
            return False
        return settle.frame_diff(self.base, fresh) < settle.SETTLE_DIFF


class ReplanWatch:
    """One reply's watch. `ask(frame)` returns a decider verdict;
    `dispatched()` is called after each action and its own settle wait;
    `poll()` is True when the rest of the reply must be dropped.
    `drops` is a dict shared across the run's replies (`{"n": 0}`); at
    MAX_DROPS the watch stays off. `armed=False` makes it silent.
    `stopped()` is checked while an ask is in flight."""

    def __init__(self, frame, ask, clock, *, quiet_s: float = QUIET_S,
                 diff: float = REPLAN_DIFF,
                 poll_s: float = settle.SETTLE_POLL_S,
                 stopped=None, drops=None, armed: bool = True):
        self.frame, self.ask, self.clock = frame, ask, clock
        self.quiet_s, self.diff, self.poll_s = quiet_s, diff, poll_s
        self.stopped = stopped or (lambda: False)
        self.drops = drops if drops is not None else {"n": 0}
        self.armed = armed
        self.base = None
        self.last = 0.0
        self._due = 0.0

    def _off(self) -> bool:
        return not self.armed or self.drops.get("n", 0) >= MAX_DROPS

    def dispatched(self):
        if self._off():
            self.base = None
            return
        self.last = self.clock()
        self.base = self.frame()
        self._due = self.last + self.poll_s

    def disarm(self):
        self.base = None

    def _ask(self, cur):
        """The verdict, or the string "stop" when stop/cancel arrived
        while waiting. An exception or a hung ask is a failure."""
        box: dict = {}

        def run():
            try:
                box["v"] = self.ask(cur)
            except BaseException as e:  # noqa: BLE001
                box["e"] = e

        t = threading.Thread(target=run, daemon=True, name="replan-ask")
        t.start()
        end = time.monotonic() + ASK_WAIT_S
        while t.is_alive():
            if self.stopped():
                return "stop"
            if time.monotonic() >= end:
                raise TimeoutError("replan ask hung")
            t.join(0.02)
        if "e" in box:
            raise box["e"]
        return box.get("v")

    def poll(self) -> bool:
        if self._off():
            self.base = None
        if self.base is None:
            return False
        now = self.clock()
        if now < self._due:
            return False
        self._due = now + self.poll_s
        cur = self.frame()
        if cur is None:
            return False
        if now - self.last <= self.quiet_s:
            self.base = cur        # still the action's own reaction
            return False
        if settle.frame_diff(self.base, cur) < self.diff:
            return False
        try:
            got = self._ask(cur)
        except Exception:  # noqa: BLE001 - fail closed
            return self._drop()
        if got == "stop":
            return False          # the loop sees the stop and unwinds
        p = _p(got)
        if p is None or p >= REPLAN_P:
            return self._drop()
        self.base = cur            # judged harmless: new baseline
        return False

    def _drop(self) -> bool:
        self.drops["n"] = self.drops.get("n", 0) + 1
        return True
