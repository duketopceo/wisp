import re

from . import confirm as _confirm
from . import cua_safety, policy_core, safe_shell, tools

MODES = ("autonomous", "guided", "always_ask")
ALWAYS_GRANT = ("*", "*")
SENSITIVE_MUTATING = ("click", "type_text", "key", "fill", "press_el",
                      "type_el", "focus_el")


def _core(action: str, **params):
    return policy_core.request(action, **params)


def mode_of(cfg: dict | None) -> str:
    return str(_core("mode", cfg=cfg or {}))


def floor_risky(text: str) -> bool:
    return bool(_core("floor_risky", arg=str(text or "")))


def resolve_element(ref, source) -> dict | None:
    m = re.match(r"\s*#?(\d+)", str(ref))
    if source is None or not m:
        return None
    n = int(m.group(1))
    if callable(source):
        row = source(f"#{n}")
    else:
        rows = getattr(source, "rows", source)
        if isinstance(rows, dict):
            row = next((rows[k] for k in (f"#{n}", n, str(n)) if k in rows),
                       None)
        else:
            row = next((r for r in rows if getattr(r, "n", None) == n
                        or (isinstance(r, dict) and r.get("n") == n)), None)
    if row is None:
        return None
    get = (row.get if isinstance(row, dict)
           else lambda k, d="": getattr(row, k, d))
    return {"name": str(get("name", "") or ""),
            "dialog_title": str(get("dialog_title", "") or "")}


def _to_logical(target: str):
    try:
        from .tools import system as _sys
        return _sys._parse_xy(target)
    except Exception:                                           
        return None


def _row_dict(row, key=None) -> dict:
    if isinstance(row, dict):
        get = lambda k, d="": row.get(k, d)
    else:
        get = lambda k, d="": getattr(row, k, d)
    n = get("n", None)
    if n is None and key is not None:
        m = re.search(r"\d+", str(key))
        n = int(m.group()) if m else None
    rect = get("rect", None)
    try:
        rect = [int(v) for v in rect][:4] if rect is not None else []
    except (TypeError, ValueError):
        rect = []
    return {"n": n, "name": str(get("name", "") or ""),
            "dialog_title": str(get("dialog_title", "") or ""),
            "rect": rect}


def _rows_for_core(source, target: str) -> list:
    if source is None:
        return []
    if callable(source):
        el = resolve_element(target, source)
        if el is None:
            return []
        n = re.match(r"\s*#?(\d+)", target)
        return [{"n": int(n.group(1)) if n else None, **el, "rect": []}]
    rows = getattr(source, "rows", source)
    if isinstance(rows, dict):
        return [_row_dict(r, k) for k, r in rows.items()]
    return [_row_dict(r) for r in (rows or ())]


def floor(name: str, arg: str, ctx) -> str:
    if ctx is None:
        return ""
    target = str(arg or "").strip()
    if name in ("fill", "type_el"):
        target = target.split(None, 1)[0] if target else ""
    converted = None
    if re.match(r"^\s*-?\d+\s*,\s*-?\d+", target):
        conv = _to_logical(target.strip())
        if isinstance(conv, (list, tuple)) and len(conv) >= 2:
            converted = [int(conv[0]), int(conv[1])]
    rows = _rows_for_core(ctx.get("element"), target)
    return str(_core(
        "floor", name=name, arg=str(arg or ""),
        target_desc=str(ctx.get("target_desc") or ""),
        rows=rows, converted=converted))


def hard_stop(name: str, arg: str = "", cfg: dict | None = None) -> str | None:
    arg = str(arg or "")
    safe = bool(safe_shell.classify(arg)) if name == "shell" else False
    cred = bool(safe_shell.credential_path(arg)) if name == "shell" else False
    out = _core("hard_stop", name=name, arg=arg,
                safe_shell=safe, credential_path=cred)
    return str(out) if out else None


def tier_of(name: str, arg: str = "", cfg: dict | None = None,
            state=None) -> str:
    return _call_tier(name, arg, cfg, state)[0]


def _call_tier(name: str, arg: str, cfg: dict | None,
               state=None) -> tuple[str, str]:
                                                                          
    surface = (cua_safety.sensitive_surface(cfg, state=state)
               if name in SENSITIVE_MUTATING else "")
    t = declared_tier(name)
    kind = safe_shell.classify(arg) if name == "shell" else ""
    t = str(_core("refine_tier", name=name, arg=arg or "", tier=t,
                  safe_shell_kind=kind or ""))
    if t == "T1" and name in cua_safety.GUARDED\
            and cua_safety.settings(cfg)["confirm"] == "always":
        t = "T2"
    if t == "T1" and surface:
        t = "T2"
                                                                
    if t in ("T0", "T1") and hard_stop(name, arg, cfg):
        t = "T2"
    return t, surface


def declared_tier(name: str) -> str:
    meta = tools.meta_of(name)
    if meta:
        return meta["tier"]
    return tools.RISK_AUTONOMY.get(tools.risk_of(name), "T2")


def decide(name: str, arg: str, cfg: dict | None, state=None) -> str:
    return _decision(tier_of(name, arg, cfg, state=state), cfg)


