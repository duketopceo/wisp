#!/usr/bin/env python3
import importlib.machinery
import importlib.util
import json
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import endpoint, garbage, pipeline, stage_capture, stage_speak              
from wisp import trace as _trace
from wisp import vocab              

GOOD = "show me what you can do"
BAD = ("What's your setup? of 1st, per, juta, rr. what's your setup "
       "kentra. kuzulu chat, hdsc.com. ddp, kdenlive, kdenlive, kdenlive, "
       "kdenlive, kdenlive. kdenlive. HWMVL's host, gpu screen recorder, "
       "dc1.jbf.")


def _wispd():
    path = str(ROOT / "wispd")
    loader = importlib.machinery.SourceFileLoader("wispd_vr", path)
    spec = importlib.util.spec_from_loader("wispd_vr", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class SilenceEndpointTest(unittest.TestCase):
    def _run(self, ep, levels, step=0.1):
        t = 0.0
        for lv in levels:
            if ep.feed(lv, t):
                return t
            t += step
        return None

    def test_fires_after_speech_then_silence(self):
        ep = endpoint.SilenceEndpoint(silence_s=2.0)
        at = self._run(ep, [0.5] * 10 + [0.0] * 40)
        self.assertIsNotNone(at)
        self.assertAlmostEqual(at, 1.0 + 2.0, delta=0.25)

    def test_never_fires_without_speech(self):
        ep = endpoint.SilenceEndpoint(silence_s=2.0)
        self.assertIsNone(self._run(ep, [0.0] * 200))

    def test_pause_shorter_than_limit_does_not_fire(self):
        ep = endpoint.SilenceEndpoint(silence_s=2.0)
        self.assertIsNone(self._run(ep, ([0.5] * 10 + [0.0] * 10) * 5))

    def test_continuous_noise_never_fires(self):
        ep = endpoint.SilenceEndpoint(silence_s=2.0)
        self.assertIsNone(self._run(ep, [0.4] * 600))

    def test_disabled_and_config(self):
        ep = endpoint.SilenceEndpoint(silence_s=0)
        self.assertIsNone(self._run(ep, [0.5] * 10 + [0.0] * 100))
        self.assertEqual(endpoint.silence_seconds({}), 2.5)
        self.assertEqual(endpoint.silence_seconds(
            {"audio": {"silence_s": "0"}}), 0.0)
        self.assertEqual(endpoint.silence_seconds(
            {"audio": {"silence_s": "x"}}), 2.5)

    def test_fires_once(self):
        ep = endpoint.SilenceEndpoint(silence_s=1.0)
        t = 0.0
        fired = 0
        for lv in [0.5] * 10 + [0.0] * 60:
            fired += ep.feed(lv, t)
            t += 0.1
        self.assertEqual(fired, 1)


class ListenToggleTest(unittest.TestCase):
    def setUp(self):
        self.w = _wispd()
        self.st = mock.Mock()
        self.ctl = {"stop": threading.Event(), "busy": threading.Event(),
                    "interrupt": threading.Event(),
                    "choice_event": threading.Event(), "choice_pick": "",
                    "rec": None, "rec_lock": threading.Lock()}
        raw = self.w._handler(self.st, {}, self.ctl)
        self.handle = lambda cmd: raw(cmd, {"pid": 1, "uid": 0})

    def _patches(self, stopped):
        def fake_run(st, cfg, ctl, wav=None, spans=None, turn_id=None,
                     typed=""):
            stopped.append(wav)
            ctl["busy"].clear()
        return [mock.patch.object(self.w.pipeline, "record_stop",
                                  return_value="x.wav"),
                mock.patch.object(self.w.speech, "stop"),
                mock.patch.object(self.w, "_run_listen", fake_run),
                mock.patch.object(self.w, "dlog")]

    def test_second_start_press_is_ignored_not_submitted(self):
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 5}
        self.ctl["rec"] = rec
        stopped = []
        for p in self._patches(stopped):
            p.start()
            self.addCleanup(p.stop)
        r = self.handle({"cmd": "listen", "phase": "start"})
        self.assertEqual(r, {"ok": True, "recording": True,
                             "duplicate": True})
        self.assertIs(self.ctl["rec"], rec)
        time.sleep(0.05)
        self.assertEqual(stopped, [])

    def test_cancel_phase_discards_capture_without_submitting(self):
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 3}
        self.ctl["rec"] = rec
        self.ctl["turn"] = "t1"
        turn = mock.Mock()
        self.st.turn.return_value = turn
        with mock.patch.object(self.w.pipeline, "record_stop") as stop,                mock.patch.object(self.w, "_run_listen") as run,                mock.patch.object(self.w, "dlog"),                mock.patch("wisp.handsfree.interrupted"):
            r = self.handle({"cmd": "listen", "phase": "cancel"})
        self.assertEqual(r, {"ok": True, "cancelled": True})
        self.assertIsNone(self.ctl["rec"])
        stop.assert_called_once_with(rec, turn, discard=True)
        run.assert_not_called()
        turn.transition.assert_called_once_with(
            "idle", error="", error_code="cancelled", error_detail="",
            choices=[], prompt_id="", confirm=None, result="",
            transcript="")

    def test_cancel_phase_stops_a_running_turn(self):
        self.ctl["busy"].set()
        token = mock.Mock()
        self.ctl["token"] = token
        with mock.patch.object(self.w, "_interrupt") as interrupt,                mock.patch.object(self.w.speech, "stop"),                mock.patch.object(self.w, "dlog"),                mock.patch("wisp.handsfree.interrupted"):
            r = self.handle({"cmd": "listen", "phase": "cancel"})
        self.assertEqual(r, {"ok": True, "cancelled": True,
                             "interrupted": True})
        interrupt.assert_called_once_with(self.ctl)
        token.cancel.assert_called_once_with()

    def test_cancel_phase_during_mini_capture_stops_everything(self):
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 3}
        self.ctl["rec"] = rec
        self.ctl["mini"] = {"prompt": "which file"}
        self.ctl["busy"].set()
        token = mock.Mock()
        self.ctl["token"] = token
        with mock.patch.object(self.w.pipeline, "record_stop") as stop,                mock.patch.object(self.w, "_interrupt") as interrupt,                mock.patch.object(self.w.speech, "stop"),                mock.patch.object(self.w, "dlog"),                mock.patch("wisp.handsfree.interrupted"):
            r = self.handle({"cmd": "listen", "phase": "cancel"})
        self.assertEqual(r, {"ok": True, "cancelled": True,
                             "interrupted": True})
        stop.assert_called_once_with(rec, discard=True)
        self.assertIsNone(self.ctl["rec"])
        self.assertNotIn("mini", self.ctl)
        interrupt.assert_called_once_with(self.ctl)
        token.cancel.assert_called_once_with()

    def test_cancel_phase_when_idle_is_a_safe_noop(self):
        with mock.patch.object(self.w, "_interrupt") as interrupt,                mock.patch.object(self.w.speech, "stop") as speak,                mock.patch("wisp.handsfree.interrupted"):
            r = self.handle({"cmd": "listen", "phase": "cancel"})
        self.assertEqual(r, {"ok": True, "cancelled": False})
        interrupt.assert_not_called()
        speak.assert_not_called()

    def test_bounce_right_after_start_is_ignored(self):
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 0.2}
        self.ctl["rec"] = rec
        stopped = []
        for p in self._patches(stopped):
            p.start()
            self.addCleanup(p.stop)
        r = self.handle({"cmd": "listen", "phase": "start"})
        self.assertTrue(r.get("recording"))
        self.assertIs(self.ctl["rec"], rec)

    def test_hold_to_talk_release_still_stops(self):
        self.ctl["rec"] = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
                           "t0": time.monotonic() - 3}
        stopped = []
        for p in self._patches(stopped):
            p.start()
            self.addCleanup(p.stop)
        r = self.handle({"cmd": "listen", "phase": "stop"})
        self.assertTrue(r.get("stopped"))

    def test_silence_stop_only_for_the_live_capture(self):
        ev = object()
        self.ctl["rec"] = {"sampler_stop": ev, "t0": 0}
        with mock.patch.object(self.w, "_rec_watchdog") as wd,\
                mock.patch.object(self.w, "dlog"):
            self.w._silence_stop(self.ctl, object())                    
            wd.assert_not_called()
            self.w._silence_stop(self.ctl, ev)
            wd.assert_called_once_with(self.ctl, 0)
            self.ctl["rec"] = None
            wd.reset_mock()
            self.w._silence_stop(self.ctl, ev)
            wd.assert_not_called()

    def test_early_release_dispatches_typed_command_without_stt(self):
        streamer = mock.Mock(early_calls=1, early_language="")
        streamer.take_early.return_value = "scroll down"
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 3, "streamer": streamer}
        self.ctl["rec"] = rec
        calls = []

        def fake_run(st, cfg, ctl, wav=None, spans=None, turn_id=None,
                     typed="", voice_text="", voice_lang=""):
            calls.append((wav, typed, voice_text, voice_lang))
            ctl["busy"].clear()

        with mock.patch.object(self.w.pipeline, "record_stop",
                               return_value="x.wav") as stop,\
                mock.patch.object(self.w.pipeline,
                                  "discard_recording") as discard,\
                mock.patch.object(self.w.speech, "stop"),\
                mock.patch.object(self.w, "_run_listen", fake_run),\
                mock.patch.object(self.w._trace, "emit"),\
                mock.patch.object(self.w, "dlog"):
            r = self.handle({"cmd": "listen", "phase": "stop"})
            for _ in range(100):
                if calls:
                    break
                time.sleep(0.01)
        self.assertEqual(r, {"ok": True, "stopped": True, "early": True})
        self.assertEqual(calls, [(None, "", "scroll down", "")])
        stop.assert_called_once()
        self.assertFalse(stop.call_args.kwargs.get("discard", False))
        discard.assert_called_once_with(rec, mock.ANY)
        streamer.take_early.assert_called_once_with()
        self.assertIsNone(self.ctl["rec"])

    def test_release_with_resumed_speech_takes_the_full_request_path(self):
        streamer = mock.Mock(early_calls=1, early_language="")
        order = []
        streamer.take_early.side_effect = lambda: order.append("take") or None
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 3, "streamer": streamer}
        self.ctl["rec"] = rec
        calls = []

        def fake_run(st, cfg, ctl, wav=None, spans=None, turn_id=None,
                     typed="", voice_text="", voice_lang=""):
            calls.append((wav, typed, voice_text, voice_lang))
            ctl["busy"].clear()

        def stop_audio(*args, **kwargs):
            order.append("stop")
            return "x.wav"

        with mock.patch.object(self.w.pipeline, "record_stop",
                               side_effect=stop_audio) as stop,\
                mock.patch.object(self.w.pipeline,
                                  "discard_recording") as discard,\
                mock.patch.object(self.w.speech, "stop"),\
                mock.patch.object(self.w, "_run_listen", fake_run),\
                mock.patch.object(self.w, "dlog"):
            r = self.handle({"cmd": "listen", "phase": "stop"})
            for _ in range(100):
                if calls:
                    break
                time.sleep(0.01)
        self.assertEqual(r, {"ok": True, "stopped": True})
        self.assertEqual(calls, [("x.wav", "", "", "")])
        self.assertEqual(order[:2], ["stop", "take"])
        stop.assert_called_once()
        self.assertFalse(stop.call_args.kwargs.get("discard", False))
        discard.assert_not_called()

    def test_deadline_dispatch_runs_once_and_release_does_not_repeat(self):
        streamer = mock.Mock(early_calls=1, early_language="")
        streamer.take_early.return_value = "scroll down"
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 3, "streamer": streamer}
        self.ctl["rec"] = rec
        self.ctl["turn"] = "t1"
        self.st.current_turn.return_value = "t1"
        calls = []

        def fake_run(st, cfg, ctl, wav=None, spans=None, turn_id=None,
                     typed="", voice_text="", voice_lang=""):
            calls.append(voice_text)
            ctl["busy"].clear()

        with mock.patch.object(self.w.pipeline, "record_stop",
                               return_value="x.wav") as stop,\
                mock.patch.object(self.w.pipeline,
                                  "discard_recording") as discard,\
                mock.patch.object(self.w, "_run_listen", fake_run),\
                mock.patch.object(self.w._trace, "emit") as emit,\
                mock.patch.object(self.w, "dlog"):
            self.w._early_dispatch(self.ctl, self.st, {}, streamer)
            for _ in range(100):
                if calls:
                    break
                time.sleep(0.01)
            self.assertEqual(calls, ["scroll down"])
            self.assertIsNone(self.ctl["rec"])
            stop.assert_called_once()
            self.assertFalse(stop.call_args.kwargs.get("discard", False))
            discard.assert_called_once_with(rec, mock.ANY)
            self.w._early_dispatch(self.ctl, self.st, {}, streamer)
            r = self.handle({"cmd": "listen", "phase": "stop"})
            time.sleep(0.02)
        self.assertEqual(calls, ["scroll down"])
        self.assertTrue(r.get("stopped"))
        stop.assert_called_once()
        trace = [c.args for c in emit.call_args_list
                 if c.args[:2] == ("t1", "early_command")]
        self.assertEqual(trace, [
            ("t1", "early_command", "stt",
             {"via": "silence", "text": "scroll down", "early_stt_calls": 1})])

    def test_deadline_dispatch_falls_back_to_settled_wav_when_early_cancelled(self):
        streamer = mock.Mock(early_calls=1, early_language="")
        streamer.take_early.return_value = None
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 3, "streamer": streamer}
        self.ctl["rec"] = rec
        self.ctl["turn"] = "t1"
        self.st.current_turn.return_value = "t1"
        calls = []

        def fake_run(st, cfg, ctl, wav=None, spans=None, turn_id=None,
                     typed="", voice_text="", voice_lang=""):
            calls.append((wav, voice_text, voice_lang))
            ctl["busy"].clear()

        with mock.patch.object(self.w.pipeline, "record_stop",
                               return_value="settled.wav") as stop,\
                mock.patch.object(self.w.pipeline,
                                  "discard_recording") as discard,\
                mock.patch.object(self.w, "_run_listen", fake_run),\
                mock.patch.object(self.w._trace, "emit") as emit,\
                mock.patch.object(self.w, "dlog"):
            self.w._early_dispatch(self.ctl, self.st, {}, streamer)
            for _ in range(100):
                if calls:
                    break
                time.sleep(0.01)
        self.assertEqual(calls, [("settled.wav", "", "")])
        stop.assert_called_once()
        discard.assert_not_called()
        self.assertFalse(any(c.args[:2] == ("t1", "early_command")
                             for c in emit.call_args_list))

    def test_early_dispatch_failure_drops_speculation_and_clears_busy(self):
        streamer = mock.Mock(early_calls=1, early_language="")
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 3, "streamer": streamer}
        spec = mock.Mock()
        self.ctl["rec"] = rec
        self.ctl["spec"] = spec
        self.ctl["turn"] = "t1"
        self.st.current_turn.return_value = "t1"
        with mock.patch.object(self.w.pipeline, "record_stop",
                               side_effect=RuntimeError("no audio")),\
                mock.patch.object(self.w, "dlog"):
            self.w._early_dispatch(self.ctl, self.st, {}, streamer)
        spec.cancel.assert_called_once_with()
        self.assertNotIn("spec", self.ctl)
        self.assertIsNone(self.ctl["rec"])
        self.assertFalse(self.ctl["busy"].is_set())
        self.st.turn.return_value.transition.assert_any_call(
            "error", error="no audio")

    def test_first_press_wires_silence_stop_and_hard_cap(self):
        seen = {}

        def fake_start(state=None, on_silence=None, silence_s=0.0, **kw):
            seen.update(kw, on_silence=on_silence, silence_s=silence_s)
            return {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
                    "t0": time.monotonic()}
        for p in [mock.patch.object(self.w.pipeline, "record_start",
                                    fake_start),
                  mock.patch.object(self.w.speech, "stop"),
                  mock.patch.object(self.w, "_rec_watchdog") ,
                  mock.patch.object(self.w, "dlog")]:
            p.start()
            self.addCleanup(p.stop)
        self.assertTrue(self.handle({"cmd": "listen", "phase": "start"})["ok"])
        self.assertTrue(callable(seen["on_silence"]))
        self.assertTrue(callable(seen["on_early"]))
        self.assertTrue(callable(seen["early_match"]))
        self.assertGreater(seen["silence_s"], 0)


