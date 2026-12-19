import fnmatch
import json
import re
import subprocess
import time
from datetime import datetime, timezone

from . import cancel as _cancel
from . import config, platform, cua_safety

FILE = config.DATA_DIR / "dictation.json"

MODES = ("raw", "cleanup", "compose")
DEFAULT_MODE = "cleanup"

                                                             
TERMINALS = cua_safety.TERMINALS

                                                                     
_MODE_WORDS = {"raw": "raw", "verbatim": "raw"}
_COMPOSE_VERBS = {"write", "draft", "compose", "send", "reply",
                  "respond", "jot"}
_COMPOSE_NOUN = re.compile(
    r"\b(?:e-?mails?|mails?|messages?|notes?|replies|memo|letters?|"
    r"texts?|doc(?:ument)?s?|posts?|dm|reports?|reviews?|comments?|"
    r"issues?|summar(?:y|ies)|updates?|blurbs?)\b", re.I)

_PASTE_DELAY_S = 0.4                                             
_TYPED_MAX = 300                                                     
                                                                       

_csv = cua_safety._csv
_truthy = cua_safety._truthy


def settings(cfg: dict | None) -> dict:
    d = (cfg or {}).get("dictation", {}) or {}
    mode = str(d.get("mode") or DEFAULT_MODE).strip().lower()
    return {"mode": mode if mode in MODES else DEFAULT_MODE,
            "model": str(d.get("model") or "").strip(),
            "terminal_classes": _csv(d.get("terminal_classes"))}


def _focused(state) -> dict:
    f = getattr(state, "focus", None) if state is not None else None
    if isinstance(f, dict) and (f.get("app") or f.get("class")):
        return {"class": f.get("class") or f.get("app") or "",
                "title": f.get("title") or ""}
    try:
        w = platform.active_window() or {}
    except Exception:
        w = {}
    return {"class": w.get("class") or w.get("app") or "",
            "title": w.get("title") or ""}


def _match(pat: str, cls: str) -> bool:
    pat = pat.strip().strip('"').lower()
    if not pat:
        return False
    glob = pat if any(g in pat for g in "*?") else f"*{pat}*"
    return fnmatch.fnmatch(cls, glob)


def profile_for(cls: str, cfg: dict | None) -> dict:
    cls = (cls or "").lower()
    prefix = "dictation.profiles."
    best, hits = -1, {}
    for key, prof in (cfg or {}).items():
        if not key.startswith(prefix) or not isinstance(prof, dict):
            continue
        pat = key[len(prefix):]
        if _match(pat, cls) and len(pat) > best:
            best, hits = len(pat), prof
    return hits


def is_terminal(cls: str, cfg: dict | None) -> bool:
    hay = (cls or "").lower()
    names = TERMINALS + tuple(settings(cfg)["terminal_classes"])
    return any(t and t in hay for t in names)


def collapse_newlines(text: str) -> str:
    return re.sub(r"\s*[\r\n]+\s*", " ", text).strip()


def _spoken_mode(text: str) -> tuple:
    first, _, rest = (text or "").partition(" ")
    mode = _MODE_WORDS.get(first.strip(",:").lower())
    if mode and rest.strip():
        return mode, rest.strip()
    return None, text


def _compose_intent(text: str) -> bool:
    head = (text or "").strip().lower().split(None, 6)
    if not head:
        return False
    first = head[0].rstrip(",:")
    if first not in _COMPOSE_VERBS:
        return False
    return bool(_COMPOSE_NOUN.search(" ".join(head[:6])))


def pick_mode(text: str, cfg: dict | None, profile: dict | None = None,
              mode: str | None = None) -> tuple:
    if mode in MODES:
        return mode, text
    spoken, rest = _spoken_mode(text)
    if spoken:
        return spoken, rest
    default = (profile or {}).get("mode") or settings(cfg)["mode"]
    default = default if default in MODES else DEFAULT_MODE
    if default != "compose" and _compose_intent(text):
        return "compose", text
    return default, text


def _read(path=None) -> dict:
    try:
        data = json.loads((path or FILE).read_text())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("corrections", {})
    data.setdefault("profiles_seen", {})
    return data


def _write(data: dict, path=None) -> None:
    p = path or FILE
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    except OSError:
        pass


def corrections(path=None) -> dict:
    return dict(_read(path)["corrections"])


def add_correction(heard: str, meant: str, path=None) -> str:
    heard, meant = (heard or "").strip(), (meant or "").strip()
    if not heard or not meant:
        return "SKIP (correction needs 'heard' and 'meant')"
    data = _read(path)
    data["corrections"][heard.lower()] = meant
    _write(data, path)
    return f"CORRECTED {heard!r} -> {meant!r}"


def apply_corrections(text: str, corr: dict | None) -> str:
    for said in sorted((corr or {}), key=len, reverse=True):
        if not said:
            continue
        text = re.sub(r"(?i)\b" + re.escape(said) + r"\b",
                      lambda _m, t=corr[said]: t, text)
    return text


