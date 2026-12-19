import re

from . import cancel as _cancel
from . import state as _state


def _pl():
    from . import pipeline
    return pipeline


_DICTATE_PREFIX = re.compile(
    r"^\s*(please\s+)?(dictate|dictation|take dictation|type this|"
    r"type|write this down|write down)[:,.\s—-]+",
    re.IGNORECASE)


def dictation_text(text: str) -> str:
    return _DICTATE_PREFIX.sub("", text, count=1).strip() or text


def execute(answers: dict, cfg: dict, harness: dict | None = None,
            detail: str = "", state=None, confirm=None,
            initial_image: str | None = None, interrupted=None,
            ask=None, lang: str = "", *, user_request: str = "") -> str:
    from . import agents, instant, tools

    def _run_act(task: str) -> str:
        from . import act, platform
        turn_cfg = cfg
        pointer = cfg.get("pointer", {})
                                                                           
                                                                       
        if "mode" not in pointer:
            mode = "auto" if platform.pointer_backend(cfg) else "guide"
            turn_cfg = {**cfg, "pointer": {**pointer, "mode": mode}}
        return act.run_act_loop(task, turn_cfg, state=state, harness=harness,
                                confirm=confirm, initial_image=initial_image,
                                interrupted=interrupted, ask=ask,
                                user_request=user_request,
                                **({"lang": lang} if lang else {}))

    def _run_instant(hit: dict) -> str:
        from . import policy
        name, arg = str(hit.get("tool", "")), str(hit.get("arg", ""))
        if name not in tools.REGISTRY or tools.REGISTRY[name][0] is None:
            instant.forget()
            return f"SKIP (instant action {name!r} is not a tool)"
        refused = policy.gate(name, arg, cfg, confirm, state=state,
                              batch=(), ctx=policy.gate_ctx())
        if refused is not None:
            instant.forget()
            return refused
        result = tools.run(name, arg, cfg, harness)
        if _state.result_status(result) == "done"\
                and not result.startswith("STOPPED"):
            instant.remember(hit)
        else:
            instant.forget()
        return result

    def _run_teach() -> str:
        from . import routines
        fallback = str(getattr(state, "goal", "") or "") if state is not None else ""
        return routines.teach_routine(
            detail, cfg, confirm=confirm, ask=ask,
            fallback_task=fallback)["result"]

    route = answers.get("route", {}).get("choice")
    action = answers.get("action", {}).get("choice")
    app = answers.get("app", {}).get("choice")
                                                                        
                                                                
    if not (route == "tool" and isinstance(answers.get("instant"), dict)):
        instant.forget()
    risk = float(answers.get("risk", {}).get("score", 2))
    threshold = float(cfg.get("agent", {}).get("risk_threshold", "9"))

                                                                       
    tool_choice = answers.get("tool", {}).get("choice", "")
    gated = route not in ("launch", "answer", "dictation") and\
        action not in ("launch", "answer")
    if gated and (tool_choice in ("launch", "answer")
                  or tools.risk_of(tool_choice)
                  in ("safe", "interactive")):
        gated = False
    if gated and risk > threshold:
        return f"BLOCKED (risk={risk:.2f} > {threshold})"

                                                                        
    if (cfg or {}).get("dev", {}).get("run_id") and\
            route not in ("act", "tool", "launch", "answer"):
        return f"SKIPPED (dev run: route {route} not run)"
    if route == "clarify":
        if ask is None:
            return "SKIPPED (router off: choose an action before execution)"
        choices = {"Explain": "answer", "Act": "act", "Dictate": "dictation"}
        picked = ask("How should Wisp handle this request?",
                     ["Explain", "Act", "Dictate", "Cancel"])
        if not isinstance(picked, str) or picked not in choices:
            return "SKIPPED (no action selected)"
        route = choices[picked]
        answers["route"] = {"choice": route}
    if route == "routine":
        return _run_teach()
    if route == "agent":
        from . import agent_home, routines
        if agent_home.decode(detail) is not None:
            return agents.run_named(detail, cfg)
        if routines.parse_teach_intent(detail) is not None:
            return _run_teach()
        return agents.spawn(detail or app or "unnamed task", cfg)
    if route == "setting" and detail.startswith("voice-speed:"):
        from . import voice_settings
        return voice_settings.apply(
            detail[len("voice-speed:"):], cfg,
            turn=str(getattr(state, "turn", "") or ""))
    if route == "setting" and detail.startswith("voice-captions:"):
        from . import voice_settings
        return voice_settings.apply_captions(
            detail[len("voice-captions:"):], cfg,
            turn=str(getattr(state, "turn", "") or ""))
    if route == "setting" and detail.startswith("self:"):
        from . import selfknow
        return selfknow.run(detail[len("self:"):], cfg)
    if route == "walkthrough":
        from . import walkthrough_run
        if detail.startswith(walkthrough_run.SAVE_PREFIX):
            return walkthrough_run.save_lesson(
                detail[len(walkthrough_run.SAVE_PREFIX):].strip())
        if detail.startswith(walkthrough_run.REPLAY_PREFIX):
            return walkthrough_run.replay_lesson(
                detail[len(walkthrough_run.REPLAY_PREFIX):].strip(), cfg,
                state=state, interrupted=interrupted)
        goal, demo = walkthrough_run.split_mode(detail)
        goal, one_step = walkthrough_run.split_one_step(goal)
        resume = None
        if detail == walkthrough_run.RESUME_PREFIX:
            resume = walkthrough_run.paused()
            if resume is None:
                return ("WALKED (0 steps): there's no walkthrough to "
                        "continue.")
        return walkthrough_run.run(goal, cfg, state=state, ask=ask,
                                   image_b64=initial_image,
                                   interrupted=interrupted,
                                   demonstrate=demo, resume=resume,
                                   **({"one_step": True} if one_step
                                      else {}))
    if route == "act":
        return _run_act(detail)
    if route == "dictation":
                                                                       
                                                             
        body = re.sub(r"^\[previous attempt:[^\]]*\]\s*", "", detail)
        text_to_paste = dictation_text(body)
        from . import dictate
        return dictate.run(text_to_paste, cfg, state=state,
                           confirm=confirm,
                           **({"lang": lang} if lang else {}))
    if route == "learn":
        from . import routines
        if routines.parse_teach_intent(detail) is not None:
            return _run_teach()
        prompt = ("Author a reusable skill for this request using the "
                  "skill_manage and skill_view tools. If a skill on this "
                  "topic already exists, view it and fold improvements "
                  "in with edit; otherwise create it. Keep the SKILL.md "
                  "body concise and procedural. Request: " + detail)
        return _run_act(prompt)
    if route == "tool" and isinstance(answers.get("instant"), dict):
        return _run_instant(answers["instant"])
    if route == "tool":
        tool_name = answers.get("tool", {}).get("choice", "")
        if tool_name == "launch":
                                                                    
            if not app or app == "none":
                return "SKIP (launch but no app identified)"
            return tools.run("launch", app, cfg, harness)
        tier = tools.risk_of(tool_name)
        if tier == "shell":
            if cfg.get("agent", {}).get("allow_shell", "false") != "true":
                return "BLOCKED (shell tool needs allow_shell=true in config)"
                                                                       
                         
            return _run_act(detail)
        if tier == "mutating" and risk > threshold:
            return f"BLOCKED (tool {tool_name!r} needs confirmation)"
        if tier == "safe" or risk <= threshold:
            return tools.run(tool_name, detail, cfg, harness)
        return f"BLOCKED (tool {tool_name!r} needs confirmation)"
    if route == "launch" or action == "launch":
        if not app or app == "none":
            return "SKIP (launch route but no app identified)"
        return tools.run("launch", app, cfg, harness)
    if route == "answer" or action == "answer" or app == "none":
        return "ANSWERED"
    if action in tools.REGISTRY:
        return tools.run(action, detail, cfg, harness)
                                                                  
                                                                
    return _run_act(detail or app or "continue the task")


