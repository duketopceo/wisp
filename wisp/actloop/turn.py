import dataclasses
import json
import queue
import secrets
import threading
import time

from .. import browser_proof, cancel, commands, policy, send, settle, tools
from .. import state as _state
from . import progress, proof, prompt, repeat, watch

MAX_TURNS = 6
FIRST_TOKEN_S = 8.0
MAX_TOKENS = 400
SETTLE_S = 1.5
SCREEN_UNCHANGED = (
    "[screen unchanged: pixels, focus, and title match the last image you "
    "saw; its coordinates are still current]")
_ENTER = ("enter", "return", "kp_enter")


def _num(cfg, key, default, cast=float):
    raw = ((cfg or {}).get("act") or {}).get(key)
    try:
        return cast(raw) if raw not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _sig_tool(cmd):
    v, a = cmd.verb, cmd.args
    if v in ("wait", "say", "done"):
        return None
    table = {
        "click": lambda: ("click", f"{a['x']},{a['y']}")
        if a["button"] == "left" and a["count"] == 1 else None,
        "type": lambda: ("type_text", a["text"]),
        "press": lambda: ("key", a["key"]),
        "open": lambda: ("launch", a["target"]),
        "scroll": lambda: ("scroll", _scroll_arg(a)),
        "inspect": lambda: ("observe", f"{a['x']},{a['y']},"
                            f"{a['x'] + a['w']},{a['y'] + a['h']}"),
        "press_el": lambda: ("press_el", f"#{a['el']}"),
        "type_el": lambda: ("type_el", f"#{a['el']} {a['text']}"),
        "focus_el": lambda: ("focus_el", f"#{a['el']}"),
        "browser": lambda: ("browser", a.get("arg")),
    }
    fn = table.get(v)
    got = fn() if fn else None
    if got is None or got[1] is None or got[0] not in tools.REGISTRY:
        return None
    return got


def _scroll_arg(a):
    if a["dy"] == 0:
        return None
    return f"{'down' if a['dy'] > 0 else 'up'} {abs(a['dy'])}"


_POINTS = (("x", "y"), ("x1", "y1"), ("x2", "y2"))
_AIMED = ("click", "press_el", "scroll", "type_el", "focus_el")


def _in_pixels(item, dims):
    from .. import grounding
    args = getattr(item, "args", None) or {}
    out = dict(args)
    for kx, ky in _POINTS:
        if kx not in args:
            continue
        if dims is None:
            return commands.Rejected(item.raw, prompt.NO_IMAGE)
        at = grounding.norm1000_to_px(args[kx], args[ky], *dims)
        if at is None:
            return commands.Rejected(item.raw, prompt.OUT_OF_RANGE)
        out[kx], out[ky] = at
    for i, key in enumerate(("w", "h")):
        if key in args:
            out[key] = max(1, round(args[key] * dims[i] / 1000))
    return dataclasses.replace(item, args=out) if out != args else item


def _targets(cmd, tgt, table) -> tuple:
    if tgt is not None:
        return (progress.around(int(tgt.x), int(tgt.y)),)
    el = cmd.args.get("el")
    if el is not None:
        for row in getattr(table, "rows", None) or ():
            if getattr(row, "n", None) == el:
                return (tuple(int(v) for v in row.rect),)
    return ()


def _needs_settle(cmd) -> bool:
    return cmd.verb in ("click", "press_el", "open") or (
        cmd.verb == "press" and str(cmd.args.get("key", "")).lower()
        in _ENTER)


class _Abandon(Exception):


    pass


class _Stream(threading.Thread):

    def __init__(self, stream, messages, cfg, parser, turn_id, kw):
        super().__init__(daemon=True)
        self.stream, self.messages, self.cfg = stream, messages, cfg
        self.parser, self.turn_id, self.kw = parser, turn_id, kw
        self.finished = threading.Event()
        self.error = None
        self.abandon = False
        self.started_text = False

    def _delta(self, text):
        if self.abandon:
            raise _Abandon()
        self.started_text = self.started_text or bool(text)
        self.parser.feed(text)

    def run(self):
        try:
            from .. import trace
            trace.set_turn(self.turn_id)
            res = self.stream(self.messages, self.cfg,
                              on_delta=self._delta, timeout=60, **self.kw)
            if not self.abandon:
                self.parser.finish((res or {}).get("content") or "")
        except BaseException as e:                                     
            self.error = e
        finally:
            self.finished.set()


