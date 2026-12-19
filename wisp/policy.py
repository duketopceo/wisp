import json
import re
import unicodedata

from . import confirm as _confirm
from . import cua_safety, safe_shell, tools

MODES = ("autonomous", "guided", "always_ask")
ALWAYS_GRANT = ("*", "*")


def mode_of(cfg: dict | None) -> str:
    v = str((cfg or {}).get("agent", {}).get("autonomy") or "")
    return v.strip().lower() if v.strip().lower() in MODES\
        else "autonomous"


SENSITIVE_MUTATING = ("click", "type_text", "key", "fill", "press_el",
                      "type_el", "focus_el")

                                                                     
ALWAYS_HUMAN = ("captcha", "are you a robot", "human verification",
                "verify you are human", "prove you're not a robot",
                "paywall", "subscribe to continue", "sign up to read",
                "create an account to continue", "subscribe to unlock",
                "this is a security warning", "unusual traffic",
                "verify your identity", "confirm your identity",
                "two-factor authentication required",
                "enter your password to continue",
                "enter your password to confirm")


def _always_human_hit(arg: str) -> str | None:
    low = arg.lower()
    for marker in ALWAYS_HUMAN:
        if marker in low:
            return marker
    return None


HARD_WORDS = {
    "money": ("buy now", "buy", "purchase", "place order", "checkout",
              "check out", "pay", "pay now", "complete order",
              "complete purchase", "confirm order", "confirm purchase",
              "subscribe", "transfer", "withdraw", "donate"),
    "send": ("send", "post", "publish", "submit", "tweet"),
    "irreversible": ("delete", "remove", "discard", "erase",
                     "empty trash", "uninstall", "wipe", "factory reset",
                     "overwrite"),
}
                                                                    
                                                       
for _cat, _words in {
    "money": ("pagar", "comprar", "transferir", "payer", "acheter",
              "virement", "bezahlen", "kaufen", "uberweisen", "paga",
              "pagare", "acquista", "bonifico"),
    "send": ("enviar", "envoyer", "senden", "absenden", "invia",
             "inviare", "publicar", "publier", "veroffentlichen",
             "pubblica"),
    "irreversible": ("eliminar", "borrar", "supprimer", "effacer",
                     "loschen", "entfernen", "excluir", "apagar",
                     "remover", "elimina", "cancella", "rimuovi"),
}.items():
    HARD_WORDS[_cat] = HARD_WORDS[_cat] + _words

                                                                       
_STEMS_ML_OTHER = (
                             
    "enviar", "enviad", "envio", "envoy", "senden", "absend",
    "abschick", "einreich", "invia", "spedisc", "soumett", "submeter",
    "publicar", "publier", "veroffentlich", "pubblica",
            
    "elimin", "borrar", "suppr", "effac", "losch", "entfern",
    "excluir", "apagar", "remover", "cancella", "rimuov",
)
_STEMS_ML_MONEY = (
                               
    "pagar", "pago", "paiement", "payer", "bezahl", "zahlen",
    "comprar", "acheter", "achat", "kaufen", "kauf", "acquist",
    "transferi", "trasferi", "virement", "uberweis", "bonifico",
    "paga",
)
_STEMS_ML = _STEMS_ML_OTHER + _STEMS_ML_MONEY
_STEMS_EN = ("send", "submit", "delet", "remov", "erase", "wipe", "pay",
             "purchas", "buy", "checkout", "transfer", "publish",
             "uninstall", "discard", "overwrit")
_STEMS_CRED = ("password", "passwd", "passwort", "contrasena", "senha",
               "credential", "mot de passe", "passphrase", "secret",
               "api key", "token")
                                                           
BACK_OUT = frozenset({
    "cancel", "close", "back", "no", "dismiss", "not now", "later",
    "cancelar", "cerrar", "volver", "atras", "annuler", "fermer",
    "retour", "non", "abbrechen", "schliessen", "zuruck", "nein",
    "fechar", "voltar", "nao", "annulla", "chiudi", "indietro",
})


