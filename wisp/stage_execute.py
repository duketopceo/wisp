"""Execute stage: dispatch the routed turn to a tool, the act loop, an
agent or a dictation insert.

Third of the four turn stages. Public names are re-exported from
wisp.pipeline.
"""
import re

from . import cancel as _cancel
from . import state as _state


def _pl():
    """wisp.pipeline, resolved late (patch targets live there)."""
    from . import pipeline
    return pipeline


_DICTATE_PREFIX = re.compile(
    r"^\s*(please\s+)?(dictate|dictation|take dictation|type this|"
    r"type|write this down|write down)[:,.\s—-]+",
    re.IGNORECASE)


def dictation_text(text: str) -> str:
    """Strip a leading dictate command prefix; keep the rest verbatim."""
    return _DICTATE_PREFIX.sub("", text, count=1).strip() or text


def execute(answers: dict, cfg: dict, harness: dict | None = None,
            detail: str = "", state=None, confirm=None,
            initial_image: str | None = None, interrupted=None,
            ask=None, lang: str = "", *, user_request: str = "") -> str:
    """Route-aware dispatch, retaining older action-payload compatibility.
    Free-text arguments come from the caller's transcript via `detail`,
    not a decision model. `initial_image` is the trigger-time
    screenshot (b64) handed to the act loop so the model sees the app
    instead of asking which one. `ask` is the in-loop question channel
    (U4) forwarded to every act-loop dispatch. `lang` is the spoken
    language when it is not English (dictation and act keep it, B23).
    `user_request` is the original human transcript, separate from decorated
    task context; omitted provenance never authorizes element-free clicks."""
    from . import agents, instant, tools

    def _run_act(task: str) -> str:
        from . import act, platform
        turn_cfg = cfg
        pointer = cfg.get("pointer", {})
        # Presence is the preference signal, not equality with the default.
        # Older generated guide entries are indistinguishable from user
        # choices, so preserve them too; never infer consent from their value.
        if "mode" not in pointer:
            mode = "auto" if platform.pointer_backend(cfg) else "guide"
            turn_cfg = {**cfg, "pointer": {**pointer, "mode": mode}}
        return act.run_act_loop(task, turn_cfg, state=state, harness=harness,
                                confirm=confirm, initial_image=initial_image,
                                interrupted=interrupted, ask=ask,
                                user_request=user_request,
                                **({"lang": lang} if lang else {}))

    def _run_instant(hit: dict) -> str:
        """An instant-grammar match runs the same way a model-chosen
        action does: policy.gate first (name floor, hard stops, tiers),
        then the bare tool. A refusal is the result; nothing bypasses."""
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
        if _state.result_status(result) == "done" \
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
    # "again" must never replay across other work: any non-instant route
    # clears the remembered instant action before it dispatches.
    if not (route == "tool" and isinstance(answers.get("instant"), dict)):
        instant.forget()
    risk = float(answers.get("risk", {}).get("score", 2))
    threshold = float(cfg.get("agent", {}).get("risk_threshold", "9"))

    # Risk gate applies to mutating work — a plain app launch or a text
    # answer is never blocked on a legacy payload's risk score.
    # dictation is self-confirming — the transcript is the user's own
    # instruction, so it skips the risk gate like launch/answer. Same for
    # a safe-tier tool pick even when the route guess was off.
    tool_choice = answers.get("tool", {}).get("choice", "")
    gated = route not in ("launch", "answer", "dictation") and \
        action not in ("launch", "answer")
    if gated and (tool_choice in ("launch", "answer")
                  or tools.risk_of(tool_choice)
                  in ("safe", "interactive")):
        gated = False
    if gated and risk > threshold:
        return f"BLOCKED (risk={risk:.2f} > {threshold})"

    # a dev-mode run drives only act/tool/launch/answer turns; any other
    # route the router picks (agent, setting, learn ...) is not run
    if (cfg or {}).get("dev", {}).get("run_id") and \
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
        # type the spoken words; a leading dictate keyword is a command
        # prefix, not content — strip it. A correction prefix
        # ('[previous attempt: ...]') is metadata, never dictated.
        # dictate.run picks the mode (spoken token > per-app
        # profile > [dictation] mode), maybe rewrites through the
        # brain, guards terminals and inserts.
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
            # launch takes the resolved app name, not the transcript
            if not app or app == "none":
                return "SKIP (launch but no app identified)"
            return tools.run("launch", app, cfg, harness)
        tier = tools.risk_of(tool_name)
        if tier == "shell":
            if cfg.get("agent", {}).get("allow_shell", "false") != "true":
                return "BLOCKED (shell tool needs allow_shell=true in config)"
            # `detail` is the raw transcript, and executing it verbatim
            # turns every
            # misroute into `sh -c "<your sentence>"`. The act loop's
            # model composes a real argv from the request instead.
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
    # U4 route fallback: a missing/garbage route for an actionable
    # request still has the transcript — hand it to the act loop
    # rather than returning a dead SKIP. Synthesized fallback tasks are
    # never promoted to human coordinate authorization.
    return _run_act(detail or app or "continue the task")


def _dispatch_status(result: str) -> str:
    """Route-level entry resolution from the dispatch result string —
    the shared classifier."""
    return _state.result_status(result)


def _lang_kw(ctx) -> dict:
    """`lang=` only for a non-English turn, so English dispatch is
    exactly as before."""
    from . import lang as _lang
    code = getattr(ctx, "lang", "")
    return {} if _lang.is_english(code) else {"lang": code}


def execute_stage(ctx) -> None:
    """Run the dispatch for this turn; sets ctx.result."""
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
        # the act loop's ask_user rides the same broker — the
        # question card is the confirm card inverted (prompt IS the
        # payload, picks only when the model offered them)
        ask = _confirm.make_ask(state, ctx.wait_for_choice, token,
                                ctx.turn, cfg)
    from . import brain as _brain
    act_img = ctx.shot_b64 if ctx.shot_b64 and \
        _brain.supports_vision(cfg) else None
    # the whole dispatch is one stream entry: in flight while route/
    # act-loop work runs, resolved by the result it returns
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
        token.cancel()   # `interrupted()` fired before the watcher
    token.check()
    if ctx.corr:
        from . import learn as _learn
        _learn.record_retry(ctx.corr["prior_ref"], result)