def _seen(cls: str, path=None, data: dict | None = None) -> None:
    data = _read(path) if data is None else data
    rec = data["profiles_seen"].setdefault(cls or "?", {"n": 0})
    rec["n"] = int(rec.get("n") or 0) + 1
    rec["last"] = datetime.now(timezone.utc).isoformat()
    _write(data, path)


_PROMPTS = {
    "cleanup": (
        "You are a dictation cleanup pass. Fix grammar, spelling and "
        "punctuation and drop filler sounds (um, uh). Preserve the "
        "user's words and meaning exactly — never add, reorder or "
        "invent content. Output ONLY the corrected text: no quotes, "
        "no commentary."),
    "compose": (
        "You are a dictation composer. The transcript is an IDEA, not "
        "finished text — write the finished text the user wants, "
        "ready to insert at their cursor (an email, a message, a doc). "
        "Match the genre of the app it lands in. Output ONLY the text "
        "to insert: no preamble, no quotes, no explanation."),
}


def _system(mode: str, win: dict, profile: dict, corr: dict,
            lang: str = "") -> str:
    app = (win.get("class") or "").strip()
    title = (win.get("title") or "").strip()[:80]
    sys_p = _PROMPTS[mode]
    from . import lang as _lang
    if lang and not _lang.is_english(lang):
                                                               
        sys_p += (f" The dictation is in {_lang.name(lang)}. Write the "
                  f"output in {_lang.name(lang)} too and never translate "
                  "it.")
    if app:
        sys_p += f"\nInserting into {app}"\
                 + (f' ("{title}")' if title else "") + "."
    style = str((profile or {}).get("style") or "").strip()
    if style:
        sys_p += f"\nStyle: {style}."
    if corr:
        pairs = "; ".join(f"{k} -> {v}" for k, v in
                          sorted(corr.items()))[:600]
        sys_p += "\nPersonal corrections — always use the " \
                 f"right-hand form: {pairs}"
    return sys_p


def _chat(messages: list, cfg: dict) -> dict:
    from . import brain
    spec = settings(cfg)["model"]
    if spec:
        cfg = dict(cfg)
        cfg["brain"] = dict(cfg.get("brain") or {})
        cfg["brain"]["default"] = spec
    return brain.chat(messages, cfg, timeout=30)


def _session_tail() -> str:
    try:
        from . import session
        return session.as_text(session.tail(4))[:1200]
    except (ImportError, AttributeError, OSError, TypeError):
        return ""


def rewrite(mode: str, text: str, cfg: dict, win: dict, profile: dict,
            corr: dict, lang: str = "") -> str:
    if mode == "raw":
        return text
    user = text
    tail = _session_tail() if mode == "compose" else ""
    if tail:
        user = f"{text}\n\nRecent conversation (context only):\n{tail}"
    messages = [{"role": "system",
                 "content": _system(mode, win, profile, corr, lang)},
                {"role": "user", "content": user}]
    try:
        out = (_chat(messages, cfg).get("content") or "").strip()
    except _cancel.Cancelled:
        raise
    except Exception as e:
        try:
            from . import trace
            trace.emit(trace.current(), "dictate_fallback", "brain",
                       {"mode": mode, "err": str(e)[:120]})
        except (ImportError, AttributeError, TypeError):
            pass
        return text
    if not out:
        return text
    if mode == "cleanup":
        from . import dictate_history as _hist
        if not _hist.faithful(text, out, corr.values()):
                                                                          
            try:
                from . import trace
                trace.emit(trace.current(), "dictate_unfaithful", "brain",
                           {"mode": mode, "said": len(text.split()),
                            "wrote": len(out.split())})
            except (ImportError, AttributeError, TypeError):
                pass
            return text
    return out