def _fold(text: str) -> str:
    t = unicodedata.normalize(
        "NFKD", str(text or "").casefold().replace("\u00df", "ss"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return f" {t} " if t else ""


def _stem_hit(words: str, stems) -> bool:
    if not words or not words.strip():
        return False
    toks = words.split()
    return any(t.startswith(s) for t in toks for s in stems if " " not in s)\
        or any(f" {s} " in words for s in stems if " " in s)
                                                                        
_DESTRUCTIVE_SHELL = re.compile(
    r"(^|[;&|]\s*|\s)(rm|rmdir|mv|cp|dd|shred|truncate|mkfs\S*|chmod|chown|"
    r"kill|pkill|killall)\b|>|\bgit\s+(push|reset|clean|checkout\s+--)\b|"
    r"\b(pacman|yay|paru)\s+-R|\b(apt|apt-get|dnf)\s+(remove|purge)\b|"
    r"\b(curl|wget)\b.*\s(-(d|X|F|T)\b|--(data|upload-file|post-data|form))|"
    r"\bsed\s+(-\w*i|--in-place)|\bfind\b.*\s-(delete|exec)\b|\btee\b|"
    r"\b(sudo|doas|mail|mailx|sendmail|msmtp|scp|rsync|sftp|gio\s+trash|"
    r"trash-put|unlink)\b|\bgh\s+\w+\s+(create|delete|merge|close|comment)\b")
_MCP_SEND = ("send", "post", "reply", "forward", "publish", "tweet",
             "comment", "message", "email", "invite", "share")
_MCP_DELETE = ("delete", "remove", "purge", "destroy", "drop",
               "trash", "archive")
_COORD = re.compile(r"^\s*-?\d+\s*,\s*-?\d+")


def _target_words(arg: str) -> str:
    a = str(arg or "").strip()
    if not a or _COORD.match(a):
        return ""
    return " " + re.sub(r"[^a-z0-9]+", " ", a.lower()) + " "


def _word_hit(words: str) -> str | None:
    for cat, phrases in HARD_WORDS.items():
        for ph in phrases:
            if f" {ph} " in words:
                return cat
    folded = _fold(words)
    if folded and _stem_hit(folded, _STEMS_ML):
        return "money" if _stem_hit(folded, _STEMS_ML_MONEY) else "send"
    return None


def floor_risky(text: str) -> bool:
    f = _fold(text)
    if not f or f.strip() in BACK_OUT:
        return False
    return bool(_word_hit(f) or _stem_hit(f, _STEMS_ML + _STEMS_EN
                                          + _STEMS_CRED))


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


_EL_TOOLS = ("press_el", "type_el", "focus_el")
_FLOOR_TOOLS = ("click", "fill") + _EL_TOOLS


def _to_logical(target: str):
    try:
        from .tools import system as _sys
        return _sys._parse_xy(target)
    except Exception:                                           
        return None


def _row_at(target: str, source) -> dict | None:
    m = re.match(r"\s*(-?\d+)\s*,\s*(-?\d+)", target)
    if not m or source is None or callable(source):
        return None
    pts = [(int(m.group(1)), int(m.group(2)))]
    conv = _to_logical(target.strip())
    if conv and tuple(conv) != pts[0]:
        pts.insert(0, (int(conv[0]), int(conv[1])))
    hits = [r for r in (_row_at_point(x, y, source) for x, y in pts) if r]
    risky = [r for r in hits if floor_risky(r["name"])
             or floor_risky(r["dialog_title"])]
    return (risky or hits or [None])[0]


def _row_at_point(x: int, y: int, source) -> dict | None:
    rows = getattr(source, "rows", source)
    if isinstance(rows, dict):
        rows = list(rows.values())
    best = None
    for r in rows or ():
        get = (r.get if isinstance(r, dict)
               else lambda k, d=None, r=r: getattr(r, k, d))
        rect = get("rect", None)
        try:
            rx, ry, rw, rh = (int(v) for v in rect)
        except (TypeError, ValueError):
            continue
        if rw <= 0 or rh <= 0 or not (rx <= x < rx + rw
                                      and ry <= y < ry + rh):
            continue
        if best is None or rw * rh < best[0]:
            best = (rw * rh, {"name": str(get("name", "") or ""),
                              "dialog_title":
                                  str(get("dialog_title", "") or "")})
    return best[1] if best else None


def floor(name: str, arg: str, ctx) -> str:
    if ctx is None or name not in _FLOOR_TOOLS:
        return ""
    target = str(arg or "").strip()
    if name in ("fill", "type_el"):
        target = target.split(None, 1)[0] if target else ""
    if _COORD.match(target):
        desc = str(ctx.get("target_desc") or "")
        if not desc:
                                                                     
                                                                          
            row = _row_at(target, ctx.get("element"))
            desc = row["name"] if row else ""
            if not floor_risky(desc) and row and row["dialog_title"]\
                    and floor_risky(row["dialog_title"]):
                return f"{desc or 'unnamed element'} in dialog " \
                       f"{row['dialog_title'][:60]}"
        return f"target is {desc[:60]}" if floor_risky(desc) else ""
                                                               
    if not (target.startswith("#") or (name in _EL_TOOLS
                                        and target.isdigit())):
        return ""
    el = resolve_element(target, ctx.get("element"))
    if el is None:
        return ""
    if floor_risky(el["name"]):
        return f"target is {el['name'][:60]}"
    dialog = el["dialog_title"]
    if dialog and floor_risky(dialog):
        return f"{el['name'] or 'unnamed element'} in dialog {dialog[:60]}"
    return ""


def hard_stop(name: str, arg: str = "", cfg: dict | None = None) -> str | None:
    arg = str(arg or "")
    if _always_human_hit(arg) and (name in tools.TEXT_INPUT
                                   or name in SENSITIVE_MUTATING):
        return "always_human"
    if (name in tools.TEXT_INPUT or name in ("fill", "shell"))\
            and cua_safety.SENSITIVE_SECRET_RE.search(arg):
        return "credentials"
    if name == "post_send":
        return "send"
    if name == "memory":
        op = arg.split("|", 2)[1].strip().lower() if "|" in arg else ""
        return "irreversible" if op in ("replace", "remove") else None
    if name == "skill_manage":
        op = arg.split("|", 1)[0].strip().lower()
        return "irreversible" if op in ("delete", "remove_file") else None
    if name == "mcp_call":
        parts = arg.split(None, 2)
        probe = " ".join(parts[:2]).lower()
        if any(h in probe for h in ("payment", "purchase", "checkout",
                                     "billing", "charge", "buy", "pay")):
            return "money"
        if any(h in probe for h in ("oauth", "login", "signin", "sign_in",
                                     "credential", "password", "passwd",
                                     "secret", "token")):
            return "credentials"
        tool = (parts[1] if len(parts) > 1 else "").lower().split("/")[-1]
        toks = [t for t in re.split(r"[_.\-/\s]+", tool) if t]
        if any(t in _MCP_SEND for t in toks):
            return "send"
        if any(t in _MCP_DELETE for t in toks):
            return "irreversible"
        return None
    if name == "shell":
        if safe_shell.classify(arg):
            return None
        if safe_shell.credential_path(arg):
            return "credentials"
        if _DESTRUCTIVE_SHELL.search(arg):
            return "irreversible"
        return None
    if name == "click":
        return _word_hit(_target_words(arg))
    if name == "fill":
        return _word_hit(_target_words(arg.split(None, 1)[0] if arg else ""))
    return None


def tier_of(name: str, arg: str = "", cfg: dict | None = None,
            state=None) -> str:
    return _call_tier(name, arg, cfg, state)[0]


def _call_tier(name: str, arg: str, cfg: dict | None,
               state=None) -> tuple[str, str]:
                                                                          
    surface = (cua_safety.sensitive_surface(cfg, state=state)
               if name in SENSITIVE_MUTATING else "")
    t = declared_tier(name)
    t = _refine(name, arg or "", t)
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
    if t == "T3":
        return "handoff"
    mode = mode_of(cfg)
    if mode == "always_ask" or t == "T2":
        return "confirm"
    if t == "T1" and mode == "guided":
        return "confirm"
    return "run"


def preempted(name: str, arg: str, cfg: dict | None) -> str | None:
    if name in ((cfg or {}).get("dev", {}).get("deny_tools") or ()):
        return f"REFUSED (dev run denies {name})"
                                                                    
                                                                     
    if name in tools.TEXT_INPUT or name in SENSITIVE_MUTATING:
        hit = _always_human_hit(str(arg or ""))
        if hit:
            return (f"REFUSED ({hit} is the user's to resolve — "
                    "stop and hand it to them)")
                                                                    
                                            
    from . import gauntlet
    hit = gauntlet.preempt(name, arg, cfg)
    if hit:
        return hit
    tier = cua_safety.effective_tier(name, cfg)
                                                                       
    if (tier == "shell" or name in tools.TEXT_INPUT or name == "fill")\
            and cua_safety.SENSITIVE_SECRET_RE.search(str(arg or "")):
        return "REFUSED (live secret key in input)"
    if tier == "shell" or name in tools.TEXT_INPUT:
        if tools.denied(arg):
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


def _refine(name: str, arg: str, tier: str) -> str:
    if name == "memory":
        op = arg.split("|", 2)[1].strip().lower() if "|" in arg else ""
        return "T1" if op == "add" else "T2"
    if name == "mcp_call":
        return _mcp_tier(arg)
    if name == "skill_manage":
        return "T0" if arg.split("|", 1)[0].strip().lower() == "list"\
            else "T2"
    if name == "shell":
        kind = safe_shell.classify(arg)
        return {"read": "T0", "create": "T1"}.get(kind, tier)
    return tier


_MCP_T3 = ("oauth", "login", "signin", "sign_in", "credential",
           "password", "passwd", "secret", "token", "payment",
           "purchase", "checkout", "billing")
_MCP_READ = ("list", "get", "read", "search", "fetch", "query",
             "describe", "find", "status", "show", "tabs", "poll",
             "snapshot", "inspect")
                                                                  
                                            
_MCP_WRITE = ("delete", "remove", "purge", "create", "update", "write",
              "send", "post", "put", "set", "move", "rename", "execute",
              "run", "submit", "replace", "close", "modify", "drop",
              "insert", "add", "new", "edit", "open", "click", "fill",
              "navigate", "unlock", "charge", "buy", "pay", "import",
              "export", "save", "delete_all", "destroy", "approve")


def _mcp_tier(arg: str) -> str:
    parts = arg.split(None, 2)
    if len(parts) < 2:
        return "T2"
    probe = f"{parts[0]} {parts[1]}".lower()
    if any(h in probe for h in _MCP_T3):
        return "T3"
    tool = parts[1].lower().split("/")[-1]                                
    tokens = [t for t in re.split(r"[_.\-/\s]+", tool) if t]
    if any(t in _MCP_WRITE for t in tokens):
        return "T2"
    if tokens and tokens[0] in _MCP_READ:
        if len(parts) < 3:
            return "T0"                                        
        try:
            payload = json.loads(parts[2])
        except ValueError:
            payload = None
        if isinstance(payload, dict) and not payload:
            return "T0"                                  
                                                                      
                                                                 
        if isinstance(payload, dict):
            action = str(payload.get("action", "")).lower()
            if action and re.split(r"[_.\s]", action, maxsplit=1)[0]\
                    in _MCP_READ:
                return "T0"
    return "T2"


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
