import base64
import pathlib
import re
import time

from . import bgwriter, cancel, framing, grounding, policy
from . import delivery as _delivery
from . import state as _state


MAX_STEPS = 8
MAX_ERRORS = 2


MAX_DONE_NUDGES = 1

MAX_EMPTY_NUDGES = 1


MAX_SECONDS = 600
MAX_USD = 0.0
MAX_IMAGES = 3


_SCREEN_CHANGING = {"click", "move", "type_text", "key", "launch",
                    "focus", "tab", "close", "workspace", "move_window",
                    "shell", "fill", "post_send"}


DRY_RUN_NOTE = ("Dry run, nothing was clicked or typed ([cua] dry_run "
                "is on): ")


def _dry_run_note(steps: list) -> str:
    if any(str(st.get("result", "")).startswith("DRYRUN") for st in steps):
        return DRY_RUN_NOTE
    return ""


def _gate(name: str, arg: str, cfg: dict, confirm,
          state=None, batch=(), ctx=None) -> str | None:
    return policy.gate(name, arg, cfg, confirm, state=state,
                       batch=batch, ctx=ctx)


def run_act_loop(task: str, cfg: dict, state=None,
                 harness: dict | None = None, confirm=None,
                 initial_image: str | None = None,
                 interrupted=None,
                 steps_out: list | None = None,
                 ask=None, *, user_request: str = "", lang: str = "",
                 out_dir: str | None = None) -> str:
    from . import brain, actloop
    import os as _os
    if out_dir is None:
        out_dir = _os.environ.get("WISP_OUT_DIR") or None
    tenths = getattr(initial_image, "tenths", None)
    if tenths is not None:
        p = brain.provider(cfg)
        if grounding.with_ruler(cfg, p.get("model"),
                                p.get("vision", "false") == "true") is not cfg:
            initial_image = tenths or None
    return actloop.run(
        task, cfg, state, harness, confirm, initial_image, interrupted,
        steps_out, ask, user_request=user_request, lang=lang,
        out_dir=out_dir)


def _observe_dir(result: str) -> str | None:
    if not result.startswith("SHOT "):
        return None
    parent = pathlib.Path(result[5:].strip()).parent
    from . import record
    if record._TURN_RE.match(parent.name):
        return str(parent)
    return None


def _aim(name: str, arg: str, cfg: dict, guard, state):
    if name not in ("click", "move") or\
            (cfg or {}).get("screen", {}).get("dom_page"):
        return arg, None, None
    from .tools import system as _sys
    if _XY_ARG.match(arg or ""):


        xy = _sys._parse_xy(arg)
        if xy is None:
            return arg, None, None
        tgt = grounding.Target(xy[0], xy[1], "global", 1.0, "model",
                               label="")
        _announce(state, tgt, name=name, cfg=cfg)
        return arg, tgt, None
    if guard.preflight(name):
        return arg, None, None
    try:
        tgt = grounding.ground_target(arg, cfg)
    except grounding.GroundRefused as e:
        grounding.emit_target(state, None)
        return arg, None, (f"REFUSED (could not ground {arg[:60]!r}: "
                           f"{e.reason or e.code})")
    _announce(state, tgt, name=name, cfg=cfg, label=arg[:40])
    return f"{tgt.x},{tgt.y}@logical", tgt, None


_XY_ARG = re.compile(r"^\s*-?\d+\s*,\s*-?\d+\s*(@logical)?\s*$")


def _announce(state, tgt, name: str = "", cfg: dict | None = None,
              label: str = "") -> None:
    if state is None or not callable(getattr(state, "emit_event", None)):
        return
    win = ""
    try:
        from . import platform
        w = platform.active_window() or {}
        win = w.get("title") or w.get("class") or ""
    except (ImportError, AttributeError, OSError, RuntimeError,
            TypeError):
        pass


    grounding.emit_target(state, "aim", tgt, window=win, label=label,
                          delivery=_delivery.planned(name, cfg))


def _aimed_done(state, name: str, tgt, result: str,
                delivery: str = "") -> None:
    if tgt is None or name not in ("click", "move"):
        return
    if name == "click" and result.startswith("CLICKED"):
        grounding.emit_target(state, "click", tgt, delivery=delivery)
        grounding.emit_target(state, "done", tgt, delivery=delivery)
    elif not result.startswith(("GUIDE", "MOVED", "MOVE-GUIDE")):
        grounding.emit_target(state, None)


def _tool_status(result: str) -> str:
    return _state.result_status(result)


def _publish(state, task: str, steps: list) -> None:
    if state is None:
        return
    try:
        recent = [f"{s['tool']} {s['arg'][:40]} → {s['result'][:60]}"
                  for s in steps[-4:]]
        state.transition("acting",
                         result=f"act step {len(steps)}: "
                                f"{steps[-1]['tool']}" if steps else "act",
                         steps=recent)
    except Exception:
        pass


