#!/usr/bin/env python3
import pathlib
import shutil
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import pipeline, platform              

class SttPromptTest(unittest.TestCase):
    def test_local_whisper_gets_prompt(self):
        from unittest import mock
        import pathlib, tempfile
        wav = pathlib.Path(tempfile.mkdtemp()) / "a.wav"
        wav.write_bytes(b"x")
        cfg = {"stt": {"provider": "local", "prompt": "Omarchy, Wisp"}}
        calls = {}
        def fake_run(argv, **kw):
            calls["argv"] = argv
            class R: stdout = "hello omarchy"
            return R()
        import tempfile as _tf
        from wisp import vocab as _v
        import sys
        _true = pathlib.Path(shutil.which("true") or sys.executable)
        with mock.patch.object(_v, "CACHE",
                               pathlib.Path(_tf.mkdtemp()) / "v.txt"),\
             mock.patch.object(pipeline.config, "WHISPER_BIN", _true),\
             mock.patch.object(pipeline.config, "whisper_model",
                               lambda c: _true),\
             mock.patch.object(pipeline.subprocess, "run", fake_run):
            out = pipeline.transcribe(wav, cfg)
        self.assertIn("--prompt", calls["argv"])
        pi = calls["argv"].index("--prompt")
        self.assertIn("Omarchy", calls["argv"][pi + 1])
        self.assertEqual(out, "hello omarchy")


class VocabTest(unittest.TestCase):
    def test_collect_is_short_and_skips_the_app_inventory(self):
        import tempfile
        from unittest import mock
        from wisp import vocab
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "harness.json").write_text(
            '{"apps": {"retroarch": {}, "discord": {}}}')
        with mock.patch.object(vocab, "ACTIVITY", d / "none"),\
             mock.patch("wisp.platform.active_window",
                        return_value={"app": ""}):
            terms = vocab.collect({"stt": {"prompt": "Omarchy, Jev"}})
        low = [t.lower() for t in terms]
        self.assertNotIn("retroarch", low)
        self.assertIn("omarchy", low)
        self.assertIn("jev", low)

    def test_static_when_disabled(self):
        from wisp import vocab
        out = vocab.build({"stt": {"prompt": "static",
                                   "vocab_dynamic": "false"}})
        self.assertEqual(out, "static")


class TurnSpansTest(unittest.TestCase):

    def _run(self, spans=None, shot_s=0.2, jev_s=0.05, route="answer"):
        import tempfile
        import time
        from unittest import mock
        from wisp import trace
        d = pathlib.Path(tempfile.mkdtemp())
        tf = d / "trace.jsonl"
        logged = {}
        st = mock.Mock()
        st.transition = lambda s, **kw: None

        def slow_shot():
            time.sleep(shot_s)
            return None

        cfg = {"audio": {"seconds": "0"}, "agent": {},
               "brain": {"router": "chat"}}
        from wisp import session as sess              
        from wisp import memory as mem              
        with mock.patch.object(trace, "TRACE_FILE", tf),\
             mock.patch.object(pipeline, "record",
                               return_value=d / "x.wav"),\
             mock.patch.object(pipeline, "transcribe", return_value="hello"),\
             mock.patch.object(pipeline, "capture_screen", slow_shot),\
             mock.patch.object(pipeline, "execute", return_value="ANSWERED"),\
             mock.patch.object(pipeline, "ask_chat", return_value="hi"),\
             mock.patch.object(pipeline, "active_window", return_value={}),\
             mock.patch.object(pipeline, "notify"),\
             mock.patch.object(pipeline.speech, "speak", return_value=None),\
             mock.patch.object(mem, "context_block", return_value=""),\
             mock.patch.object(sess, "append_turn"),\
             mock.patch.object(sess, "tail", return_value=[]),\
             mock.patch.object(sess, "as_text", return_value=""),\
             mock.patch.object(pipeline, "log_decision",
                               side_effect=lambda r: logged.update(r)):
            trace.reset_cache()
            kw = {"spans": spans} if spans is not None else {}
            rc = pipeline.run_listen(cfg, st, wav=d / "x.wav", **kw)
            evs = trace.read(tf, kind="span", tail=100)
            trace.reset_cache()
        self.assertEqual(rc, 0)
        return logged, {e["step"]: e for e in evs}

    def test_route_excludes_screenshot_time(self):
                                                                       
                                                                          
        logged, spans = self._run(shot_s=0.5, jev_s=0.05)
        self.assertGreaterEqual(spans["screenshot"]["ms"], 490)
        self.assertGreaterEqual(spans["context"]["ms"], 490)
        self.assertLess(spans["context"]["ms"], 900)
        self.assertLess(spans["route"]["ms"], 400)

    def test_all_named_spans_present_on_answer_path(self):
        _, spans = self._run()
        for name in ("stt", "context", "route", "done", "screenshot",
                     "hyprctl", "memory", "goal", "tts_start"):
            self.assertIn(name, spans)

    def test_legacy_keys_still_logged_and_derived(self):
        logged, spans = self._run()
        t = logged["timing_ms"]
        for k in ("record_ms", "stt_ms", "jev_ms", "act_ms"):
            self.assertIn(k, t)
        self.assertEqual(t["stt_ms"], spans["stt"]["ms"])
        self.assertEqual(t["jev_ms"], spans["context"]["ms"]
                         + spans["route"]["ms"])
                                                                       
                                                                  
        self.assertGreaterEqual(t["jev_ms"], 200)

    def test_supplied_spans_object_is_used(self):
        from wisp import trace
        sp = trace.Spans()
        sp.record("press", sp.t0)
        _, spans = self._run(spans=sp)
        self.assertIn("press", spans)
        self.assertEqual(spans["press"]["data"]["t0_source"], "daemon")