def _dispatch_status(result: str) -> str:
    return _state.result_status(result)


def _lang_kw(ctx) -> dict:
    from . import lang as _lang
    code = getattr(ctx, "lang", "")
    return {} if _lang.is_english(code) else {"lang": code}


def execute_stage(ctx) -> None:
    from . import trace as _trace
    pl, state, cfg, token = _pl(), ctx.state, ctx.cfg, ctx.token
    answers = ctx.answers
    state.transition("acting")
    confirm = None
    ask = None
    if ctx.wait_for_choice:
        from . import confirm as _confirm
        confirm = _confirm.make(state, ctx.wait_for_choice, token,
                                ctx.turn, cfg)
                                                             
                                                                   
        ask = _confirm.make_ask(state, ctx.wait_for_choice, token,
                                ctx.turn, cfg)
    from . import brain as _brain
    act_img = ctx.shot_b64 if ctx.shot_b64 and\
        _brain.supports_vision(cfg) else None
                                                                    
                                                           
    aid = _state.action_add(
        state, "route",
        answers.get("route", {}).get("choice")
        or answers.get("action", {}).get("choice") or "execute",
        target=ctx.detail, status="in_flight")
    try:
        result = ctx.result = pl.execute(
            answers, cfg, ctx.harness, detail=ctx.detail, state=state,
            confirm=confirm, initial_image=act_img,
            interrupted=ctx.interrupted, ask=ask,
            user_request=ctx.text,
            **_lang_kw(ctx))
    except _cancel.Cancelled:
        _state.action_set(state, aid, status="cancelled",
                          reason="interrupted")
        raise
    except Exception as e:
        _state.action_set(state, aid, status="failed",
                          reason=f"ERROR ({e})")
        raise
    _state.action_set(state, aid, status=_dispatch_status(result),
                      reason=result)
    _trace.emit(ctx.turn, "dispatch", "act",
                {"route": answers.get("route", {}).get("choice"),
                 "result": result})
    if result.startswith("INTERRUPTED"):
        token.cancel()                                             
    token.check()
    if ctx.corr:
        from . import learn as _learn
        _learn.record_retry(ctx.corr["prior_ref"], result)