def _last(steps: list) -> str:
    return "; ".join(f"{s['tool']}→{s['result']}" for s in steps[-3:])


def _limit(cfg: dict | None, key: str, default: int) -> int:
    raw = ((cfg or {}).get("agents") or {}).get(key)
    try:
        return int(raw) if raw not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _limit_f(cfg: dict | None, key: str, default: float) -> float:
    raw = ((cfg or {}).get("agents") or {}).get(key)
    try:
        return float(raw) if raw not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _budget_abort(state, task: str, steps: list, why: str) -> str:
    _state.action_add(state, "act", f"run: {task[:60]}",
                      status="failed", reason="budget",
                      target=_last(steps)[:160])
    return f"ABORTED ({why}): {_last(steps)}"


def _prev_turn(state=None, cfg=None) -> str:
    if ((cfg or {}).get("dev") or {}).get("run_id"):
        return ""
    try:
        from . import session
        focus = getattr(state, "focus", None)
        app = focus.get("app", "") if isinstance(focus, dict) else None
        last = session.tail(1, app=app)
        txt = session.as_text(last) if last else ""
    except (ImportError, AttributeError, OSError, TypeError,
            ValueError):
        return ""
    if not txt:
        return ""


    body, _ = framing.clean(txt, 400)
    return framing.data_block(
        "previous turn", "What happened on this app's last turn.",
        body, source="the previous turn")


def _verify_hint(name: str, arg: str, result: str, cfg: dict) -> str:
    if not result or result.startswith(
            ("ERROR", "SKIP", "REFUS", "FAIL", "DRYRUN", "GUIDE",
             "MOVE", "NO_ANSWER", "HANDED")):
        return ""
    if name == "click" and result.startswith("CLICKED ")\
            and (cfg or {}).get("screen", {}).get("dom_page"):
        hit = result[len("CLICKED "):].strip()
        want = (arg or "").strip().strip("'\"").lower()
        if want and hit and want not in hit.lower()\
                and hit.lower() not in want:
            return (f" — verify FAILED: aimed at {want!r}, hit "
                    f"{hit[:40]!r}; re-aim and click again rather "
                    "than continuing")
    if name in _SCREEN_CHANGING:
        return (" — screen changed; verify the step landed on the "
                "next screenshot before planning the next pointer "
                "action")
    return ""


_CUA_TOOLS = {"click": "click", "move": "move_cursor"}


_RECORD_SEED = _SCREEN_CHANGING | {"scroll", "mcp_call"}


def _record_step(step: dict, name: str, tool_arg: str, dispatched_at,
                 rec, cfg: dict | None, mono=None) -> None:
    if name not in _RECORD_SEED:
        return
    step["turn_dir"] = None
    step["verdict"] = "not_recorded"
    hit = None
    if rec is not None and rec.active and dispatched_at is not None\
            and name in _CUA_TOOLS\
            and not (cfg or {}).get("screen", {}).get("dom_page")\
            and (cfg or {}).get("pointer", {}).get("mode") in ("drive", "auto"):
        try:


            if _delivery.resolve_backend(cfg, name) == "cua":
                rec.touch()
                from .tools import system as _sys
                xy = _sys._parse_xy(tool_arg)
                hit = rec.match_turn(_CUA_TOOLS[name],
                                     *(xy or (None, None)),
                                     since=dispatched_at,
                                     since_mono=mono)
        except Exception:
            hit = None
        if hit:
            d, action = hit
            truth = action.get("action_truth") or {}
            step["turn_dir"] = str(d)
            step["action_truth"] = truth
            step["route"] = truth.get("route")
            step["transport"] = truth.get("transport")
            step.pop("verdict", None)
    _rec_turn(name, step)


def _rec_turn(name: str, step: dict) -> None:
    from . import trace as _trace
    truth = step.get("action_truth") or {}
    try:
        _trace.emit(_trace.current(), "record_turn", "rec", {
            "tool": name, "turn_dir": step.get("turn_dir"),
            "effect": truth.get("effect"),
            "route": truth.get("route"),
            "transport": truth.get("transport"),
            "verdict": step.get("verdict")})
    except Exception:
        pass


def _run_verify(step: dict, name: str, arg: str, tool_arg: str, tgt,
                cfg: dict | None) -> dict | None:
    if name == "observe":


        return None
    if not step.get("turn_dir"):
        return None
    try:
        from . import verify as _verify
        return _verify.verdict(step, name=name, arg=arg,
                               tool_arg=tool_arg, tgt=tgt, cfg=cfg)
    except cancel.Cancelled:
        return None
    except Exception as e:
        return {"verdict": "unverifiable", "source": "none",
                "corroborated": False,
                "evidence": str(step["turn_dir"]),
                "detail": f"verify error: {e}"[:200]}


