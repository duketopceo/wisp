from __future__ import annotations

import dataclasses

from . import settle
from . import step_kinds

                                                                           
PLAN_STEPS = 3

                                                                      
DEFAULT_TURN_BUDGET = 6
MAX_TURN_BUDGET = 20

                                                      
DONE, CONFIRMED, SKIPPED = "done", "confirmed", "skipped"
OUTCOME_TEXT = {
    DONE: "the screen showed the user did it",
    CONFIRMED: "the user said they did it",
    SKIPPED: "the user said they were stuck and moved on",
}


def turn_budget(cfg: dict) -> int:
    raw = (cfg.get("teach") or {}).get("turn_budget")\
        if isinstance(cfg, dict) else None
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_TURN_BUDGET
    return max(0, min(MAX_TURN_BUDGET, n))


def _key(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def opener_key(step) -> str:
    if getattr(step, "kind", "click") not in (step_kinds.CLICK,
                                              step_kinds.HOVER):
        return ""
    return _key(getattr(step, "label", ""))


@dataclasses.dataclass
class Session:

    budget: int
    pointed: list = dataclasses.field(default_factory=list)                 
    prev_kind: str = ""
    prev_outcome: str = ""

    def note_pointed(self, step) -> None:
        k = opener_key(step)
        if k and k not in self.pointed:
            self.pointed.append(k)

    def spend(self) -> None:
        self.budget = max(0, self.budget - 1)

    def admits(self, step, wt) -> bool:
        if wt.has_completed(step) or wt.has_failed(step):
            return False
        k = opener_key(step)
        return not (k and k in self.pointed)

    def dump(self) -> dict:
        return {"budget": self.budget, "pointed": list(self.pointed),
                "prev_kind": self.prev_kind,
                "prev_outcome": self.prev_outcome}

    @classmethod
    def load(cls, data, cfg: dict) -> "Session":
        d = data if isinstance(data, dict) else {}
        try:
            budget = max(0, int(d["budget"]))
        except (KeyError, TypeError, ValueError):
            budget = turn_budget(cfg)
        pointed = [str(k) for k in d.get("pointed") or ()
                   if isinstance(k, str)]
        return cls(budget, pointed, str(d.get("prev_kind") or ""),
                   str(d.get("prev_outcome") or ""))


def screen_changed(before, after) -> bool:
    wb, fb = before
    wa, fa = after
    if _ident(wb) != _ident(wa):
        return True
    if fb is None or fa is None:
        return False
    return settle.frame_diff(fb, fa) >= settle.SETTLE_DIFF


def _ident(win) -> tuple:
    w = win if isinstance(win, dict) else {}
    return (str(w.get("address") or w.get("id") or ""),
            str(w.get("class") or ""), str(w.get("title") or ""))


def wrap_up_line(goal: str, done: int) -> str:
    if done:
        return (f"That's as far as I can take you in one go. You've done "
                f"{done} of the steps for {goal}. Ask me again and I'll "
                f"pick it up from what's on your screen.")
    return (f"My planning turns for a walkthrough are set to zero, so I "
            f"can't start {goal}. Raise teach turn budget in settings, "
            f"then ask again.")
