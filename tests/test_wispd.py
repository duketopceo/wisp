#!/usr/bin/env python3
"""Headless unit tests for the wisp package's pure decision logic."""
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import config, pipeline  # noqa: E402


def _with_os(os_name):
    """Pin the platform seam so adapter assertions are host-independent."""
    return mock.patch.dict(os.environ, {"WISP_OS": os_name})

def _user_handler(wispd, *args, **kwargs):
    """Direct harness calls represent an attributed local user, not TCP."""
    raw = wispd._handler(*args, **kwargs)
    peer = {"pid": os.getpid(), "uid": getattr(os, "getuid", lambda: 0)()}
    return lambda cmd, peer=peer: raw(cmd, peer)


class TestLoadConfig(unittest.TestCase):
    def test_parses_toml_subset(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_file = pathlib.Path(td) / "config.toml"
            cfg_file.write_text(
                '[audio]\nseconds = 7\n\n[agent]\nmodel = "m"\n'
                'risk_threshold = "1.5" # trailing comment\n')
            with mock.patch.object(config, "CFG_FILE", cfg_file):
                cfg = config.load_config()
        self.assertEqual(cfg["audio"]["seconds"], "7")
        self.assertEqual(cfg["agent"]["risk_threshold"], "1.5")

    def test_writes_default_when_missing(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_file = pathlib.Path(td) / "config.toml"
            # [apps] defaults are host-specific — pin the seam so the
            # assertion means the same thing on every dev machine.
            with _with_os("linux"), \
                 mock.patch.object(config, "CFG_FILE", cfg_file), \
                 mock.patch.object(config, "CFG_DIR", pathlib.Path(td)):
                cfg = config.load_config()
            self.assertTrue(cfg_file.exists())
            self.assertEqual(cfg["apps"]["terminal"], "ghostty")
            self.assertEqual(cfg["audio"]["whisper_model"],
                             "ggml-small.en.bin")


class TestExecute(unittest.TestCase):
    def setUp(self):
        self.cfg = {"agent": {"risk_threshold": "1.5"},
                    "apps": {"terminal": "ghostty"}}

    def answers(self, action="launch", app="terminal", risk=1.2):
        return {"action": {"choice": action},
                "app": {"choice": app},
                "risk": {"score": risk}}

    def test_blocks_high_risk(self):
        out = pipeline.execute(self.answers(action="type_text", risk=2.0),
                               self.cfg)
        self.assertTrue(out.startswith("BLOCKED"))

    def test_launch_route_not_risk_gated(self):
        # "open discord" scored risk 1.6 live — launches are never blocked
        from wisp import tools
        with mock.patch.object(tools, "run", return_value="LAUNCHED"):
            out = pipeline.execute(
                self.answers(action="launch", app="browser", risk=2.5),
                self.cfg)
        self.assertEqual(out, "LAUNCHED")

    def test_unhandled_action_falls_back_to_act_loop(self):
        # an actionable turn with no usable route/action no longer
        # dead-ends on SKIP — the act loop gets the transcript
        from wisp import act
        with mock.patch.object(act, "run_act_loop",
                               return_value="ACTED (1 steps): ok") as r:
            out = pipeline.execute(self.answers(action="bogus"),
                                   self.cfg, detail="do the thing")
        self.assertEqual(out, "ACTED (1 steps): ok")
        r.assert_called_once()

    def test_close_dispatches_tool(self):
        from wisp import tools
        with mock.patch.object(tools, "run", return_value="CLOSED") as r:
            out = pipeline.execute(self.answers(action="close"), self.cfg)
        self.assertEqual(out, "CLOSED")
        r.assert_called_once()

    def test_answer_route_never_executes(self):
        out = pipeline.execute(self.answers(action="answer", app="none"),
                               self.cfg)
        self.assertEqual(out, "ANSWERED")

    def test_skips_unknown_app(self):
        # a name absent from cfg, harness and the generic .desktop catalog
        out = pipeline.execute(
            self.answers(app="__wisp_test_unknown_app__"), self.cfg)
        self.assertIn("unknown app", out)

    def test_skips_missing_binary(self):
        with mock.patch.dict(os.environ, {"WISP_OS": "linux"}):
            with mock.patch.object(pipeline.shutil, "which", return_value=None), \
                 mock.patch.object(pipeline.pathlib.Path, "exists",
                                   return_value=False):
                out = pipeline.execute(self.answers(), self.cfg)
            self.assertIn("not installed", out)

    def test_dictation_route_types_transcript(self):
        # execute delegates to dictate.run; raw mode inserts the
        # stripped transcript via the type_text fallback chain
        from wisp import dictate, tools
        ans = {"route": {"choice": "dictation"},
               "action": {"choice": ""}, "app": {"choice": "none"},
               "risk": {"score": 1.0}}
        cfg = dict(self.cfg, dictation={"mode": "raw"})
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(dictate, "FILE",
                               pathlib.Path(td) / "d.json"), \
             mock.patch.object(dictate.platform, "active_window",
                               return_value={}), \
             mock.patch.dict("sys.modules", {"wordink": None}), \
             mock.patch.object(tools, "run", return_value="TYPED") as r:
            out = pipeline.execute(ans, cfg, detail="dictate hello there")
        self.assertEqual(out, "INSERTED: hello there")
        r.assert_called_once_with("type_text", "hello there", cfg)

    def test_dictation_not_risk_gated(self):
        # dictation is self-confirming: transcript is the user's own
        # instruction — high Jev risk score must not block it
        from wisp import dictate, tools
        ans = {"route": {"choice": "dictation"},
               "action": {"choice": ""}, "app": {"choice": "none"},
               "risk": {"score": 2.0}}
        cfg = dict(self.cfg, dictation={"mode": "raw"})
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(dictate, "FILE",
                               pathlib.Path(td) / "d.json"), \
             mock.patch.object(dictate.platform, "active_window",
                               return_value={}), \
             mock.patch.dict("sys.modules", {"wordink": None}), \
             mock.patch.object(tools, "run", return_value="TYPED") as r:
            out = pipeline.execute(ans, cfg, detail="dictate x")
        self.assertEqual(out, "INSERTED: x")
        r.assert_called_once()

    def test_dictation_text_strips_prefix(self):
        cases = {
            "dictate hello": "hello",
            "Dictate: buy milk": "buy milk",
            "please type this, ok": "ok",
            "take dictation meeting notes": "meeting notes",
            "write this down - the thing": "the thing",
            "typesetter is an app": "typesetter is an app",
            "dictated": "dictated",
            "dictate": "dictate",  # prefix-only → keep original
            "hello world": "hello world",
        }
        for raw, want in cases.items():
            self.assertEqual(pipeline.dictation_text(raw), want, raw)

    def test_launch_uses_lua_dispatcher(self):
        from wisp import hypr
        with _with_os("linux"), \
             mock.patch.dict(os.environ, {"WISP_DESKTOP": "hyprland"}), \
             mock.patch.object(pipeline.shutil, "which",
                               return_value="/usr/bin/ghostty"), \
             mock.patch.object(hypr, "available", return_value=True), \
             mock.patch.object(hypr, "run_lua",
                               return_value=True) as ev, \
             mock.patch.object(pipeline.subprocess, "run") as run:
            out = pipeline.execute(self.answers(), self.cfg)
        self.assertIn("LAUNCHED", out)
        lua = ev.call_args[0][0]
        self.assertIn('hl.dsp.exec_cmd("ghostty")', lua)
        run.assert_not_called()  # socket eval, never hyprctl

    def test_launch_fails_fast_when_hypr_down(self):
        from wisp import hypr
        with _with_os("linux"), \
             mock.patch.dict(os.environ, {"WISP_DESKTOP": "hyprland"}), \
             mock.patch.object(pipeline.shutil, "which",
                               return_value="/usr/bin/ghostty"), \
             mock.patch.object(hypr, "available", return_value=False), \
             mock.patch.object(pipeline.subprocess, "run") as run:
            out = pipeline.execute(self.answers(), self.cfg)
        self.assertIn("tool_failed", out)
        run.assert_not_called()


class TestCatalogLaunch(unittest.TestCase):
    """The retroarch regression is catalog-backed, not probability-gated."""

    def test_known_app_launch_needs_no_action_confidence(self):
        out = pipeline.fast_route("open retroarch", {"retroarch": {}}, {})
        self.assertEqual(out[0]["app"]["choice"], "retroarch")
        self.assertEqual(out[0]["route"]["choice"], "launch")

    def test_unknown_target_is_not_guessed(self):
        self.assertIsNone(pipeline.fast_route(
            "open the spreadsheet app", {"retroarch": {}}, {}))


class TestChoiceFlow(unittest.TestCase):
    def test_generic_act_question_offers_candidates(self):
        from harness import runner
        out = runner.run_turn("choose")
        offered = [e["choices"] for e in out.events
                   if e["status"] == "awaiting_choice"][0]
        self.assertIn("app:discord", offered)
        self.assertIn("app:browser", offered)

    def test_generic_act_question_launches_the_user_choice(self):
        from harness import runner
        out = runner.run_turn("choose")
        self.assertEqual(out.launch_calls, ["discord"])
        self.assertEqual(out.violations, [])


class TestLogDecision(unittest.TestCase):
    def test_appends_jsonl(self):
        with tempfile.TemporaryDirectory() as td:
            target = pathlib.Path(td) / "decisions.jsonl"
            pipeline.log_decision({"ts": "t1", "result": "LAUNCHED"},
                                  log_file=target)
            pipeline.log_decision({"ts": "t2", "result": "BLOCKED"},
                                  log_file=target)
            rows = [json.loads(l) for l in target.read_text().splitlines()]
        self.assertEqual([r["result"] for r in rows], ["LAUNCHED", "BLOCKED"])


class TestSttProvider(unittest.TestCase):
    def test_openai_provider_posts_multipart(self):
        wav = pathlib.Path(tempfile.mktemp(suffix=".wav"))
        wav.write_bytes(b"RIFFfake")
        self.addCleanup(wav.unlink, True)
        captured = {}

        class Resp:
            def read(self):
                return b'{"text": "hello  world "}'
            def __enter__(self):
                return self
            def __exit__(self, *a):
                pass

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["auth"] = req.headers.get("Authorization")
            captured["ctype"] = req.headers.get("Content-type")
            captured["body"] = req.data
            return Resp()

        cfg = {"stt": {"provider": "openai",
                       "base_url": "https://api.groq.com/openai/v1/",
                       "model": "whisper-large-v3-turbo",
                       "key_env": "GROQ_API_KEY"}}
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "gk-test"}), \
             mock.patch.object(pipeline.urllib.request, "urlopen",
                               fake_urlopen):
            out = pipeline.transcribe(wav, cfg)
        self.assertEqual(out, "hello world")
        self.assertEqual(captured["url"],
                         "https://api.groq.com/openai/v1/audio/transcriptions")
        self.assertEqual(captured["auth"], "Bearer gk-test")
        self.assertIn("multipart/form-data", captured["ctype"])
        self.assertIn(b'name="model"', captured["body"])
        self.assertIn(b"RIFFfake", captured["body"])

    def test_missing_key_raises(self):
        cfg = {"stt": {"provider": "openai", "key_env": "NO_SUCH_KEY_XYZ"}}
        with self.assertRaises(RuntimeError):
            pipeline.transcribe(pathlib.Path("/tmp/x.wav"), cfg)