def _terminal_verify(steps: list, cfg: dict | None) -> None:
    if cancel.is_cancelled():
        return
    last = next((s for s in reversed(steps)
                 if s.get("tool") in _RECORD_SEED), None)
    if last is None:
        return
    if not last.get("turn_dir") or last.get("verdict") == "not_recorded":
        return
    vd0 = last.get("verify") if isinstance(last.get("verify"), dict)\
        else {}
    if vd0.get("verdict") in ("suppressed", "refused"):
        return
    try:
        from . import verify as _verify
        vd = _verify.terminal_verdict(last, cfg=cfg)
    except cancel.Cancelled:
        return
    except Exception:
        return
    if vd is not None:
        last["verdict"] = vd["verdict"]
        last["verify"] = vd


def _record_traj(task: str, harness: dict | None, steps: list, out: str,
                 cfg: dict | None, recorder=None) -> None:


    if not steps:
        return
    from . import trajectories
    snap = [dict(s) for s in steps]
    record = trajectories.record
    pack = (f"packs/{recorder.turn}"
            if recorder is not None and recorder.started else None)

    def write():
        record(task, _app(harness), snap, out, surface=_surface(cfg),
               pack=pack)


        from . import grader
        grader.grade(task, snap, out, cfg or {})
    bgwriter.submit(write)


def _write_pack(recorder, task: str, steps: list, cfg: dict | None,
                was_recorded: bool, out) -> None:
    from . import packs
    now = time.time()
    transcript = []
    if task:
        transcript.append({"role": "user", "text": task})
    for s in steps:
        if s.get("tool") == "ask_user" and s.get("arg"):
            transcript.append({"ts": now, "role": "wisp",
                               "text": s["arg"]})
    if isinstance(out, str) and out.strip():
        transcript.append({"ts": now, "role": "wisp", "text": out})
    packs.write(recorder.turn, steps, cfg=cfg,
                rec_dir=recorder.dir, recorded=was_recorded,
                transcript=transcript,
                session=getattr(recorder, "session", "wisp") or "wisp")


def _app(harness: dict | None) -> str:
    try:
        from . import platform
        return platform.active_window().get("class", "")
    except (ImportError, AttributeError, OSError, RuntimeError,
            TypeError):
        return ""


def _surface(cfg: dict | None) -> str:
    if (cfg or {}).get("screen", {}).get("dom_page"):
        return "browser-dom"
    if (cfg or {}).get("pointer", {}).get("mode") == "guide":
        return "desktop-guide"
    return "desktop"


_VERIFY_DONE_NUDGE = ("Before reporting done, check this fresh screenshot "
                      "against the request. If it shows the task "
                      "finished, reply with the outcome; if not, continue "
                      "with a tool call, or reply with what actually "
                      "happened.")
_HARD_TAIL = " — hard stop: do not do this another way; tell the user"

_BLOCKED_PREFIX = ("SKIP", "REFUS", "ERROR", "FAIL", "BLOCKED")


def _blocked(result: str) -> bool:
    return str(result or "").startswith(_BLOCKED_PREFIX)


def _same_word(a: str, b: str) -> bool:


    return a == b or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5])


_REFUSED_PREFIX = ("ERROR", "REFUS", "FAIL", "BLOCKED")


def _refused(step: dict) -> bool:
    return str(step.get("result") or "").startswith(_REFUSED_PREFIX)


def _last_refused(steps: list) -> bool:
    last = next((s for s in reversed(steps)
                 if s.get("tool") in _SCREEN_CHANGING), None)
    return last is not None and _refused(last)


_ADMITS_RE = re.compile(
    r"\b(can(?:no|')t|could(?: not|n't)|unable to|(?:not|n't) able to"
    r"|did(?: not|n't)|failed to|not done|refused|denied|not allowed)\b", re.I)


def admits_failure(result: str) -> bool:
    return bool(_ADMITS_RE.search(
        str(result or "").replace("\u2019", "'")))


def _attempted_line(steps: list, why: str) -> str:
    last = next((s for s in reversed(steps)
                 if s.get("tool") in _SCREEN_CHANGING), None)
    if last is not None and _refused(last):
        return (f"I attempted the {last['tool']}, but it was refused, "
                "so it is not done.")
    return f"I could not confirm that worked \u2014 {why}."