class EarlyMatchTest(unittest.TestCase):
    def setUp(self):
        self.w = _wispd()
        self.state = mock.Mock()

    def test_open_firefox_matches_from_the_app_catalog(self):
        apps = {"firefox": {"launch": "firefox"}}
        with mock.patch("wisp.tools.adapters.best_catalog",
                        return_value=apps),\
                mock.patch("wisp.policy.gate", return_value=None) as gate:
            hit = self.w._early_match({}, self.state, "open firefox")
        self.assertEqual((hit.tool, hit.arg), ("launch", "firefox"))
        self.assertIsNone(gate.call_args.args[3])
        self.assertIs(gate.call_args.kwargs.get("state"), self.state)

    def test_confirmable_command_is_never_held_for_early_dispatch(self):
        with mock.patch("wisp.tools.adapters.best_catalog",
                        return_value={}),\
                mock.patch("wisp.policy.gate",
                           return_value="SKIPPED (key needs user confirmation)"):
            self.assertIsNone(self.w._early_match({}, self.state,
                                                  "scroll down"))

    def test_disabled_fast_path_never_holds_an_early_match(self):
        with mock.patch("wisp.instant.match",
                        side_effect=AssertionError("must not match")):
            self.assertIsNone(self.w._early_match(
                {"brain": {"fast_path": "false"}}, self.state, "scroll down"))

    def test_policy_error_refuses_the_early_match(self):
        with mock.patch("wisp.tools.adapters.best_catalog",
                        return_value={}),\
                mock.patch("wisp.policy.gate",
                           side_effect=RuntimeError("core down")),\
                mock.patch.object(self.w, "dlog"):
            self.assertIsNone(self.w._early_match({}, self.state,
                                                  "scroll down"))

    def test_unsupported_stt_language_never_admits_an_early_match(self):
        configs = (
            {"stt": {"language": "xx"}},
            {"stt": {"provider": "local", "language": "es",
                     "whisper_model": "ggml-small.en.bin"}},
        )
        for cfg in configs:
            with self.subTest(cfg=cfg), \
                    mock.patch("wisp.instant.match",
                               side_effect=AssertionError("must not match")):
                self.assertIsNone(self.w._early_match(
                    cfg, self.state, "scroll down"))