class TestListenSpans(unittest.TestCase):
    """U1: the daemon builds press/release spans from the client t0."""

    def setUp(self):
        import importlib.machinery
        import importlib.util
        import threading
        path = str(pathlib.Path(__file__).resolve().parent.parent / "wispd")
        loader = importlib.machinery.SourceFileLoader("wispd_mod", path)
        spec = importlib.util.spec_from_loader("wispd_mod", loader)
        self.w = importlib.util.module_from_spec(spec)
        loader.exec_module(self.w)
        self.st = mock.Mock()
        self.ctl = {"stop": threading.Event(), "busy": threading.Event(),
                    "interrupt": threading.Event(),
                    "choice_event": threading.Event(), "choice_pick": "",
                    "rec": None, "rec_lock": threading.Lock()}
        self.handle = _user_handler(self.w, self.st, {}, self.ctl)

    def test_press_then_release_hand_spans_to_the_pipeline(self):
        import time
        seen = {}
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 2}

        def fake_run(st, cfg, ctl, wav=None, spans=None, turn_id=None):
            seen["spans"] = spans
            ctl["busy"].clear()
        with mock.patch.object(self.w.pipeline, "record_start",
                               return_value=rec), \
             mock.patch.object(self.w.pipeline, "record_stop",
                               return_value="x.wav"), \
             mock.patch.object(self.w.speech, "stop"), \
             mock.patch.object(self.w, "_rec_watchdog"), \
             mock.patch.object(self.w, "_run_listen", fake_run), \
             mock.patch.object(self.w, "dlog"):
            r1 = self.handle({"cmd": "listen", "phase": "start",
                              "t0": time.time_ns() - 5_000_000})
            self.assertTrue(r1["ok"])
            sp = self.ctl["spans"]
            self.assertEqual(sp.t0_source, "client")
            self.assertGreaterEqual(sp.ms["press"], 5)
            self.assertLess(sp.ms["press"], 500)
            r2 = self.handle({"cmd": "listen", "phase": "stop",
                              "t0": time.time_ns()})
            self.assertTrue(r2["ok"])
            for _ in range(100):
                if "spans" in seen:
                    break
                time.sleep(0.01)
        self.assertIs(seen["spans"], sp)
        self.assertEqual(sp.rel0_source, "client")
        self.assertNotIn("spans", self.ctl)

    def test_press_begins_a_bus_turn_and_hands_its_id_to_the_pipeline(self):
        import tempfile
        import time
        from wisp import state as state_mod
        bus = state_mod.StateBus(
            state_file=pathlib.Path(tempfile.mkdtemp()) / "state.json")
        self.addCleanup(bus.close)
        handle = _user_handler(self.w, bus, {}, self.ctl)
        seen = {}
        rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
               "t0": time.monotonic() - 2}

        def fake_run(st, cfg, ctl, wav=None, spans=None, turn_id=None):
            seen["turn_id"] = turn_id
            ctl["busy"].clear()
        before = bus.current_turn()
        with mock.patch.object(self.w.pipeline, "record_start",
                               return_value=rec), \
             mock.patch.object(self.w.pipeline, "record_stop",
                               return_value="x.wav"), \
             mock.patch.object(self.w.speech, "stop"), \
             mock.patch.object(self.w, "_rec_watchdog"), \
             mock.patch.object(self.w, "_run_listen", fake_run), \
             mock.patch.object(self.w, "dlog"):
            handle({"cmd": "listen", "phase": "start"})
            started = bus.current_turn()
            self.assertNotEqual(started, before)
            self.assertEqual(bus.snapshot()["status"], "listening")
            self.assertEqual(bus.snapshot()["turn_id"], started)
            handle({"cmd": "listen", "phase": "stop"})
            for _ in range(100):
                if "turn_id" in seen:
                    break
                time.sleep(0.01)
        self.assertEqual(seen["turn_id"], started)

    def test_cmd_trigger_sends_client_timestamp(self):
        sent = {}
        with mock.patch.object(self.w.ipc, "send",
                               side_effect=lambda c, **k: sent.update(c)
                               or {"ok": True}):
            self.w.cmd_trigger({}, "start")
        self.assertIsInstance(sent["t0"], int)
        self.assertGreater(sent["t0"], 1_600_000_000_000_000_000)