def _decision(t: str, cfg: dict | None) -> str:
    return str(_core("decision", tier=t, cfg=cfg or {}))


def preempted(name: str, arg: str, cfg: dict | None) -> str | None:
    if name in ((cfg or {}).get("dev", {}).get("deny_tools") or ()):
        return f"REFUSED (dev run denies {name})"
                                                                    
                                                                     
    if name in tools.TEXT_INPUT or name in SENSITIVE_MUTATING:
        hit = _core("always_human_hit", arg=str(arg or ""))
        if hit:
            return (f"REFUSED ({hit} is the user's to resolve — "
                    "stop and hand it to them)")
                                                                    
                                            
    from . import gauntlet
    hit = gauntlet.preempt(name, arg, cfg)
    if hit:
        return hit
    tier = cua_safety.effective_tier(name, cfg)
                                                                       
    if (tier == "shell" or name in tools.TEXT_INPUT or name == "fill")\
            and _core("secret_hit", arg=str(arg or "")):
        return "REFUSED (live secret key in input)"
    if tier == "shell" or name in tools.TEXT_INPUT:
        if _core("shell_denied", arg=str(arg or "")):
            return "REFUSED (denylisted command)"
                                                                       
                                                                         
        if tier == "shell" and not (
                name == "skill_manage" and gauntlet.is_gauntlet(cfg)) and\
                not gauntlet.shell_sandboxed(name, cfg) and\
                not (name == "shell" and not gauntlet.is_gauntlet(cfg)
                     and safe_shell.classify(arg)) and\
                (cfg or {}).get("agent", {}).get(
                    "allow_shell", "false") != "true":
            return "SKIPPED (shell disabled — set allow_shell=true)"
    return None


LOCK_AFTER_HARD_NO = ("click", "fill", "type_text", "key", "press_el",
                      "type_el", "focus_el")


RISK_ASK_P = 0.6                                                          


def risk_asks(risk_fn, name: str, arg: str) -> bool:
    try:
        p = risk_fn(name, arg)
        if isinstance(p, bool) or not isinstance(p, (int, float)):
            return True
        return not p < RISK_ASK_P                 
    except Exception:                
        return True


def gate_ctx() -> dict:
    return {"declined": set(), "declined_calls": set(),
            "hard_declined": False}


def _declined(ctx, name: str, arg: str, app: str) -> bool:
    return ctx is not None and (
        (name, app) in ctx["declined"]
        or (name, arg) in ctx.get("declined_calls", ()))


def gate(name: str, arg: str, cfg: dict, confirm,
         state=None, batch=(), ctx=None) -> str | None:
    out = _gate(name, arg, cfg, confirm, state, batch, ctx)
    if out is not None and (cfg or {}).get("dev", {}).get("run_id")\
            and str(out).startswith(("SKIPPED (", "REFUSED (")):
        from . import trace
        trace.emit(trace.current(), "gate_stop", "policy",
                   {"tool": name, "result": str(out)[:200]})
    return out


def _gate(name: str, arg: str, cfg: dict, confirm,
          state=None, batch=(), ctx=None) -> str | None:
    hit = preempted(name, arg, cfg)
    if hit:
        return hit
    from . import gauntlet
    if gauntlet.pre_approved(name, arg, cfg, state):
        return None
    tier, surface = _call_tier(name, arg, cfg, state)
    hard = hard_stop(name, arg, cfg)
                                                                      
                                                                  
    floored = floor(name, arg, ctx)
    if floored and tier in ("T0", "T1"):
        tier = "T2"
                                                                       
    locked = ctx is not None and ctx.get("hard_declined")\
        and name in LOCK_AFTER_HARD_NO
    if tier == "T1" and locked:
        tier = "T2"
    decision = _decision(tier, cfg)
                                                                          
                                                                        
    risked = False
    if decision == "run" and tier == "T1" and ctx is not None\
            and ctx.get("risk_fn")\
            and risk_asks(ctx["risk_fn"], name, arg):
        tier, risked = "T2", True
        decision = _decision(tier, cfg)
    if decision == "run":
        return None
    app = _focus_app(state)
    confirmed = getattr(state, "confirmed", None)
    grants = confirmed if isinstance(confirmed, set) else frozenset()
                                                                      
                                                            
    if (cfg or {}).get("dev", {}).get("run_id"):
        grants = frozenset()
                                                                          
                                                                     
    if surface or hard or locked or floored or risked:
        grants = frozenset()
        batch = ()
    if decision == "handoff":
        if _declined(ctx, name, arg, app):
            return f"SKIPPED ({name} declined by user)"
        out = _handoff(name, arg, confirm)
        if ctx is not None and not out.startswith("HANDED_OFF"):
            ctx["declined"].add((name, app))
            ctx["hard_declined"] = True
        return out
                                                     
    if _declined(ctx, name, arg, app):
        return f"SKIPPED ({name} declined by user)"
    if (name, app) in grants or ALWAYS_GRANT in grants:
        return None
    if confirm is None:
        return f"SKIPPED ({name} needs user confirmation)"
    items = [(name, arg)] + [
        (n, a) for n, a in batch
        if (n, app) not in grants
        and not _declined(ctx, n, a, app)
        and preempted(n, a, cfg) is None
        and hard_stop(n, a, cfg) is None
        and decide(n, a, cfg, state=state) == "confirm"]
                                                                       
                                                                    
    while len(items) > 1 and len(checkpoint_prompt(items)) > 220:
        items.pop()
    ok, last = ask(confirm, checkpoint_prompt(items))
    if ok:
                                                                     
        if isinstance(confirmed, set) and not (
                surface or hard or locked or floored or risked):
            if last == _confirm.ALWAYS:
                confirmed.add(ALWAYS_GRANT)
            else:
                for n, _a in items:
                    confirmed.add((n, app))
        return None
    if ctx is not None:
        ctx["declined"].update((n, app) for n, _a in items)
                                                                        
                                                                 
        if hard or surface not in ("", "unknown"):
            ctx["hard_declined"] = True
    if last == _confirm.TIMEOUT:
        return f"SKIPPED ({name} confirmation timed out)"
    return f"SKIPPED ({name} declined by user)"