def run(task: str, cfg: dict, state=None, harness: dict | None = None,
        confirm=None, initial_image: str | None = None, interrupted=None,
        steps_out: list | None = None, ask=None, *, user_request: str = "",
        lang: str = "", out_dir: str | None = None,
        _stream=None, _frame=None, _sleep=None, _clock=None, _table=None, _decider=None,
        _probe=None, _proof=None):
    from .. import act, brain, goals as _goals
    stream = _stream or brain.chat_stream
    frame = _frame or (lambda: settle.grim_frame())
    sleep = _sleep or time.sleep
    clock = _clock or time.monotonic
    probe = _probe or (None if _frame else progress.Probe())
    steps = steps_out if steps_out is not None else []
    if steps_out is not None:
        steps_out.clear()
    max_steps = _num(cfg, "act_max_steps", act.MAX_STEPS, int)
    max_errors = _num(cfg, "act_max_errors", act.MAX_ERRORS, int)
    eng = None
    try:
        from .. import engine_core
        eng = engine_core.open_session(
            task, max_turns=MAX_TURNS, max_steps=max_steps,
            max_errors=max_errors)
    except Exception:
        eng = None
    try:
        if _decider is None:
            from .. import decide as _decider
        result = _run(act, brain, _goals, stream, frame, sleep, clock,
                      _table, task, cfg, state, harness, confirm,
                      initial_image, interrupted, steps, ask, user_request,
                      lang, out_dir, _decider, probe, _proof, engine=eng,
                      signature_frame=_frame)
        if eng is not None:
            try:
                outcome, summary = _receipt_outcome(result)
                receipt = eng.finish(outcome, summary)
                _emit_receipt(receipt)
            except Exception as e:
                _emit_engine_degraded(e)
        return result
    except BaseException:
        if eng is not None:
            try:
                eng.finish("failed", "engine adapter aborted")
            except Exception:
                pass
        raise
    finally:
        if eng is not None:
            try:
                eng.close()
            except Exception:
                pass
        try:
            send.release_all()
        except Exception:                                                   
            pass


def _receipt_outcome(result) -> tuple[str, str]:
    text = str(result or "").strip()
    prefix = text.split(" ", 1)[0].strip("(").upper()
    outcome = {
        "ACTED": "completed",
        "UNPROVEN": "unproven",
        "INTERRUPTED": "interrupted",
        "ABORTED": "failed",
        "STALLED": "failed",
    }.get(prefix, "failed")
    if outcome == "failed" and (
            text.startswith("budget:") or "max " in text[:120]):
        outcome = "limit"
    return outcome, text[:500]


def _emit_receipt(receipt: dict) -> None:
    from .. import trace as _trace
    _trace.emit(_trace.current(), "engine_receipt", "engine",
                {"receipt": receipt})


def _emit_engine_degraded(error) -> None:
    try:
        from .. import trace as _trace
        _trace.emit(_trace.current(), "engine_degraded", "engine",
                    {"reason": f"{type(error).__name__}: {error}"[:300]})
    except Exception:
        pass


