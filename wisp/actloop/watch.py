"""Early-done and replan watch for act loop v3 (U6, R9, KTD4).

Two guards, both fed by the typed decider (`wisp.decide`) and both
fail-closed:

EarlyDone  `[act] early_done = "true"`. After an acting turn whose frame
           changed, `step_done` runs on a thread beside the next model
           call (the stream never waits for it). At p >= 0.8, and only
           while nothing of the next reply has been dispatched, the turn's
           commands are discarded and the loop runs its ordinary
           verify-before-done. The task ends only if that passes.

ReplanWatch  While one reply's commands run, poll the frame at the settle
           interval. A change that is not small, more than QUIET_S after
           the last dispatch, asks `needs_replan`. At p >= 0.6 - or when
           the decider fails, times out or answers oddly - the rest of the
           reply is dropped and the model is told. A change inside the
           post-dispatch window belongs to Wisp's own action: it only
           moves the baseline.

Neither guard can lift a confirm, a hard stop or a name floor. They only
drop commands or hand `done` to the existing checks.
"""
from __future__ import annotations

import threading

from .. import settle

EARLY_DONE_P = 0.8
REPLAN_P = 0.6
QUIET_S = 1.0           # own-action window after the last dispatch
REPLAN_DIFF = 0.02      # "not small": 4x the settle threshold, a dropdown is 0.08

REPLAN_FEEDBACK = ("The screen changed unexpectedly while your commands "
                   "were running (a popup, a dialog or a new page?), so "
                   "the rest of that reply was dropped. Look at the "
                   "screen and plan again.")
EARLY_SUMMARY = "finished (the screen shows the task is done)"


def _on(cfg, section, key) -> bool:
    raw = ((cfg or {}).get(section) or {}).get(key, "false")
    return str(raw).strip().lower() in ("true", "1", "yes", "on")


def early_done_on(cfg) -> bool:
    return _on(cfg, "act", "early_done")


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
    `poll()` is True when the rest of the reply must be dropped."""

    def __init__(self, frame, ask, clock, *, quiet_s: float = QUIET_S,
                 diff: float = REPLAN_DIFF,
                 poll_s: float = settle.SETTLE_POLL_S):
        self.frame, self.ask, self.clock = frame, ask, clock
        self.quiet_s, self.diff, self.poll_s = quiet_s, diff, poll_s
        self.base = None
        self.last = 0.0
        self._due = 0.0

    def dispatched(self):
        self.last = self.clock()
        self.base = self.frame()
        self._due = self.last + self.poll_s

    def disarm(self):
        self.base = None

    def poll(self) -> bool:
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
            p = _p(self.ask(cur))
        except Exception:  # noqa: BLE001 - fail closed
            return True
        if p is None or p >= REPLAN_P:
            return True
        self.base = cur            # judged harmless: new baseline
        return False