def _clip_get() -> str | None:
    import shutil
    if not shutil.which("wl-paste"):
        return None
    try:
        r = _cancel.run(["wl-paste", "--no-newline"],
                        capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0\
        else None


def _input(guard, name: str, arg: str, cfg: dict) -> str:
    from . import tools
    if guard is None:
        return tools.run(name, arg, cfg)
    return guard.run(name, arg, lambda: tools.run(name, arg, cfg))


def _paste(text: str, cfg: dict, guard=None) -> bool:
    import shutil
    if not shutil.which("wl-copy"):
        return False
    prior = _clip_get()
    try:
        r = _cancel.run(["wl-copy"], input=text.encode(),
                        capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    if r.returncode != 0:
        return False
    ok = _input(guard, "key", "ctrl+v", cfg).startswith("KEY")
    if prior is not None or not ok:
        time.sleep(_PASTE_DELAY_S if ok else 0)
        try:
                                                                      
                                                                 
            _cancel.run(["wl-copy"] + ([] if prior is not None
                                       else ["--clear"]),
                        input=(prior or "").encode(),
                        capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass
    return ok


def insert(text: str, cfg: dict, guard=None) -> tuple:
    if not text:
        return "", "SKIP (nothing to type)"
    try:
        import wordink
        if wordink.TextInserter().insert_text(text):
            return "wordink", ""
    except (ImportError, AttributeError, OSError, TypeError,
            RuntimeError):
        pass
    out = ""
    if len(text) <= _TYPED_MAX:
        out = _input(guard, "type_text", text, cfg)
        if out.startswith("TYPED"):
            return "typed", ""
        if out.startswith(("REFUSED", "DRYRUN")):
            return "", out
    if _paste(text, cfg, guard):
        return "paste", ""
    return "", out or "SKIP (no insert path — wtype/wl-copy missing)"


_CORRECT_RE = re.compile(
    r"^/correct\s+[\"']([^\"']+)[\"']\s+[\"']([^\"']+)[\"']\s*$")


def _maybe_correction(text: str) -> str | None:
    m = _CORRECT_RE.match((text or "").strip())
    if m:
        return add_correction(m.group(1), m.group(2))
    if (text or "").strip().startswith("/correct"):
        return 'SKIP (/correct needs "heard" "meant" quoted)'
    return None


KEPT_HINT = (" Your words are kept: `wispd dictate retry` inserts them "
             "again, `wispd dictate copy` copies them.")

_PREVIEW = 620                                                      


def _send_ok(profile: dict, confirm, app: str, text: str) -> bool:
    if not _truthy(profile.get("auto_send")) or confirm is None:
        return False
    from . import policy
    preview = text.strip()
    if len(preview) > _PREVIEW:
        hidden = len(preview) - _PREVIEW
        preview = (f"{preview[:_PREVIEW - 160].rstrip()}\n"
                   f"[… {hidden} more chars …]\n"
                   f"{preview[-140:].lstrip()}")
    ok, _last = policy.ask(confirm, f"send in {app or 'the app'}?",
                           detail=preview)
    return ok


def run(text: str, cfg: dict, state=None, confirm=None,
        mode: str | None = None, guard=None, lang: str = "") -> str:
    cor = _maybe_correction(text)
    if cor is not None:
        return cor
    win = _focused(state)
    cls = win.get("class") or ""
    profile = profile_for(cls, cfg)
    mode, text = pick_mode(text, cfg, profile, mode)
    from . import dictate_history as _hist
    if _hist.is_silence(text):
                                                                    
                                                                         
        _hist.add(text, "ignored", cfg, app=cls, raw=text,
                  note="nothing was said")
        return "SKIP (nothing was said)"
    data = _read()
    corr = dict(data["corrections"])
    out = rewrite(mode, text, cfg, win, profile, corr, lang)
    if mode != "raw":
        out = apply_corrections(out, corr)
    if not out.strip():
        return "SKIP (nothing to type)"
    spoken = text
    terminal = is_terminal(cls, cfg)
    from . import tools
    if terminal and tools.denied(out):
                                                                     
                                    
        return "REFUSED (denylisted command)"
    if guard is None:
        from . import cua_safety
        guard = cua_safety.Guard(cfg, state=state)
    send = _send_ok(profile, confirm, cls, out)
    if terminal and not send:
                                                               
                                                                     
        out = collapse_newlines(out)
    via, err = insert(out, cfg, guard)
    if not via:
                                                                  
        _hist.add(out, "failed", cfg, app=cls, raw=spoken,
                  note=(err or "no insert path")[:120])
        return ((err or "SKIP (no insert path — wtype/wl-copy missing)")
                + KEPT_HINT)
    _hist.add(out, "inserted", cfg, app=cls, via=via, raw=spoken)
    sent = False
    if send:
        sent = _input(guard, "key", "enter", cfg).startswith("KEY")
    _seen(cls, data=data)
    tag = "DICTATED" if via == "wordink" else "INSERTED"
    if via == "paste":
        tag += " (paste)"
    if sent:
        tag += " +sent"
    return f"{tag}: {out.replace(chr(10), ' ')[:140]}"


def retry(rec: dict, cfg: dict, guard=None) -> str:
    from . import dictate_history as _hist
    out = rec.get("text") or ""
    if not out.strip():
        return "SKIP (nothing to type)"
    win = _focused(None)
    cls = win.get("class") or ""
    if is_terminal(cls, cfg):
        from . import tools
        if tools.denied(out):
            return "REFUSED (denylisted command)"
        out = collapse_newlines(out)
    if guard is None:
        guard = cua_safety.Guard(cfg)
    via, err = insert(out, cfg, guard)
    if not via:
        return (err or "SKIP (no insert path — wtype/wl-copy missing)")\
            + KEPT_HINT
    _hist.mark(rec.get("ts", ""), "inserted")
    return f"INSERTED: {out.replace(chr(10), ' ')[:140]}"


def copy_to_clipboard(text: str, timeout: float = 5, runner=None) -> bool:
    import shutil
    if runner is not None:
        rc, _ = runner(["wl-copy"], timeout=timeout, data=text.encode())
        return rc == 0
    if not shutil.which("wl-copy"):
        return False
    try:
        r = subprocess.run(["wl-copy"], input=text.encode(),
                           capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0