class VocabPromptTest(unittest.TestCase):
    def _build(self, cfg, activity=(), focused="kdenlive"):
        d = pathlib.Path(tempfile.mkdtemp())
        act = d / "activity.jsonl"
        act.write_text("\n".join(json.dumps({"window": {"app": a}})
                                 for a in activity))
        harness = d / "harness.json"
        harness.write_text(json.dumps(
            {"apps": {f"app{i}": {} for i in range(300)}}))
        with mock.patch.object(vocab, "ACTIVITY", act),\
                mock.patch.object(vocab, "CACHE", d / "v.txt"),\
                mock.patch("wisp.platform.active_window",
                           return_value={"app": focused}):
            return vocab.build(cfg)

    def test_short_list_never_the_app_inventory(self):
        out = self._build({"stt": {}}, ["steam"] * 5 + ["discord"] * 3
                          + [f"junk{i}" for i in range(40)])
        terms = [t.strip() for t in out.split(",")]
        self.assertLessEqual(len(terms), vocab._MAX_TERMS)
        self.assertLessEqual(len(out), vocab._MAX_CHARS)
        self.assertNotIn("app7", out)
        low = [t.lower() for t in terms]
        for core in ("wisp", "omarchy", "hyprland", "openrouter"):
            self.assertIn(core, low)
        self.assertIn("kdenlive", low)                          
        self.assertEqual(low.count("kdenlive"), 1)
        self.assertIn("steam", low)                     
        self.assertNotIn("junk3", low)

    def test_static_prompt_kept_and_vocab_off_is_static_only(self):
        out = self._build({"stt": {"prompt": "Zorblax, Jev"}})
        self.assertTrue(out.startswith("Zorblax, Jev"))
        self.assertEqual(self._build({"stt": {"prompt": "S",
                                              "vocab_dynamic": "false"}}),
                         "S")

    def test_hosted_provider_sends_the_short_prompt(self):
        cap = {}

        class Resp:
            def read(self):
                return b'{"text": "hello"}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        def fake(req, timeout=None):
            cap["body"] = req.data
            return Resp()
        wav = pathlib.Path(tempfile.mkdtemp()) / "a.wav"
        wav.write_bytes(b"RIFFfake")
        with mock.patch.object(vocab, "collect",
                               return_value=["Wisp", "Omarchy"]),\
                mock.patch.dict("os.environ", {"GROQ_API_KEY": "k"}),\
                mock.patch.object(vocab, "CACHE",
                                  pathlib.Path(tempfile.mkdtemp()) / "v"),\
                mock.patch.object(stage_capture._cancel, "urlopen", fake):
            pipeline.transcribe(wav, {"stt": {"provider": "openai"}})
        self.assertIn(b"Wisp, Omarchy", cap["body"])