def _unsupported_done(task: str, steps: list,
                      start_focus: str = "") -> "str | None":
    from .goals import _tokens as _words
    last = next((s for s in reversed(steps)
                 if s.get("tool") in _SCREEN_CHANGING), None)
    if last is None:
        return None
    result = str(last.get("result") or "")


    missed = (not last.get("turn_dir")
              and (last.get("verify") or {}).get("verdict") == "missed")
    if missed or "verify FAILED" in result:
        return f"the last step ({last['tool']}) failed verification"
    if last["tool"] == "tab" and result.startswith("SKIP"):
        return "the tab switch was skipped: " + result[len("SKIP"):].strip(" ()")
    if last["tool"] in ("launch", "focus") and result.startswith("FOCUSED"):
        cls = result.partition("->")[2].split(" (")[0].strip()
        from . import config as _config
        from .tools import desktop as _desktop
        task_words = _words(task)
        service_roles = {_desktop._resolve_service_role(w)
                         for w in task_words} & set(_config.WEB_DEFAULTS)
        focused = cls or result[len("FOCUSED"):].split(" (")[0].strip()
        if focused.lower() in _desktop._BROWSER_CLASSES and service_roles:
            return (f"{last['tool']} only focused a browser; the service "
                    "destination needs a tab switch or URL confirmation")


        if start_focus and start_focus.lower() != cls.lower():
            return None
        arg_words = _words(last.get("arg"))
        alias_words = {_desktop._resolve_service_role(w) for w in arg_words}
        task_words = _words(task) | {_desktop._resolve_service_role(w)
                                     for w in _words(task)}
        named = arg_words | alias_words | _words(cls)
        if not any(_same_word(a, b) for a in task_words for b in named):
            return (f"{last['tool']} only refocused "
                    f"{(last.get('arg') or cls).strip()}, which the "
                    "request did not name")
    return None


_GUIDE_RE = re.compile(r"(?:GUIDE|MOVE-GUIDE|CLICKED|MOVED)\((-?\d+),"
                       r"(-?\d+)\)")


def _publish_guide(state, name: str, arg: str, result: str) -> None:
    if state is None or name not in ("click", "move"):
        return
    m = _GUIDE_RE.search(result)
    if not m:
        return
    try:
        state.transition("acting", guide={
            "x": int(m.group(1)), "y": int(m.group(2)),
            "label": arg[:40] if arg and not _GUIDE_RE.match(arg) else "",
            "mode": "drive" if result.startswith(("CLICKED", "MOVED"))
                    else "guide",
            "seq": len(state.steps or []) + 1})
    except (ImportError, AttributeError, TypeError, ValueError):
        pass


def _img_dims(b64: str) -> tuple | None:
    import struct
    try:
        raw = base64.b64decode(b64[:520])
    except (ValueError, TypeError):
        return None
    if raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR":
        return struct.unpack(">II", raw[16:24])
    if raw[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xFF:
                i += 1
                continue
            m = raw[i + 1]
            if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                     0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", raw[i + 5:i + 9])
                return w, h
            if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7:
                i += 2
                continue
            i += 2 + struct.unpack(">H", raw[i + 2:i + 4])[0]
    return None


def _attach_image(messages: list, path: str, cfg: dict | None = None,
                  why: str = "", coords: bool = True,
                  norm: bool = False) -> None:
    from .tools.system import model_image
    url = model_image(path)
    if not url:
        return
    b64 = url.split(",", 1)[1]
    dims = _img_dims(b64)

    kept = 0
    for m in reversed(messages):
        c = m.get("content")
        if isinstance(c, list):
            imgs = [p for p in c if p.get("type") == "image_url"]
            if imgs:
                kept += 1
                if kept >= MAX_IMAGES:
                    m["content"] = [p for p in c
                                    if p.get("type") != "image_url"]
    caption = (f"{why} — " if why else "")
    if coords and norm and dims:
        caption += ("current screen (click/move x,y run from 0 to 1000 "
                    "across and down this image")
    elif coords:
        caption += (f"current screen ({dims[0]}x{dims[1]} px — "
                    "click/move x,y use these pixels"
                    if dims else "current screen")
    elif norm and dims:
        caption += ("observed frame (inspect only; click/move do NOT use "
                    "points from it")
    else:
        caption += (f"observed frame ({dims[0]}x{dims[1]} px — inspect "
                    "only; click/move do NOT use these pixels"
                    if dims else "observed frame")
    if dims and coords\
            and (cfg or {}).get("screen", {}).get("dom_page"):
        els = (cfg or {})["screen"].get("dom_els") or []
        if els:
            caption += "; elements: " + "; ".join(els)
        else:
            caption += ("; elements are labeled with id and center "
                        "(x,y)")
    caption += "):" if dims else ":"
    messages.append({"role": "user", "content": [
        {"type": "text", "text": caption},
        {"type": "image_url", "image_url": {"url": url}}]})