class TestHandlerActionStream(unittest.TestCase):
    """U2: command-line surfaces are stream events too — a pick, a
    spoken-style interrupt, a label verdict each land as a terminal
    entry, so the shell log explains what the daemon did."""

    def setUp(self):
        import importlib.machinery
        import importlib.util
        import threading
        path = str(pathlib.Path(__file__).resolve().parent.parent / "wispd")
        loader = importlib.machinery.SourceFileLoader("wispd_mod", path)
        spec = importlib.util.spec_from_loader("wispd_mod", loader)
        self.w = importlib.util.module_from_spec(spec)
        loader.exec_module(self.w)
        import tempfile
        from wisp import state as state_mod, cancel
        self.bus = state_mod.StateBus(
            state_file=pathlib.Path(tempfile.mkdtemp()) / "state.json")
        self.addCleanup(self.bus.close)
        self.cancel = cancel
        self.threading = threading

    def handle(self, ctl=None):
        c = {"stop": self.threading.Event(),
             "busy": self.threading.Event(),
             "interrupt": self.threading.Event(),
             "choice_event": self.threading.Event(),
             "choice_pick": ""}
        if ctl:
            c.update(ctl)
        return _user_handler(self.w, self.bus, {}, c)

    def actions(self, kind=None):
        acts = self.bus.snapshot()["actions"]
        return acts if kind is None else \
            [a for a in acts if a["kind"] == kind]

    def test_a_resolved_pick_lands_done(self):
        broker = self.cancel.PromptBroker()
        out_box = {}

        def wait():
            out_box["pick"] = broker.waiter()(5, prompt_id="p1",
                                              options=["yes", "no"])
        th = self.threading.Thread(target=wait, daemon=True)
        th.start()
        for _ in range(100):
            if broker.pending_id:
                break
            import time
            time.sleep(0.01)
        r = self.handle({"broker": broker})(
            {"cmd": "choice", "pick": "yes", "prompt_id": "p1"})
        self.assertTrue(r["ok"])
        th.join(2)
        e = self.actions("choice")[-1]
        self.assertEqual(e["status"], "done")
        self.assertEqual(e["label"], "yes")

    def test_a_stale_pick_is_a_visible_failed_event(self):
        broker = self.cancel.PromptBroker()  # nothing pending
        r = self.handle({"broker": broker})(
            {"cmd": "choice", "pick": "yes", "prompt_id": "p9"})
        self.assertFalse(r["ok"])
        e = self.actions("choice")[-1]
        self.assertEqual(e["status"], "failed")
        self.assertEqual(e["reason"], "stale_prompt")

    def test_bad_index_records_the_refusal(self):
        broker = self.cancel.PromptBroker()
        r = self.handle({"broker": broker})(
            {"cmd": "choice", "index": "bogus"})
        self.assertEqual(r["error"], "bad_index")
        self.assertEqual(self.actions("choice")[-1]["reason"],
                         "bad_index")

    def test_interrupt_lands_as_a_done_event(self):
        with mock.patch.object(self.w.speech, "stop"):
            r = self.handle()({"cmd": "interrupt"})
        self.assertTrue(r["ok"])
        e = self.actions("interrupt")[-1]
        self.assertEqual(e["status"], "done")

    def test_label_lands_with_its_result(self):
        with mock.patch("wisp.learn.label_last",
                        return_value="labeled correct: t1") as lab:
            r = self.handle()({"cmd": "label", "label": "correct"})
        lab.assert_called_once()
        self.assertTrue(r["ok"])
        e = self.actions("label")[-1]
        self.assertEqual((e["status"], e["reason"]),
                         ("done", "labeled correct: t1"))

    def test_label_refusal_is_failed_not_silent(self):
        with mock.patch("wisp.learn.label_last",
                        return_value="SKIP (no completed turn)"):
            r = self.handle()({"cmd": "label", "label": "wrong"})
        self.assertTrue(r["ok"])  # command ran; the outcome failed
        self.assertEqual(self.actions("label")[-1]["status"], "failed")

    def test_label_passes_turn_and_types_the_reply(self):
        with mock.patch("wisp.learn.label_last",
                        return_value="not_ratable: turn b2 was cancelled"
                        ) as lab:
            r = self.handle()({"cmd": "label", "label": "correct",
                               "turn": "b2"})
        self.assertEqual(lab.call_args.kwargs.get("turn"), "b2")
        self.assertEqual(r["status"], "not_ratable")
        self.assertEqual(self.actions("label")[-1]["status"], "failed")

    def test_label_ok_reply_has_status_ok(self):
        with mock.patch("wisp.learn.label_last",
                        return_value="labeled correct: t1"):
            r = self.handle()({"cmd": "label", "label": "correct"})
        self.assertEqual(r["status"], "ok")

    # -- rate_prompt (U2): the daemon asks the panel for a note ----------
    def _decisions(self, *rows):
        from wisp import config, learn
        d = pathlib.Path(tempfile.mkdtemp())
        dec, lab = d / "decisions.jsonl", d / "labels.jsonl"
        dec.write_text("".join(json.dumps(r) + "\n" for r in rows))
        for obj, name, val in ((config, "DECISIONS", dec),
                               (learn, "LABELS_FILE", lab)):
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)
        return lab

    def _rows(self):
        return [{"ts": "t1", "turn": "A1", "result": "ANSWERED x"},
                {"ts": "t2", "turn": "B2", "result": "ANSWERED y"}]

    def prompt(self):
        return self.bus.state.snapshot().get("rate_prompt")

    def test_wrong_without_turn_publishes_rate_prompt_for_that_turn(self):
        self._decisions(*self._rows())
        r = self.handle()({"cmd": "label", "label": "incorrect"})
        self.assertEqual(r["status"], "ok")
        self.assertEqual(self.prompt(), {"turn": "B2"})

    def test_wrong_with_turn_prompts_for_that_turn(self):
        self._decisions(*self._rows())
        self.handle()({"cmd": "label", "label": "incorrect", "turn": "A1"})
        self.assertEqual(self.prompt(), {"turn": "A1"})

    def test_good_never_prompts(self):
        self._decisions(*self._rows())
        self.handle()({"cmd": "label", "label": "correct"})
        self.assertIsNone(self.prompt())

    def test_stopped_turn_takes_the_note_as_cut_short(self):
        # the owner can still say what went wrong on a turn they stopped
        lab = self._decisions({"ts": "t9", "turn": "C3",
                               "result": "CANCELLED (user)"})
        r = self.handle()({"cmd": "label", "label": "incorrect",
                           "turn": "C3", "note": "wrong tab"})
        self.assertEqual(r["status"], "ok", r)
        row = json.loads(lab.read_text().splitlines()[-1])
        self.assertEqual((row["label"], row["note"]),
                         ("cut-short", "wrong tab"))

    def test_unknown_turn_still_refuses(self):
        self._decisions({"ts": "t9", "turn": "C3",
                         "result": "CANCELLED (user)"})
        r = self.handle()({"cmd": "label", "label": "incorrect",
                           "turn": "zz"})
        self.assertEqual(r["status"], "not_found")
        self.assertIsNone(self.prompt())

    def test_second_press_skips_the_open_note_and_writes_nothing(self):
        lab = self._decisions(*self._rows())
        h = self.handle()
        h({"cmd": "label", "label": "incorrect"})
        n = len(lab.read_text().splitlines())
        r = h({"cmd": "label", "label": "incorrect"})
        self.assertTrue(r["ok"])
        self.assertIsNone(self.prompt())
        self.assertEqual(len(lab.read_text().splitlines()), n)

    def test_saving_the_note_relabels_the_turn_and_clears_the_prompt(self):
        lab = self._decisions(*self._rows())
        h = self.handle()
        h({"cmd": "label", "label": "incorrect"})
        h({"cmd": "label", "label": "incorrect", "turn": "B2",
           "note": "wrong app"})
        self.assertIsNone(self.prompt())
        last = json.loads(lab.read_text().splitlines()[-1])
        self.assertEqual((last["ref"], last["note"]), ("t2", "wrong app"))

    def test_skip_clears_the_prompt_without_a_label(self):
        lab = self._decisions(*self._rows())
        h = self.handle()
        h({"cmd": "label", "label": "incorrect"})
        n = len(lab.read_text().splitlines())
        r = h({"cmd": "label", "label": "skip"})
        self.assertTrue(r["ok"])
        self.assertIsNone(self.prompt())
        self.assertEqual(len(lab.read_text().splitlines()), n)

    def test_a_new_turn_clears_the_prompt(self):
        self._decisions(*self._rows())
        self.handle()({"cmd": "label", "label": "incorrect"})
        t = self.bus.begin_turn()
        self.bus.publish(t, status="listening")
        self.assertIsNone(self.prompt())

    def test_suggestion_pick_resolves_the_card_entry(self):
        # the card's stream entry resolves by kind when the pick lands
        self.bus.action_add("suggestion", "try x", status="awaiting",
                            options=["suggestion:not now",
                                     "suggestion:never"])
        with mock.patch("wisp.suggest._mark"):  # keep the run test-only
            r = self.handle()({"cmd": "choice",
                               "pick": "suggestion:not now"})
        self.assertTrue(r["ok"])
        e = self.actions("suggestion")[-1]
        self.assertEqual((e["status"], e["reason"]),
                         ("cancelled", "snoozed"))

    def test_index_pick_records_the_option_not_dismiss(self):
        # an index pick resolved against the pending options lands in
        # the stream as the picked label, never "(dismiss)"
        broker = self.cancel.PromptBroker()
        out_box = {}

        def wait():
            out_box["pick"] = broker.waiter()(
                5, prompt_id="p1", options=["alpha", "beta", "gamma"])
        th = self.threading.Thread(target=wait, daemon=True)
        th.start()
        for _ in range(200):
            if broker.pending_id == "p1":
                break
            import time
            time.sleep(0.005)
        r = self.handle({"broker": broker})(
            {"cmd": "choice", "prompt_id": "p1", "index": 2})
        self.assertTrue(r["ok"])
        th.join(2)
        e = self.actions("choice")[-1]
        self.assertEqual((e["status"], e["label"]), ("done", "beta"))

    def test_dictate_correct_failure_carries_an_error_key(self):
        # contract: an ok:false reply must also carry `error` — shells
        # read it for the refusal toast
        with mock.patch("wisp.dictate.add_correction",
                        return_value="SKIP (heard and meant are empty)"):
            r = self.handle()({"cmd": "dictate_correct",
                               "heard": "", "meant": ""})
        self.assertFalse(r["ok"])
        self.assertIn("SKIP", r["error"])
        e = self.actions("dictation")[-1]
        self.assertEqual(e["status"], "failed")

    def test_dictate_correct_ok_has_no_error_payload(self):
        with mock.patch("wisp.dictate.add_correction",
                        return_value="learned: teh -> the"):
            r = self.handle()({"cmd": "dictate_correct",
                               "heard": "teh", "meant": "the"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["error"], "")

    def test_good_rating_of_the_prompted_turn_clears_the_prompt(self):
        self._decisions(*self._rows())
        h = self.handle()
        h({"cmd": "label", "label": "incorrect"})
        self.assertEqual(self.prompt(), {"turn": "B2"})
        h({"cmd": "label", "label": "correct", "turn": "B2"})
        self.assertIsNone(self.prompt())

    def test_good_rating_of_another_turn_keeps_the_prompt(self):
        self._decisions(*self._rows())
        h = self.handle()
        h({"cmd": "label", "label": "incorrect"})
        h({"cmd": "label", "label": "correct", "turn": "A1"})
        self.assertEqual(self.prompt(), {"turn": "B2"})

    def test_noted_label_of_another_turn_keeps_the_open_prompt(self):
        lab = self._decisions(*self._rows())
        h = self.handle()
        h({"cmd": "label", "label": "incorrect"})
        h({"cmd": "label", "label": "incorrect", "turn": "A1",
           "note": "old one"})
        rows = [json.loads(x) for x in lab.read_text().splitlines()]
        self.assertEqual(rows[-1]["ref"], "t1")
        self.assertEqual(rows[-1]["note"], "old one")
        self.assertEqual(self.prompt(), {"turn": "B2"})

    def test_a_new_typed_turn_takes_the_prompt_down(self):
        # typed `ask` never passes through status=listening
        self._decisions(*self._rows())
        self.handle()({"cmd": "label", "label": "incorrect"})
        self.assertEqual(self.prompt(), {"turn": "B2"})
        self.bus.begin_turn()
        self.assertIsNone(self.prompt())


class TestSuggestionRun(unittest.TestCase):
    """_run_suggestion: interrupt edge-detection (a stale shared latch
    must not abort the run; a mid-run stop still cancels), terminal
    transitions clear the prompt surface, busy always releases."""

    def setUp(self):
        import importlib.machinery
        import importlib.util
        import threading
        path = str(pathlib.Path(__file__).resolve().parent.parent / "wispd")
        loader = importlib.machinery.SourceFileLoader("wispd_sug", path)
        spec = importlib.util.spec_from_loader("wispd_sug", loader)
        self.w = importlib.util.module_from_spec(spec)
        loader.exec_module(self.w)
        import tempfile
        from wisp import state as state_mod, cancel
        self.bus = state_mod.StateBus(
            state_file=pathlib.Path(tempfile.mkdtemp()) / "state.json")
        self.addCleanup(self.bus.close)
        self.ctl = {"stop": threading.Event(), "busy": threading.Event(),
                    "interrupt": threading.Event(),
                    "choice_event": threading.Event(), "choice_pick": "",
                    "broker": cancel.PromptBroker(),
                    "rec_lock": threading.Lock(),
                    "token": cancel.CancelToken()}

    def _run(self):
        self.w._run_suggestion(self.bus, {"agent": {}}, self.ctl, "do x")

    def test_stale_interrupt_latch_does_not_abort_the_run(self):
        # a leftover `interrupt` from a previous turn's stop is a level,
        # not an edge — the suggestion run must still execute
        self.w._interrupt(self.ctl)          # stale latch + seq bump
        with mock.patch("wisp.act.run_act_loop",
                        return_value="ACTED (1 steps): ok") as run:
            self._run()
        run.assert_called_once()
        self.assertEqual(self.bus.status, "done")
        e = [a for a in self.bus.snapshot()["actions"]
             if a["kind"] == "route"][-1]
        self.assertEqual(e["status"], "done")

    def test_interrupt_during_the_run_cancels_it(self):
        # an interrupt ARRIVING mid-run (seq edge) cancels the run's
        # token — observed through `interrupted=`
        seen = {}

        def fake_loop(*a, **kw):
            seen["interrupted"] = kw.get("interrupted")
            self.w._interrupt(self.ctl)      # the edge mid-run
            import time
            time.sleep(0.3)                  # let the bridge thread fire
            return "INTERRUPTED (user)" if seen["interrupted"]() \
                else "ACTED (0 steps): missed the stop"

        with mock.patch("wisp.act.run_act_loop", side_effect=fake_loop):
            self._run()
        self.assertEqual(self.bus.result, "INTERRUPTED (user)")

    def test_prompt_surface_cleared_on_terminal(self):
        # a parked card's fields can't outlive the run — choices,
        # prompt_id and confirm are cleared on the done transition
        with mock.patch("wisp.act.run_act_loop",
                        return_value="ACTED (1 steps): ok"):
            self._run()
        snap = self.bus.snapshot()
        self.assertEqual(snap["choices"], [])
        self.assertEqual(snap["prompt_id"], "")
        self.assertIsNone(snap["confirm"])

    def test_busy_releases_even_on_error(self):
        self.ctl["busy"].set()   # dispatch set it before spawning
        with mock.patch("wisp.act.run_act_loop",
                        side_effect=RuntimeError("boom")):
            self._run()
        self.assertFalse(self.ctl["busy"].is_set())
        self.assertEqual(self.bus.status, "error")


class BargeInTests(unittest.TestCase):
    """Phase 7 / R8: a press while Wisp is thinking talks over it."""

    def setUp(self):
        import importlib.machinery
        import importlib.util
        import tempfile
        import threading
        from wisp import cancel, state as state_mod
        path = str(pathlib.Path(__file__).resolve().parent.parent / "wispd")
        loader = importlib.machinery.SourceFileLoader("wispd_bi", path)
        spec = importlib.util.spec_from_loader("wispd_bi", loader)
        self.w = importlib.util.module_from_spec(spec)
        loader.exec_module(self.w)
        self.bus = state_mod.StateBus(
            state_file=pathlib.Path(tempfile.mkdtemp()) / "state.json")
        self.addCleanup(self.bus.close)
        self.token = cancel.CancelToken()
        self.ctl = {"stop": threading.Event(), "busy": threading.Event(),
                    "interrupt": threading.Event(),
                    "choice_event": threading.Event(), "choice_pick": "",
                    "rec": None, "rec_lock": threading.Lock(),
                    "token": self.token}
        self.ctl["busy"].set()
        self.handle = _user_handler(self.w, self.bus, {}, self.ctl)
        self.rec = {"proc": mock.Mock(), "sampler_stop": mock.Mock(),
                    "t0": 0}

    def press(self):
        with mock.patch.object(self.w.pipeline, "record_start",
                               return_value=self.rec), \
             mock.patch.object(self.w.speech, "stop") as stop, \
             mock.patch.object(self.w, "_rec_watchdog"), \
             mock.patch.object(self.w, "dlog"):
            out = self.handle({"cmd": "listen", "phase": "start"})
        return out, stop

    def test_press_while_deciding_cancels_it_and_starts_a_new_turn(self):
        turn = self.bus.begin_turn()
        self.bus.turn(turn).transition("deciding", transcript="open it")
        # the running turn releases busy when its token is cancelled
        self.token.register_close(self.ctl["busy"].clear)
        out, stop = self.press()
        self.assertTrue(out["ok"])
        self.assertTrue(self.token.cancelled)
        self.assertEqual(self.bus.snapshot()["status"], "listening")
        self.assertNotEqual(self.bus.current_turn(), turn)
        self.assertNotIn("mini", self.ctl)
        stop.assert_called()

    def test_press_while_acting_stays_an_interjection(self):
        turn = self.bus.begin_turn()
        self.bus.turn(turn).transition("acting")
        out, _ = self.press()
        self.assertEqual(out.get("mini"), "stop")
        self.assertFalse(self.token.cancelled)
        self.assertEqual(self.bus.current_turn(), turn)

    def test_press_with_a_prompt_pending_answers_it_instead(self):
        turn = self.bus.begin_turn()
        self.bus.turn(turn).transition("deciding")
        self.ctl["broker"] = mock.Mock(pending_id="p1")
        out, _ = self.press()
        self.assertEqual(out.get("mini"), "choice")
        self.assertFalse(self.token.cancelled)

    def test_barge_in_that_cannot_release_busy_falls_back(self):
        turn = self.bus.begin_turn()
        self.bus.turn(turn).transition("deciding")
        with mock.patch.object(self.w, "BARGE_IN_WAIT_S", 0.05):
            out, _ = self.press()
        self.assertTrue(self.token.cancelled)
        self.assertEqual(out.get("mini"), "stop")


class BusyVoiceAnswerBindingTests(unittest.TestCase):
    """A busy-turn spoken answer resolves only the prompt that was live
    when its recording started (real PromptBroker, mocked STT/TTS)."""

    press = BargeInTests.press

    def setUp(self):
        BargeInTests.setUp(self)
        from wisp import cancel
        self.broker = cancel.PromptBroker()
        self.ctl["broker"] = self.broker
        self.turn = self.bus.begin_turn()
        self.bus.turn(self.turn).transition("acting")
        self.results = {}
        self.threads = []
        self.addCleanup(self._join)

    def _join(self):
        for t in self.threads:
            t.join(2)

    def park(self, pid, options):
        out = self.results.setdefault(pid, [])
        wait = self.broker.waiter()
        t = threading.Thread(
            target=lambda: out.append(wait(5, prompt_id=pid, options=options)),
            daemon=True)
        t.start()
        self.threads.append(t)
        deadline = time.monotonic() + 2
        while self.broker.pending_id != pid and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual(self.broker.pending_id, pid)

    def end_prompt(self, pid):
        self.assertTrue(self.broker.offer(pick="", prompt_id=pid)["ok"])
        deadline = time.monotonic() + 2
        while self.broker.pending_id and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual(self.broker.pending_id, "")

    def release(self, text):
        with mock.patch.object(self.w.pipeline, "record_stop",
                               return_value=b"wav"), \
             mock.patch.object(self.w.pipeline, "transcribe",
                               return_value=text), \
             mock.patch.object(self.w.speech, "speak") as speak, \
             mock.patch.object(self.w._trace, "emit") as emit, \
             mock.patch.object(self.w, "dlog"):
            out = self.handle({"cmd": "listen", "phase": "stop"})
        return out, speak, emit

    def actions(self):
        return [a for a in self.bus.snapshot().get("actions", [])
                if a.get("kind") == "choice"]

    def stale_events(self, emit):
        return [c for c in emit.call_args_list
                if c.args[1] == "choice_voice_stale"]

    def test_replacement_prompt_is_not_answered_by_earlier_speech(self):
        self.park("pA", ["yes", "no"])
        out, _ = self.press()
        self.assertEqual(out.get("mini"), "choice")
        self.end_prompt("pA")
        self.park("pB", ["yes", "always", "no"])
        out, speak, emit = self.release("yes")
        self.assertFalse(out.get("mapped"))
        self.assertEqual(self.broker.pending_id, "pB")
        self.assertEqual(self.broker.pending()["options"],
                         ["yes", "always", "no"])
        self.assertEqual(self.actions(), [])
        speak.assert_not_called()
        stale = self.stale_events(emit)
        self.assertEqual(len(stale), 1)
        self.assertNotIn("yes", repr(stale[0]))
        self.end_prompt("pB")
        self.assertEqual(self.results["pB"], [None])

    def test_same_prompt_still_pending_is_answered_with_its_id(self):
        self.park("pA", ["yes", "no"])
        self.press()
        out, _, emit = self.release("yes")
        self.assertTrue(out["ok"])
        self.threads[0].join(2)
        self.assertEqual(self.results["pA"], ["yes"])
        self.assertEqual(self.stale_events(emit), [])
        self.assertEqual(len(self.actions()), 1)

    def test_prompt_ended_with_no_replacement_is_discarded_quietly(self):
        self.park("pA", ["yes", "no"])
        self.press()
        self.end_prompt("pA")
        out, speak, emit = self.release("yes")
        self.assertIs(out.get("mapped"), False)
        speak.assert_not_called()
        self.assertEqual(self.actions(), [])
        self.assertEqual(len(self.stale_events(emit)), 1)

    def test_free_form_replacement_does_not_take_the_utterance(self):
        self.park("pA", ["yes", "no"])
        self.press()
        self.end_prompt("pA")
        self.park("pB", None)
        out, speak, _ = self.release("yes please")
        self.assertFalse(out.get("mapped"))
        self.assertEqual(self.broker.pending_id, "pB")
        self.assertEqual(self.actions(), [])
        speak.assert_not_called()
        self.end_prompt("pB")
        self.assertEqual(self.results["pB"], [None])

    def test_same_id_with_different_options_is_discarded(self):
        self.park("pA", ["yes", "no"])
        self.press()
        self.end_prompt("pA")
        self.park("pA", ["yes", "always", "no"])
        out, _, emit = self.release("yes")
        self.assertFalse(out.get("mapped"))
        self.assertEqual(self.actions(), [])
        self.assertEqual(len(self.stale_events(emit)), 1)

    def test_spoken_stop_after_a_replacement_still_interrupts(self):
        self.park("pA", ["yes", "no"])
        self.press()
        self.end_prompt("pA")
        self.park("pB", ["yes", "always", "no"])
        out, speak, _ = self.release("stop")
        self.assertTrue(self.token.cancelled)
        self.assertTrue(self.ctl["interrupt"].is_set())
        self.assertEqual(self.broker.pending_id, "pB")
        speak.assert_not_called()

    def test_press_with_no_prompt_is_a_stop_capture_without_snapshot(self):
        out, _ = self.press()
        self.assertEqual(out.get("mini"), "stop")
        self.assertNotIn("voice_prompt", self.rec)


if __name__ == "__main__":
    unittest.main()