def _run(act, brain, _goals, stream, frame, sleep, clock, table_fn, task, cfg,
         state, harness, confirm, initial_image, interrupted, steps, ask,
         user_request, lang, out_dir, dec, probe, reader, engine=None,
         signature_frame=None):
    import os as _os
    from .. import (act_guards, bgwriter, cua_safety, framing, grounding,
                    ledger, realinput)
    from .. import lang as _lang
    if out_dir is None:
        out_dir = _os.environ.get("WISP_OUT_DIR") or None
    p = brain.provider(cfg)
    vision = p.get("vision", "false") == "true"
    cfg = grounding.with_ruler(cfg, p.get("model"), vision)
    from .. import context as _ctx
    focus = _ctx.snapshot(cfg)
    goal_txt = _goals.context_text()
    prev_txt = act._prev_turn(state, cfg)
    task_text = "\n\n".join(t for t in (goal_txt, prev_txt, task) if t)

    initial_sig = getattr(initial_image, "sig", None)
    if not initial_image and vision:
        shot = tools.run("screenshot", "", cfg, harness)
        from .. import screen_state as _ss
        if _ss.is_unavailable(shot):
            return shot
        if shot.startswith("SHOT "):
            from .. import stage_capture
            import pathlib as _pl
            from ..tools.system import model_image
            path = _pl.Path(shot[5:].strip())
            initial_sig = stage_capture.take_capture_signature(path)
            initial_image = model_image(path)

    dims = act._img_dims(initial_image.split(",", 1)[-1])\
        if vision and initial_image else None
    norm = vision and bool(dims or not initial_image)\
        and grounding.model_wants_norm1000(p.get("model"))\
        and not (cfg or {}).get("screen", {}).get("dom_page")
    browser_on = tools.browser.enabled(cfg)
    tools.browser.forget_dom()
    system = _lang.with_reply_rule(prompt.system(norm, browser_on), lang)
    if focus:
        system += "\n\n" + focus
    if out_dir:
        from .. import job_memory
        system += "\n\n" + job_memory.MEMORY_TRIGGER
    messages = [{"role": "system", "content": system}]
    max_steps = act._limit(cfg, "act_max_steps", act.MAX_STEPS)
    max_errors = act._limit(cfg, "act_max_errors", act.MAX_ERRORS)
    max_seconds = act._limit_f(cfg, "act_max_seconds", act.MAX_SECONDS)
    max_usd = act._limit_f(cfg, "act_max_usd", act.MAX_USD)
    settle_s = _num(cfg, "settle_s", SETTLE_S)
    stream_kw = {"first_token_s": _num(cfg, "first_token_s", FIRST_TOKEN_S),
                 "max_tokens": _num(cfg, "max_tokens", MAX_TOKENS, int)}
    t0 = time.monotonic()
    spend0 = ledger.session_totals().get("cost", 0.0) if max_usd > 0 else 0.0
    if max_seconds > 0:
        for _fn in (confirm, ask):
            if callable(_fn):
                try:
                    _fn._run_deadline = t0 + max_seconds
                except (AttributeError, TypeError):
                    pass
    bgwriter.configure(cfg)

    def user_stop() -> bool:
        return bool(interrupted and interrupted()) or realinput.yielded()

    def stopped() -> bool:
        return cancel.is_cancelled() or user_stop()

    def budget_hit() -> str:
        if max_seconds > 0 and time.monotonic() - t0 >= max_seconds:
            return f"budget: >{max_seconds:g}s"
        if max_usd > 0 and ledger.session_totals().get(
                "cost", 0.0) - spend0 >= max_usd:
            return f"budget: spend >${max_usd:g}"
        return ""

    watch_mode = realinput.begin(cfg)
    out = None
    want_traj = False
    from .. import trace as _trace
    try:
        _trace.emit(_trace.current(), "yield_watch", "cua",
                    {"mode": watch_mode})
    except (ImportError, AttributeError, TypeError):
        pass
    guard = cua_safety.Guard(cfg, state=state, interrupted=user_stop)
    route_guards = act_guards.RunGuards(task, user_request, cfg)
    gate_ctx = policy.gate_ctx()
    early_on = watch.early_done_on(cfg)
    replan_armed = watch.replan_armed(cfg, dec)
    replan_drops = {"n": 0}                                             
    if watch.risk_check_on(cfg):
        def _risk(name, arg):
            url = watch.shot_url(lambda: tools.run(
                "screenshot", "", cfg, harness)) if vision else None
            v = dec.risk(st.get("table_text", ""), cfg, frame=url,
                         goal=task, step=f"{name} {arg}"[:200])
            return v.p if getattr(v, "ok", False) else 1.0
        gate_ctx["risk_fn"] = _risk
    from .. import record as _rec
    recorder = _rec.begin(_trace.current())
    start_focus = str((getattr(state, "focus", None) or {}).get("app") or "")

    st = {"errors": 0, "dirty": not initial_image, "dirty_step": "",
          "hard": False, "verify_used": False, "done_nudges": 0,
          "empty_nudges": 0, "table_text": "", "early_failed": False,
          "stale": False, "mark": None, "dims": dims,
          "sent_sig": initial_sig, "shot_msg": None}
    tracker = repeat.Tracker()
    moved = progress.Guard(probe)
    feedback: list = []
    proving = proof.Proof(task, user_request, reader or proof.Reader(cfg))
    eng = engine
    browser_seen = False

    def _window_obs():
        tbl = st["table_text"]
        return {
            "id": f"win-{secrets.token_hex(8)}", "source": "window",
            "partial": not bool(tbl), "title": "", "app": "",
            "lines": list(tbl.splitlines())[:4000], "fixed": [],
            "terminal": [], "fields": [],
            "hidden_child_exposed": False,
        }

    def _eng_call(name, *args):
        nonlocal eng
        if eng is None:
            return None
        try:
            return getattr(eng, name)(*args)
        except Exception as e:
            eng = None
            _emit_engine_degraded(e)
            return None

    def _has_image(message):
        content = message.get("content") if isinstance(message, dict) else None
        return isinstance(content, list) and any(
            isinstance(part, dict) and part.get("type") == "image_url"
            for part in content)

    def _baseline_present():
        base = st.get("shot_msg")
        return bool(base) and any(m is base for m in messages) and _has_image(base)

    def attach_shot(why="", first=False, force=False):
        base_sig = st.get("sent_sig")
        if (vision and not force and isinstance(base_sig, tuple)
                and len(base_sig) == 2 and _baseline_present()):
            from .. import stage_capture
            current = stage_capture.screen_identity()
            sig = (stage_capture.screen_signature(signature_frame)
                   if current == base_sig[1] else None)
            if sig is not None and sig == base_sig:
                messages.append({"role": "user", "content": SCREEN_UNCHANGED})
                st["dirty"] = False
                st["stale"] = False
                ident = sig[1]
                try:
                    _trace.emit(_trace.current(), "screen_capture_skipped",
                                "act", {"reason": "unchanged",
                                        "frame": sig[0],
                                        "app": (ident[1]
                                                if len(ident) > 1 else ""),
                                        "title": (ident[2]
                                                  if len(ident) > 2 else ""),
                                        "why": why})
                except Exception:
                    pass
                return "SKIP (screen unchanged)"
        shot = tools.run("screenshot", "", cfg, harness)
        if vision and shot.startswith("SHOT "):
            from .. import stage_capture
            path = shot[5:].strip()
            shot_sig = stage_capture.take_capture_signature(path)
            seen = len(messages)
            act._attach_image(messages, path, cfg, why=why,
                              **({"norm": True} if norm else {}))
            st["dirty"] = False
            if len(messages) > seen and _has_image(messages[-1]):
                st["stale"] = False
                st["shot_msg"] = messages[-1]
                st["sent_sig"] = shot_sig
                if norm:
                    url = messages[-1]["content"][1]["image_url"]["url"]
                    st["dims"] = act._img_dims(url.split(",", 1)[1])\
                        or st["dims"]
        return shot

    def first_image_part():
        if not initial_image:
            return None
        if initial_image.startswith("data:"):
            url, b64 = initial_image, initial_image.split(",", 1)[1]
        else:
            url, b64 = (f"data:image/png;base64,{initial_image}",
                        initial_image)
        dims = act._img_dims(b64)
        if norm:
            return ("[screen image; click and scroll x,y run from 0 to 1000 "
                    "across and down it]\n\n",
                    {"type": "image_url", "image_url": {"url": url}})
        cap = (f"[screen image: {dims[0]}x{dims[1]} px; click and scroll "
               "x,y use THESE pixels]\n\n") if dims else ""
        return cap, {"type": "image_url", "image_url": {"url": url}}

    def read_table():
        if table_fn is not None:
            return table_fn() or ""
        try:
            from .. import elements, stage_capture
            seq = stage_capture.current_frame_seq()
            table = elements.read_table(seq)
                                                                    
                                                 
            st["table"] = table
            gate_ctx["element"] = table
            return table.render(seq, coords=not norm)
        except Exception:                                    
            return ""

    def fresh_table():
        if table_fn is not None:
            return table_fn() or ""
        try:
            from .. import elements, stage_capture
            seq = stage_capture.current_frame_seq()
            return elements.read_table(seq).render(seq)
        except Exception:                
            return ""

    def _marked(tgt) -> bool:
        return tgt is not None and callable(
            getattr(state, "emit_event", None))

    def run_command(cmd, reply_text, rest_blocked):
        nonlocal browser_seen
        gen = send.generation()                                         
        mapped = _sig_tool(cmd)
        if mapped is None:
            _eng_call("reject", "unknown tool")
            return None, prompt.NO_TOOL.format(verb=cmd.verb), None
        name, arg = mapped
        base = frame() if _needs_settle(cmd) else None
        box = {}
        aid = _state.action_add(state, "tool", name, target=arg,
                                undo_ref=policy.undo_ref(name, arg, cfg))
        hard_before = gate_ctx.get("hard_declined", False)
        refused = act._gate(name, arg, cfg, confirm, state=state, batch=(),
                            ctx=gate_ctx)
        hard_no = gate_ctx["hard_declined"] and not hard_before
        if refused is None:
            refused = route_guards.pre_dispatch(name, arg, steps)
        eng_pending = eng is not None
        if eng_pending:
            if refused is None:
                _eng_call("guard", True, "", False)
            else:
                stop = bool(hard_no or act._blocked(str(refused))
                            or policy.hard_stop(name, arg, cfg))
                _eng_call("guard", False, str(refused)[:200], stop)
                eng_pending = False
        tool_arg, dispatched_at, tgt, aim_mono, mono =\
            arg, None, None, None, None
        if refused is None:
            _state.action_set(state, aid, status="in_flight")
            try:
                aim_mono = time.monotonic()
                tool_arg, tgt, result = act._aim(name, arg, cfg, guard, state)
                if result is None:
                    recorder.ensure()

                    def _dispatch(_name=name, _arg=tool_arg, _tgt=tgt, _gen=gen):
                        if commands.can_change_screen(cmd.verb):
                            st["stale"] = True
                            targets = _targets(cmd, _tgt, st.get("table"))
                            old = st["mark"]
                            marks = (old[0],) if old and clock() < old[1]\
                                else ()
                            if _marked(_tgt):
                                marks += targets
                            box["before"] = moved.look(targets, marks)
                        box["shell"] = proving.before_submit(_name, _arg,
                                                             steps)
                        box["at"], box["mono"] = time.time(), time.monotonic()
                        from ..tools.system import pointer_context
                        with pointer_context(target=_tgt,
                                             user_request=user_request):
                            from .. import element_actions
                            with element_actions.use_table(
                                    st.get("table")), send.pinned(_gen):
                                return tools.run(_name, _arg, cfg,
                                                 harness)
                    result = guard.run(name, tool_arg, _dispatch)
                    dispatched_at, mono = box.get("at"), box.get("mono")
                act._aimed_done(state, name, tgt, result,
                                guard.last_delivery)
                if _marked(tgt):
                    st["mark"] = (_targets(cmd, tgt, None)[0],
                                  clock() + progress.MARK_LINGER_S)
            except cancel.Cancelled:
                _state.action_set(state, aid, status="cancelled",
                                  reason="interrupted")
                from .. import grounding
                grounding.emit_target(state, None)
                raise
            except Exception as e:                
                from .. import grounding
                grounding.emit_target(state, None)
                result = f"ERROR ({e})"
        else:
            result = refused
        if name == "browser" and result.startswith(
                ("OK (browser", "FAIL (browser", "FAIL (the browser")):
            browser_seen = True
        kw = {"status": act._tool_status(result), "reason": result}
        if guard.last_delivery and refused is None:
            kw["delivery"] = guard.last_delivery
        _state.action_set(state, aid, **kw)
        if name == "screenshot" and result.startswith("SHOT "):
            st["dirty"] = False
        elif name == "observe" and vision and result.startswith("SHOT "):
                                                                      
            act._attach_image(messages, result[5:].strip(), cfg,
                              coords=False)
        elif name in act._SCREEN_CHANGING and not result.startswith(
                ("ERROR", "SKIP", "REFUS", "DRYRUN", "FAIL", "BLOCKED")):
            st["dirty"] = True
            st["dirty_step"] = f"{name} {arg}".strip()[:60]
        step = {"tool": name, "arg": arg, "result": result,
                "reply": reply_text[:500],
                **proving.element_facts(name, arg, st.get("table")),
                **box.get("shell", {})}
        if name == "observe":
            odir = act._observe_dir(result)
            if odir:
                step["turn_dir"] = odir
        if aim_mono is not None:
            step["aim_mono"] = aim_mono
        act._record_step(step, name, tool_arg, dispatched_at, recorder, cfg,
                         mono=mono)
        if not step.get("turn_dir"):
            hint = act._verify_hint(name, arg, result, cfg)
            if hint:
                result += hint
                step["result"] = result
        vd = act._run_verify(step, name, arg, tool_arg, tgt, cfg)
        if vd is not None:
            step["verdict"], step["verify"] = vd["verdict"], vd
            result += " - verify " + json.dumps(vd, separators=(",", ":"),
                                                sort_keys=True)
            step["result"] = result
        steps.append(step)
        act._publish(state, task, steps)
        act._publish_guide(state, name, arg, result)
        if not result.endswith("declined by user)"):
            st["errors"] = st["errors"] + 1 if act._blocked(result) else 0
        if act._blocked(result):
            st["hard"] = (
                st["hard"] or hard_no or bool(policy.hard_stop(name, arg, cfg))
                or "kill switch" in result.lower())
        changed = None
        blocked = act._blocked(result)
        if (_needs_settle(cmd) and not blocked
                and not result.startswith(("ERROR", "SKIP", "DRYRUN"))):
            changed = settle.wait_changed(
                base, settle_s, frame=frame, sleep=sleep, clock=clock,
                check=lambda: cancel.check())
        before = box.get("before")
        if (before is not None and not blocked and not result.startswith(
                ("ERROR", "SKIP", "DRYRUN", "STOPPED"))):
            seen = moved.watch(
                before, 0 if _needs_settle(cmd) else progress.WAIT_S,
                progress.POLL_S, sleep=sleep, clock=clock,
                check=lambda: cancel.check())
            if result.startswith("GUIDE") or (cfg or {}).get(
                    "screen", {}).get("dom_page"):
                step["progress"] = seen.as_dict()
            else:
                moved.note(before, seen, step)
        if eng_pending:
            blocked_flag = act._blocked(result)
            changed_flag = bool(changed) or (
                name in act._SCREEN_CHANGING and not blocked_flag
                and not result.startswith(
                    ("ERROR", "SKIP", "FAIL", "REFUS", "DRYRUN", "BLOCKED")))
            _eng_call("acted", changed_flag,
                      not blocked_flag and not result.startswith("ERROR"),
                      str(result)[:200])
        if name == "browser" and eng is not None:
            dom = tools.browser.latest_dom()
            obs = (browser_proof.dom_observation(
                       f"dom-{secrets.token_hex(8)}", dom)
                   if dom else _window_obs())
            _eng_call("observe", obs)
        return step, result, changed

    def over(why):
        _goals.record_steps(steps)
        out = act._budget_abort(state, task, steps, why)
        said = proving.stopped(steps, why)
        if not said:
            return out
        _goals.close("unproven")
        return (f"UNPROVEN ({len(steps)} steps): "
                f"{act._dry_run_note(steps)}{said}")

    def no_progress():
        act._publish(state, task, steps)
        _goals.record_steps(steps)
        return f"STALLED (stuck: {progress.STOP_WHY})"

    try:
        turn = 0
        prev_changed = False
        while True:
            why = budget_hit()
            if why:
                out = over(why)
                want_traj = True
                return out
            if stopped():
                _goals.record_steps(steps)
                return "INTERRUPTED (user)"
            if moved.confirm(only_if_last=True):
                out = no_progress()
                want_traj = True
                return out
            if turn >= MAX_TURNS or len(steps) >= max_steps:
                what = (f"max {MAX_TURNS} turns" if turn >= MAX_TURNS
                        else f"max {max_steps} steps")
                out = over(what)
                want_traj = True
                return out
            first = turn == 0
            turn += 1
            if out_dir:
                from .. import job_memory
                rem = job_memory.reminder(out_dir)
                if rem:
                    messages.append({"role": "user", "content": rem})
            proving.observe(steps)
            tbl = read_table()
            st["table_text"] = tbl
            if eng is not None:
                dom = tools.browser.latest_dom() if browser_seen else None
                obs = (browser_proof.dom_observation(
                           f"dom-{secrets.token_hex(8)}", dom)
                       if dom else _window_obs())
                _eng_call("observe", obs)
                if eng is not None:
                    _eng_call("begin_turn")
            text = prompt.user_text(task_text, tbl, feedback, first)
            feedback = []
            if first:
                img = first_image_part()
                if img:
                    shot_msg = {"role": "user", "content": [
                        {"type": "text", "text": img[0] + text}, img[1]]}
                    messages.append(shot_msg)
                    if _has_image(shot_msg):
                        st["shot_msg"] = shot_msg
                else:
                    messages.append({"role": "user", "content": text})
            else:
                messages.append({"role": "user", "content": text})
                if vision and (st["dirty"] or st["stale"]):
                    attach_shot(why="after your last commands")
            if tbl and not vision:
                st["stale"] = False

            ed = None
            if early_on and prev_changed and not st["early_failed"]:
                def _ask_done(tbl=tbl):
                    url = watch.shot_url(lambda: tools.run(
                        "screenshot", "", cfg, harness)) if vision else None
                    return dec.task_done(tbl, cfg, frame=url, goal=task)
                ed = watch.EarlyDone(_ask_done, frame()).start()
            lines, ran, rejected = [], 0, 0
            rw = watch.ReplanWatch(frame, lambda cur, lb=lines: dec.needs_replan(
                fresh_table(), cfg, frame=watch.shot_url(lambda: tools.run(
                    "screenshot", "", cfg, harness)) if vision else None,
                goal=task, step=(lb[-1] if lb else "")), clock,
                stopped=stopped, drops=replan_drops, armed=replan_armed)

            parser = commands.LineParser()
            worker = _Stream(stream, messages, cfg, parser,
                             _trace.current(), stream_kw)
            worker.start()
            changed_any = None                                     
            nochange = []                                                   
            blocked = skipping = finished = outdated = False
            browser_proven = False
            early_hit = False
            reply = ""
            empty = False
            try:
                while True:
                    if ed is not None and not (ran or finished) and ed.hit():
                        early_hit = True
                        break
                    try:
                        item = parser.queue.get(timeout=0.05)
                    except queue.Empty:
                        if worker.finished.is_set() and parser.queue.empty():
                            break
                        if stopped():
                            raise cancel.Cancelled()
                        if not skipping and rw.poll():
                            skipping = True
                            feedback.append(watch.REPLAN_FEEDBACK)
                        continue
                    if stopped():
                        raise cancel.Cancelled()
                    if isinstance(item, commands.EmptyReply):
                        empty = True
                        continue
                    if norm:
                        item = _in_pixels(item, st["dims"])
                    proving.saw(item)
                    if isinstance(item, commands.Rejected):
                        rejected += 1
                        feedback.append(item.feedback)
                        continue
                    if finished or skipping:
                        feedback.append(prompt.SKIPPED_AFTER_FAIL.format(
                            raw=item.raw))
                        continue
                    if rw.poll():
                        skipping = True
                        feedback.append(watch.REPLAN_FEEDBACK)
                        feedback.append(prompt.SKIPPED_AFTER_FAIL.format(
                            raw=item.raw))
                        continue
                    reply += item.raw + "\n"
                    if item.verb == "say":
                        continue
                    if item.verb == "wait":
                        end = clock() + item.args["ms"] / 1000.0
                        while clock() < end and not stopped():
                            sleep(min(0.1, max(0.0, end - clock())))
                        lines.append(item.raw)
                        continue
                    if item.verb == "done":
                        if outdated:
                            feedback.append(prompt.DONE_REFUSED.format(
                                why="a click before it was skipped"))
                            continue
                        if browser_seen:
                            checks, bad_kind = [], False
                            for c in (item.args.get("checks") or ()):
                                if (len(c) == 3 and c[0] == "shows"
                                        and isinstance(c[2], str)
                                        and c[2].strip()):
                                    checks.append({"kind": "browser_dom",
                                                   "text": c[2]})
                                else:
                                    bad_kind = True
                            if bad_kind or not checks:
                                feedback.append(prompt.DONE_REFUSED.format(
                                    why='browser done needs shows "text" '
                                        'from the page DOM'))
                                continue
                            verdict_proof = _eng_call("proof", checks)
                            if (not isinstance(verdict_proof, dict)
                                    or not verdict_proof.get("passed")):
                                why = (verdict_proof.get("reason")
                                       if isinstance(verdict_proof, dict)
                                       else "engine DOM proof unavailable")
                                feedback.append(prompt.DONE_REFUSED.format(
                                    why=f"browser proof: {why}"))
                                continue
                            browser_proven = True
                        elif eng is not None:
                            checks = []
                            for c in (item.args.get("checks") or ()):
                                if (len(c) == 3 and c[0] in ("shows", "gone")
                                        and isinstance(c[2], str)
                                        and c[2].strip()):
                                    checks.append({"kind": c[0],
                                                   "text": c[2]})
                            if checks:
                                _eng_call("proof", checks)
                        finished = True
                        done_cmd = item
                        continue
                    if eng is not None and item.verb not in ("say", "wait"):
                        decision = _eng_call("command", item.verb, item.args,
                                             item.raw)
                        if isinstance(decision, dict):
                            kind = decision.get("decision")
                            if kind == "reobserve":
                                outdated = True
                                feedback.append(prompt.STALE_POINTER.format(
                                    raw=item.raw))
                                continue
                            if kind == "stop":
                                skipping = True
                                feedback.append(
                                    prompt.SKIPPED_AFTER_FAIL.format(
                                        raw=item.raw))
                                continue
                    if st["stale"] and commands.needs_fresh_view(item):
                        _eng_call("reject", "stale pointer")
                        outdated = True
                        feedback.append(prompt.STALE_POINTER.format(
                            raw=item.raw))
                        continue
                    why = budget_hit()
                    if why:
                        worker.abandon = True
                        out = over(why)
                        want_traj = True
                        return out
                    if len(steps) >= max_steps:
                        _eng_call("reject", "max steps")
                        skipping = True
                        feedback.append(prompt.SKIPPED_AFTER_FAIL.format(
                            raw=item.raw))
                        continue
                    if commands.can_change_screen(item.verb)\
                            and moved.confirm():
                        worker.abandon = True
                        out = no_progress()
                        want_traj = True
                        return out
                    step, result, changed = run_command(item, reply, False)
                    if step is None:
                                                                     
                        rejected += 1
                        feedback.append(f"Rejected: {item.raw} ({result})")
                        continue
                    ran += 1
                    lines.append(item.raw)
                    if worker.finished.is_set() and parser.queue.empty():
                        rw.disarm()                                
                    else:
                        rw.dispatched()
                    if norm and item.verb in _AIMED:
                        result_text = grounding.RESULT_XY.sub("", result)
                    else:
                        result_text = result
                    feedback.append(f"{item.raw} -> {result_text[:200]}")
                    if act._blocked(result):
                        blocked = skipping = True
                        if st["hard"]:
                            feedback.append(act._HARD_TAIL.strip(" -"))
                        if st["errors"] > max_errors:
                            worker.abandon = True
                            _goals.record_steps(steps)
                            out = ("ABORTED (repeated failures): "
                                   f"{act._last(steps)}")
                            want_traj = True
                            return out
                    if changed is not None:
                        changed_any = bool(changed_any) or changed\
                            if changed_any is not None else changed
                    if changed is False:
                        nochange.append(item.raw)
                        feedback.append(prompt.NO_CHANGE.format(raw=item.raw))
                if not early_hit and ed is not None and not (ran or finished)\
                        and ed.hit():
                    early_hit = True
            except BaseException:
                worker.abandon = True
                raise
            if early_hit:
                worker.abandon = True
            worker.join(5)
            err = worker.error
                                                                      
                                              
            prev_changed = bool(ran and changed_any)\
                and not (blocked or skipping)
            if isinstance(err, cancel.Cancelled):
                _goals.record_steps(steps)
                return "INTERRUPTED (user)"
            if err is not None and not isinstance(err, _Abandon):
                if not (ran or getattr(err, "committed", False)
                        and worker.started_text):
                    raise err
                feedback.append(prompt.STREAM_FAILED.format(
                    n=ran, why=str(err)[:120]))
                finished = False                                         

            if early_hit:
                if ed.unchanged(frame()):
                    st["verify_used"] = True
                    feedback.append(proof.ASK_CHECKS)
                st["early_failed"] = True                       
                messages.append({"role": "assistant", "content":
                                 "(reply dropped: the step looked done)"})
                continue
            if finished:
                if moved.confirm():
                    out = no_progress()
                    want_traj = True
                    return out
                verdict = _handle_done(
                    act, _goals, state, task, steps, vision, st, nochange,
                    feedback, messages, attach_shot, route_guards,
                    start_focus, done_cmd, reply, proving, browser_proven)
                if verdict is not None:
                    out = verdict
                    want_traj = True
                    return out
                continue
            if empty and not ran and not rejected:
                if st["empty_nudges"] < act.MAX_EMPTY_NUDGES:
                    st["empty_nudges"] += 1
                    feedback.append(prompt.EMPTY_NUDGE)
                    continue
                act._publish(state, task, steps)
                _goals.record_steps(steps)
                want_traj = True
                out = "STALLED (the model gave no answer)"
                return out
            if reply.strip():
                messages.append({"role": "assistant",
                                 "content": reply.strip()})
            verdict = tracker.note(lines, changed_any)
            if verdict == "repeat":
                feedback.append(repeat.REPEAT_FEEDBACK)
            elif verdict == "stuck":
                act._publish(state, task, steps)
                _goals.record_steps(steps)
                want_traj = True
                out = f"STALLED (stuck: {repeat.STUCK_WHY})"
                return out
            if not (ran or rejected or lines or outdated):
                feedback.append(prompt.EMPTY_NUDGE)
    except cancel.Cancelled:
        _goals.record_steps(steps)
        return "INTERRUPTED (user)"
    finally:
        try:
            act._terminal_verify(steps, cfg)
        except Exception:                
            pass
        try:
            if want_traj and out is not None:
                act._record_traj(task, harness, steps, out, cfg, recorder)
        except Exception:                
            pass
        proving.close()
        was_recorded = recorder.started
        recorder.stop()
        try:
            act._write_pack(recorder, task, steps, cfg, was_recorded, out)
        except Exception:                
            pass
        realinput.finish()