class LevelSamplerTest(unittest.TestCase):

    def _run(self, nbytes=None):
        import io
        from unittest import mock

        reads = []

        class Rec(io.BytesIO):
            def read(self, n=-1):
                reads.append(n)
                return super().read(n)
        nbytes = pipeline._LEVEL_WINDOW * 10 if nbytes is None else nbytes
        fake = mock.Mock()
        fake.stdout = Rec(bytes([200, 60] * (nbytes // 2)))
        fake.poll.return_value = 0
        levels = []
        st = mock.Mock()
        st.set_level = levels.append
        with mock.patch("wisp.platform.sampler_cmd", return_value=["x"]),\
                mock.patch.object(pipeline.subprocess, "Popen",
                                  return_value=fake):
            pipeline._amplitude_sampler(None, st, None)
        return reads, levels

    def test_reads_are_one_level_window(self):
                                                                       
        reads, _ = self._run()
        self.assertTrue(reads)
        self.assertEqual(max(reads), pipeline._LEVEL_WINDOW)

    def test_every_window_is_published(self):
        _, levels = self._run(pipeline._LEVEL_WINDOW * 10)
        self.assertEqual(len(levels), 10)
        self.assertTrue(all(0.0 <= v <= 1.0 for v in levels))

    def test_level_window_is_one_tenth_second_of_the_stream(self):
                                                                         
                                                                           
        self.assertEqual(pipeline._SAMPLER_HZ // 10, pipeline._LEVEL_WINDOW)
        self.assertEqual(pipeline._LEVEL_WINDOW, 800)

    def test_sampler_asks_for_a_rate_alsa_honours(self):
                                                                         
                                                                        
        with mock.patch("wisp.platform._which", return_value="/usr/bin/arecord"):
            cmd = platform.sampler_cmd(None)
        self.assertIsNotNone(cmd)
        rate = int(cmd[cmd.index("-r") + 1])
        self.assertGreaterEqual(rate, 2000)
        self.assertIn("-t", cmd)
        self.assertEqual(cmd[cmd.index("-t") + 1], "raw")


class PretranscribedVoicePipelineTest(unittest.TestCase):
    def test_run_listen_passes_pretranscribed_voice_and_language(self):
        from wisp import trace
        seen = {}

        def capture(ctx):
            seen.update(voice_text=ctx.voice_text, voice_lang=ctx.voice_lang)
            return False

        with mock.patch.object(pipeline, "capture_stage", capture),\
                mock.patch.object(trace, "emit"):
            rc = pipeline.run_listen({"audio": {}, "agent": {}},
                                     mock.Mock(), voice_text="scroll down",
                                     voice_lang="es")
        self.assertEqual(rc, 0)
        self.assertEqual(seen, {"voice_text": "scroll down",
                                "voice_lang": "es"})


class BusPipelineTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from wisp import state as state_mod
        self.f = pathlib.Path(tempfile.mkdtemp()) / "state.json"
        self.bus = state_mod.StateBus(state_file=self.f)
        self.addCleanup(self.bus.close)

    def test_end_speaking_ignored_after_a_new_turn_began(self):
        t1 = self.bus.begin_turn()
        h1 = self.bus.turn(t1)
        h1.transition("speaking", answer="hello")
        self.bus.begin_turn()                                   
        seq = self.bus.snapshot()["seq"]
        pipeline._end_speaking(h1)()
        self.assertEqual(self.bus.snapshot()["seq"], seq)
        self.assertEqual(self.bus.snapshot()["status"], "speaking")

    def test_end_speaking_flips_to_done_in_same_turn(self):
        h = self.bus.turn(self.bus.begin_turn())
        h.transition("speaking", answer="hello")
        pipeline._end_speaking(h)()
        self.assertEqual(self.bus.snapshot()["status"], "done")

    def test_run_listen_adopts_turn_and_stamps_it(self):
        import tempfile
        from unittest import mock
        from wisp import trace
        d = pathlib.Path(tempfile.mkdtemp())
        tid = self.bus.begin_turn()
        with mock.patch.object(trace, "TRACE_FILE", d / "t.jsonl"),\
                mock.patch.object(pipeline, "transcribe", return_value=""),\
                mock.patch.object(pipeline, "notify"):
            wav = d / "x.wav"
            wav.write_bytes(b"x")
            rc = pipeline.run_listen({"audio": {}, "agent": {}}, self.bus,
                                     wav=wav, turn_id=tid)
        self.assertEqual(rc, 0)
        snap = self.bus.snapshot()
        self.assertEqual(snap["turn_id"], tid)
        self.assertEqual(snap["result"], "heard nothing")

    def test_run_listen_begins_its_own_turn_when_none_given(self):
        import tempfile
        from unittest import mock
        from wisp import trace
        d = pathlib.Path(tempfile.mkdtemp())
        before = self.bus.current_turn()
        with mock.patch.object(trace, "TRACE_FILE", d / "t.jsonl"),\
                mock.patch.object(pipeline, "transcribe", return_value=""),\
                mock.patch.object(pipeline, "notify"):
            wav = d / "x.wav"
            wav.write_bytes(b"x")
            pipeline.run_listen({"audio": {}, "agent": {}}, self.bus,
                                wav=wav)
        self.assertNotEqual(self.bus.snapshot()["turn_id"], before)
