import time

from . import cancel as _cancel
from . import state as _state

DEFAULT_TIMEOUT = 120
MIN_TIMEOUT = 5
MAX_TIMEOUT = 600
YES = "yes"
NO = "no"
ALWAYS = "always"
CANCEL = "cancel"
TIMEOUT = "timeout"
_UNSET = object()


def yes_option(prompt: str) -> str:
    return f"{prompt} — yes"


def done_option(prompt: str) -> str:
    return f"{prompt} — done"


def park_prompt(state, wait_for_choice, token, kind: str, label: str,
                options, secs: float, confirm_blob=None,
                clear_confirm: bool = True, deadline=None) -> tuple:
    pid = _cancel.new_prompt_id()
    opts = list(options) if options else None
    aid = _state.action_add(state, kind, label, status="awaiting",
                            options=opts, prompt_id=pid)
    if deadline is not None:
        secs = min(secs, max(MIN_TIMEOUT, deadline - time.monotonic()))
    fields = {"choices": list(opts or []), "prompt_id": pid}
    if confirm_blob is not None:
        confirm_blob["prompt_id"] = pid
                                                                      
                                                    
        confirm_blob["timeout_s"] = secs
                                                                  
        confirm_blob["deadline_ts"] = time.time() + secs
        confirm_blob["paused"] = False
        confirm_blob["remaining_s"] = secs
        fields["confirm"] = confirm_blob
    state.transition("awaiting_choice", **fields)
    pick = _UNSET
    try:
        pick = wait_for_choice(secs, prompt_id=pid, options=opts)
    finally:
        if not token.cancelled:
            clear = {"choices": [], "prompt_id": ""}
            if clear_confirm:
                clear["confirm"] = None
            state.transition("acting", **clear)
            if pick is _UNSET:
                _state.action_set(state, aid, status="cancelled",
                                  reason="error")
    return aid, pid, pick


def publish_timing(state, broker) -> bool:
    snap = broker.snapshot()
    cur = state.snapshot().get("confirm")
    if snap is None or not isinstance(cur, dict):
        return False
    if cur.get("prompt_id") != broker.pending_id:
        return False
    blob = dict(cur)
    blob["deadline_ts"] = time.time() + snap["remaining_s"]
    blob["paused"] = bool(snap["paused"])
    blob["remaining_s"] = round(snap["remaining_s"], 3)
    state.transition("awaiting_choice", confirm=blob)
    return True


def timeout_s(cfg) -> int:
    raw = (cfg or {}).get("agent", {}).get("confirm_timeout", DEFAULT_TIMEOUT)
    try:
        v = int(float(raw))
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT
    return max(MIN_TIMEOUT, min(MAX_TIMEOUT, v))


def _timed_out(wait_for_choice, elapsed: float, secs: float) -> bool:
    reason = getattr(wait_for_choice, "reason", "")
    if reason:
        return reason in ("timeout", "pause_cap")
    return elapsed >= secs


def make(state, wait_for_choice, token, turn, cfg, clock=time.monotonic):
    secs = timeout_s(cfg)

    def confirm(prompt: str, kind: str = "confirm",
                always: bool = False, detail: str = "") -> bool:
        from . import trace as _trace
        if kind == "handoff":
            options = [done_option(prompt), CANCEL]
        else:
            options = [yes_option(prompt)]
            if always:
                options.append(ALWAYS)
            options.append(NO)
        blob = {"prompt": prompt, "timeout_s": secs, "kind": kind}
        if detail:
                                                                    
                                                                     
            blob["detail"] = str(detail)[:4000]
        start = clock()
        aid, pid, pick = park_prompt(
            state, wait_for_choice, token, kind, prompt, options, secs,
            confirm_blob=blob,
            deadline=getattr(confirm, "_run_deadline", None))
        if token.cancelled:
            _state.action_set(state, aid, status="cancelled",
                              reason="interrupted")
            token.check()
        if pick == options[0]:
            confirm.last = YES
            _state.action_set(state, aid, status="done")
        elif always and pick == ALWAYS:
            confirm.last = ALWAYS
            _state.action_set(state, aid, status="done",
                              reason=ALWAYS)
        elif not pick and _timed_out(wait_for_choice, clock() - start,
                                     secs):
            confirm.last = TIMEOUT
            _state.action_set(state, aid, status="cancelled",
                              reason=TIMEOUT)
            _trace.emit(turn, "confirm_timeout", "act",
                        {"prompt_id": pid, "timeout_s": secs,
                         "why": getattr(wait_for_choice, "reason", "")
                         or "timeout"})
        else:
            confirm.last = NO
            _state.action_set(state, aid, status="cancelled",
                              reason="denied")
        return confirm.last in (YES, ALWAYS)

    confirm.last = ""
    confirm.rich = True                                      
    return confirm


def make_ask(state, wait_for_choice, token, turn, cfg,
             clock=time.monotonic):
    secs = timeout_s(cfg)

    def ask(question: str, options: list | None = None) -> str | None:
        from . import trace as _trace
        opts = [str(o)[:80] for o in (options or []) if str(o).strip()][:6]
        try:
            from . import speech
            speech.speak(question, cfg)                           
        except Exception as e:
            _trace.emit(turn, "speak_failed", "confirm",
                        {"err": str(e)[:120]})
        start = clock()
        aid, pid, pick = park_prompt(
            state, wait_for_choice, token, "question", question,
            opts or None, secs,
            confirm_blob={"prompt": question, "timeout_s": secs,
                          "kind": "question"},
            deadline=getattr(ask, "_run_deadline", None))
        if token.cancelled:
            _state.action_set(state, aid, status="cancelled",
                              reason="interrupted")
            token.check()
        if pick:
                                                                 
                                                                   
            known = opts is not None and str(pick) in opts
            _state.action_set(
                state, aid, status="done",
                reason=str(pick)[:120] if known
                else f"answered ({len(str(pick))} chars)")
            return str(pick)
        reason = TIMEOUT if clock() - start >= secs else "dismissed"
        if reason == TIMEOUT:
            _trace.emit(turn, "ask_timeout", "act",
                        {"prompt_id": pid, "timeout_s": secs})
        _state.action_set(state, aid, status="cancelled",
                          reason=reason)
        return None

    ask.rich = True
    return ask