def _handle_done(act, _goals, state, task, steps, vision, st, nochange,
                 feedback, messages, attach_shot, route_guards, start_focus,
                 done_cmd, reply, proving, browser_proven=False):
    if messages and reply.strip():
        messages.append({"role": "assistant", "content": reply.strip()})
    if nochange:
        feedback.append(prompt.DONE_REFUSED.format(
            why=f"{nochange[-1]} changed nothing on screen"))
        return None
    summary = (done_cmd.args.get("summary") or "").strip()
    if vision and st["dirty"] and st["dirty_step"] and not st["verify_used"]:
        st["verify_used"] = True
        shot = attach_shot(why=f"verify: after '{st['dirty_step']}'",
                           force=True)
        if shot.startswith("SHOT "):
            feedback.append(act._VERIFY_DONE_NUDGE)
            return None
    why = None if browser_proven else (
        act._unsupported_done(task, steps, start_focus)
        or route_guards.unverified_done(steps))
    if why and st["done_nudges"] < act.MAX_DONE_NUDGES:
        st["done_nudges"] += 1
        feedback.append(prompt.DONE_REFUSED.format(why=f"not confirmed, {why}"))
        return None
    if browser_proven:
        verdict = proof.Verdict(proof.PROVEN)
    elif why or act._last_refused(steps):
        verdict = proof.Verdict(proof.UNPROVEN,
                                act._attempted_line(steps, why))
    else:
        verdict = proving.judge(done_cmd.args.get("checks") or (), steps,
                                st.get("table"))
    if verdict.outcome == proof.RETRY:
        feedback.append(verdict.text)
        return None
    act._publish(state, task, steps)
    _goals.record_steps(steps)
    _goals.close("unproven" if verdict.outcome == proof.UNPROVEN else "done")
    prefix, said = "ACTED", summary or "done"
    if verdict.outcome == proof.UNPROVEN:
        prefix, said = "UNPROVEN", verdict.text
    elif verdict.outcome == proof.ALREADY:
        said = verdict.text
    return f"{prefix} ({len(steps)} steps): {act._dry_run_note(steps)}{said}"
