"""Act loop v3: a small-module loop for the line-per-command DSL.

`[act] engine = "v3"` makes `wisp.act.run_act_loop` hand the run to
`wisp.actloop.run`. The v2 loop in `wisp/act.py` is untouched and stays
the default until the owner gauntlet says otherwise (KTD3).

    turn.py    the run: stream one reply, execute its commands, settle,
               refuse an unearned `done`
    repeat.py  the same lines with no change: feedback, then `stuck`
    prompt.py  the system text and the per-turn message
"""
from .turn import MAX_TURNS, run

__all__ = ["MAX_TURNS", "run"]
