import base64                                                  
import json              
import os              
import pathlib
import re              
import shutil              
import signal              
import subprocess
import sys
import threading
import time              
import urllib.error              
import urllib.request              
from datetime import datetime, timezone              

from . import cancel as _cancel
from . import copy as _copy
from . import config, speech              
from . import errors_codes as _errors
from .stage_capture import (              
    _LEVEL_WINDOW, _SAMPLER_HZ, _SAMPLER_JOIN_S, _SPEC_WAIT_S,
    _amplitude_sampler,
    _cap_prompt, _png_b64, _record_finish, _transcribe_openai,
    active_window, capture_screen, context_stage, capture_stage,
    hypr_env, record, record_start, record_stop, discard_recording,
    screen_b64,
    speculative_context, transcribe, turn_screenshot)
from .stage_ctx import TurnCtx
from .stage_execute import (              
    _DICTATE_PREFIX, dictation_text, execute, execute_stage)
from .stage_route import (              
    fast_route, route_stage)
from .stage_speak import (              
    _end_speaking, _publish_delta, answer_text, ask_chat, log_decision,
    speak_stage)


def notify(msg: str, level: str = "info", **kw) -> None:
    from . import notify as _notify
    try:
        _notify.send(msg, level=level, **kw)
    except Exception:
        pass


def _toast_ctx(state, turn, cfg) -> dict:
    stale = False
    try:
        bus = getattr(state, "_bus", None)
        stale = bool(bus and turn and bus.current_turn() != turn)
    except Exception:
        pass
    return {"cfg": cfg, "turn": turn, "stale": stale}


def _open_log_action():
    def _open():
        from . import config
        subprocess.Popen(["xdg-open", str(config.DECISIONS)],
                         env=hypr_env(), stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
                                        
    return ("open_log", "Open log", _open)


def _publish_error(state, exc: BaseException) -> None:
    from . import errors_codes as _ec
    err = _ec.classify(exc, "internal")
    state.transition("error", error=err.public, error_code=err.code,
                     error_detail=err.detail[:500])
    from . import errlog as _errlog, report as _report
    _errlog.record(err.code, exc)
    _report.capture(err.code, exc)


def run_listen(cfg: dict, state, wait_for_choice=None,
               wav: pathlib.Path | None = None,
               interrupted=None, spans=None, turn_id=None,
               cancel=None, speculative=None,
               typed: str = "", voice_text: str = "",
               voice_lang: str = "") -> int:
    from . import bgwriter
    bgwriter.configure(cfg)
    token = cancel or _cancel.CancelToken()
    stop_watch = threading.Event()
    if interrupted is not None and cancel is None:
        def watch():
            while not stop_watch.is_set():
                if interrupted():
                    token.cancel()
                    return
                stop_watch.wait(0.02)
        threading.Thread(target=watch, daemon=True).start()
    try:
        with _cancel.bind(token):
            return _listen_turn(cfg, state, wait_for_choice, wav,
                                interrupted, spans, turn_id, token,
                                speculative, typed, voice_text, voice_lang)
    finally:
        stop_watch.set()
        if speculative is not None:
            speculative.cancel()


def _listen_turn(cfg, state, wait_for_choice, wav, interrupted, spans,
                 turn_id, token, speculative=None, typed="",
                 voice_text="", voice_lang="") -> int:
    secs = int(cfg.get("audio", {}).get("seconds", "60"))
    model = cfg.get("agent", {}).get("model", "typesafe/jev-1.13")
    from . import trace as _trace
    sp = spans or _trace.Spans()
    from . import state as _state
    if isinstance(state, _state.StateBus):
        turn = turn_id or state.begin_turn()
        _trace.set_turn(turn)
        state = state.turn(turn)
    else:
        turn = _trace.new_turn()
    sp.bind(turn)
    ctx = TurnCtx(cfg, state, wait_for_choice, wav, interrupted, sp, turn,
                  token, speculative, secs, model)
    ctx.typed = typed
    ctx.voice_text = voice_text
    ctx.voice_lang = voice_lang
    _trace.emit(turn, "listen_start", "lifecycle",
                {"seconds": secs, "model": model})
    try:
        token.check()
        if not capture_stage(ctx):
            return 0
        if not context_stage(ctx):
            return 0
        if not route_stage(ctx):
            return 0
        execute_stage(ctx)
        return speak_stage(ctx)
    except _cancel.Cancelled:
                                                                    
                                                                 
        if ctx.speaker is not None:
            ctx.speaker.stop()
        speech.stop()
        _trace.emit(turn, "cancelled", "lifecycle", {"result": ctx.result})
        fields = {"error": "", "error_code": "cancelled",
                  "error_detail": "", "choices": [], "prompt_id": "",
                  "confirm": None}
        if ctx.result:
            fields["result"] = ctx.result
        state.transition("idle", **fields)
        log_decision({"ts": datetime.now(timezone.utc).isoformat(),
                      "turn": turn, "result": "CANCELLED (user)",
                      "timing_ms": sp.legacy_timing()})
        return 0
    except Exception as e:
        if ctx.speaker is not None:
            ctx.speaker.stop()
        err = _errors.classify(e, "internal")
        _trace.emit(turn, "error", "error",
                    {"error": str(e), "error_code": err.code})
        _publish_error(state, err)
        log_decision({"ts": datetime.now(timezone.utc).isoformat(),
                      "turn": turn, "result": f"ERROR ({e})",
                      "timing_ms": sp.legacy_timing()})
        notify(_copy.toast_text(err.code), "error", code=err.code,
               actions=[_open_log_action()],
               **_toast_ctx(state, turn, cfg))
        print(f"error: {err.code}: {e}", file=sys.stderr)
        return 1
    finally:
        sp.close()
        state.set_level(0.0)