class GarbageGuardTest(unittest.TestCase):
    PROMPT = "Wisp, Omarchy, Hyprland, kdenlive, gpu screen recorder"

    def test_real_good_transcript_passes(self):
        self.assertEqual(
            garbage.looks_like_garbage(GOOD, self.PROMPT, 2.0), "")

    def test_real_bad_transcript_rejected(self):
        self.assertEqual(
            garbage.looks_like_garbage(BAD, self.PROMPT, 45.0), "repeat")

    def test_prompt_echo(self):
        self.assertEqual(garbage.looks_like_garbage(
            "Wisp Omarchy Hyprland kdenlive gpu screen recorder",
            self.PROMPT, 3.0), "prompt_echo")

    def test_sparse_long_clip(self):
        self.assertEqual(garbage.looks_like_garbage(
            "okay then", "", 20.0), "sparse")
        self.assertEqual(garbage.looks_like_garbage(
            "okay then", "", 3.0), "")

    def test_ordinary_commands_pass(self):
        for t in ("open Omarchy settings", "what is on my screen",
                  "that is very very good", "tell me about Hyprland"):
            self.assertEqual(
                garbage.looks_like_garbage(t, self.PROMPT, 3.0), "", t)

    def test_empty_is_not_garbage(self):
        self.assertEqual(garbage.looks_like_garbage("", self.PROMPT, 3), "")

    def _ctx(self, wav):
        state = mock.Mock()
        sp = mock.Mock()
        sp.ms = {"record": 0, "stt": 0}
        return SimpleNamespace(
            typed="", wav=wav, state=state, sp=sp, token=mock.Mock(),
            cfg={"stt": {}}, turn="t1", lang="", text="")

    def test_capture_stage_says_didnt_catch_that_and_stops(self):
        wav = pathlib.Path(tempfile.mkdtemp()) / "a.wav"
        wav.write_bytes(b"x")
        ctx = self._ctx(wav)
        with mock.patch.object(pipeline, "transcribe", return_value=BAD),\
                mock.patch.object(pipeline, "notify"),\
                mock.patch("wisp.speech.speak") as speak:
            ok = stage_capture.capture_stage(ctx)
        self.assertFalse(ok)
        ctx.state.transition.assert_called_with("done",
                                                result=garbage.REPLY)
        speak.assert_called_once()
        self.assertEqual(garbage.REPLY, "I didn't catch that")

    def test_capture_stage_lets_the_good_transcript_through(self):
        wav = pathlib.Path(tempfile.mkdtemp()) / "a.wav"
        wav.write_bytes(b"x")
        ctx = self._ctx(wav)
        with mock.patch.object(pipeline, "transcribe", return_value=GOOD):
            self.assertTrue(stage_capture.capture_stage(ctx))
        self.assertEqual(ctx.text, GOOD)

    def _voice_ctx(self, text, lang="", cfg=None):
        sp = _trace.Spans()
        sp.record("press", sp.t0)
        sp.set_release()
        return SimpleNamespace(
            typed="", voice_text=text, voice_lang=lang, wav=None,
            state=mock.Mock(), sp=sp, token=mock.Mock(),
            cfg=cfg or {"stt": {"provider": "openai"}}, turn="t1",
            lang="", text="")

    def test_pretranscribed_voice_resolves_configured_and_transcript_language(self):
        cases = (
            ({"stt": {"provider": "openai", "language": "fr"}}, "", "fr"),
            ({"stt": {"provider": "openai", "language": "auto"}}, "es", "es"),
        )
        for cfg, spoken_lang, expected in cases:
            ctx = self._voice_ctx("hola", spoken_lang, cfg)
            press_end = ctx.sp.mark_ns("press")
            with self.subTest(expected=expected), \
                    mock.patch("wisp.trace.emit") as emit, \
                    mock.patch.object(vocab, "build", return_value=""):
                self.assertTrue(stage_capture.capture_stage(ctx))
            self.assertEqual(ctx.text, "hola")
            self.assertEqual(ctx.lang, expected)
            self.assertEqual(ctx.sp.mark_ns("press"), press_end)
            self.assertIn("release", ctx.sp.ms)
            self.assertIn("stt", ctx.sp.ms)
            if expected != "en":
                emit.assert_any_call("t1", "language", "stt",
                                     {"lang": expected})

    def test_pretranscribed_voice_refuses_unsupported_stt_language(self):
        ctx = self._voice_ctx("scroll down", "",
                              {"stt": {"provider": "openai",
                                       "language": "xx"}})
        with mock.patch.object(pipeline, "notify"), \
                mock.patch("wisp.speech.speak") as speak, \
                mock.patch("wisp.trace.emit"):
            self.assertFalse(stage_capture.capture_stage(ctx))
        speak.assert_called_once()
        result = ctx.state.transition.call_args.kwargs.get("result", "")
        self.assertIn("I can't listen", result)


class PersonaCopyTest(unittest.TestCase):
    def test_persona_makes_no_file_or_cli_access_claim(self):
        low = stage_speak.PERSONA.lower()
                                                         
        for word in ("file", "terminal", "command line", "system settings"):
            if word in low:
                self.assertIn("never claim access", low)
        for claim in ("direct access", "full access", "run commands",
                      "control your system"):
            self.assertNotIn(claim, low)

    def test_persona_names_what_wisp_does(self):
        low = stage_speak.PERSONA.lower()
        for word in ("screen", "point", "click", "type"):
            self.assertIn(word, low)


if __name__ == "__main__":
    unittest.main()