PREVIEW_MIN = 3                                                           
PREVIEW_LINES = 20                                             


def mutating_steps(calls, cfg: dict | None) -> list:
    out = []
    for n, a in calls:
        if tier_of(n, a, cfg) in ("T1", "T2") and preempted(n, a, cfg) is None:
            out.append((n, a))
    return out


def plan_steps(calls, cfg: dict | None, state=None) -> list:
    return [(n, a) for n, a in mutating_steps(calls, cfg)
            if decide(n, a, cfg, state=state) == "confirm"]


def plan_prompt(steps: list) -> str:
    lines = [f"{i}. {n} {a}".strip()[:90]
             for i, (n, a) in enumerate(steps[:PREVIEW_LINES], 1)]
    if len(steps) > PREVIEW_LINES:
        lines.append(f"…and {len(steps) - PREVIEW_LINES} more")
    return f"run this plan ({len(steps)} steps)?\n" + "\n".join(lines)


def plan_preview(calls, cfg: dict | None, confirm, state=None,
                 minimum: int = PREVIEW_MIN, ctx=None) -> tuple:
    if confirm is None or minimum <= 0:
        return [], None
    steps = plan_steps(calls, cfg, state)
    if len(steps) < minimum:
        return [], None
    confirmed = getattr(state, "confirmed", None)
    if isinstance(confirmed, set) and ALWAYS_GRANT in confirmed\
            and not any(hard_stop(n, a, cfg) for n, a in steps):
        return steps, None
    ok, last = ask(confirm, plan_prompt(steps))
    if not ok:
        why = "timed out" if last == _confirm.TIMEOUT else "declined by user"
        if ctx is not None:
            ctx["declined_calls"].update(steps)
            if any(hard_stop(n, a, cfg) for n, a in steps):
                ctx["hard_declined"] = True
            return steps, None
        return steps, f"SKIPPED (plan {why})"
    if isinstance(confirmed, set):
        if last == _confirm.ALWAYS:
            confirmed.add(ALWAYS_GRANT)
        else:
            app = _focus_app(state)
            for n, a in steps:
                if not hard_stop(n, a, cfg):
                    confirmed.add((n, app))
    return steps, None


def checkpoint_prompt(items: list) -> str:
    if len(items) <= 1:
        n, a = items[0] if items else ("step", "")
        return f"run {n}: {a or '(no arg)'}?"
    steps = " · ".join(f"{n} {a}".strip()[:60] for n, a in items)
    return f"run these {len(items)} steps: {steps}?"


_UNDO = {
    "click": "undo in the app",
    "type_text": "undo in the app",
    "key": "undo in the app",
    "fill": "revert the field",
    "scroll": "scroll back",
    "workspace": "switch back",
    "memory": "memory remove",
    "agent_spawn": "task_cancel",
}


def undo_ref(name: str, arg: str, cfg: dict | None) -> str | None:
    if tier_of(name, arg, cfg) != "T1":
        return None
    return _UNDO.get(name)


def _focus_app(state) -> str:
    focus = getattr(state, "focus", None)
    return focus.get("app", "") if isinstance(focus, dict) else ""


def ask(confirm, prompt: str, kind: str = "confirm",
        detail: str = "") -> tuple:
    if getattr(confirm, "rich", False):
        kw = {"kind": kind, "always": kind == "confirm"}
        if detail:
            kw["detail"] = detail
        ok = confirm(prompt, **kw)
    else:
        ok = confirm(prompt)
    return bool(ok), str(getattr(confirm, "last", "") or "")


def _handoff(name: str, arg: str, confirm) -> str:
    if confirm is None:
        return f"SKIPPED ({name} needs a human — no handoff channel)"
    prompt = f"needs you: {name} {arg}".strip()[:80]
    ok, last = ask(confirm, prompt, kind="handoff")
    if ok:
        return f"HANDED_OFF ({name} done by the user)"
    if last == _confirm.TIMEOUT:
        return f"SKIPPED ({name} handoff timed out)"
    return f"SKIPPED ({name} handoff declined by user)"
