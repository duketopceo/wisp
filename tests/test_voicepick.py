#!/usr/bin/env python3
import importlib.machinery
import importlib.util
import os
import pathlib
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import cancel, voicepick              


class MapPickTest(unittest.TestCase):
    CONFIRM = ["close Slack — yes", "no"]
    APPS = ["app:firefox", "app:slack", "app:godot"]

    def pick(self, text, options=None):
        return voicepick.map_pick(
            text, self.CONFIRM if options is None else options)

                                                                    
    def test_affirmations_pick_the_yes_side(self):
        for u in ("yes", "yeah", "yep", "do it", "go ahead", "allow",
                  "confirm", "sure, go for it", "okay"):
            self.assertEqual(self.pick(u), 0, u)

    def test_denials_pick_the_no_side(self):
        for u in ("no", "nope", "don't", "cancel", "deny",
                  "do not do it", "never mind"):
            self.assertEqual(self.pick(u), 1, u)

    def test_negation_beats_an_embedded_affirmation(self):
        self.assertEqual(self.pick("don't go ahead"), 1)

    def test_affirm_against_nonconfirm_falls_through(self):
                                                            
        self.assertIsNone(self.pick("yes", self.APPS))

                                                                    
    def test_ordinals_and_digits(self):
        self.assertEqual(self.pick("the second one", self.APPS), 1)
        self.assertEqual(self.pick("first", self.APPS), 0)
        self.assertEqual(self.pick("three", self.APPS), 2)
        self.assertEqual(self.pick("2", self.APPS), 1)

    def test_out_of_range_ordinal_maps_nothing(self):
        self.assertIsNone(self.pick("the fifth one", self.APPS))
        self.assertIsNone(self.pick("0", self.APPS))

    def test_ordinal_works_on_confirm_cards_too(self):
        self.assertEqual(self.pick("the first option"), 0)

                                                                     
    TRIPLE = ["run close: w1 — yes", "always", "no"]
    HANDOFF = ["needs you: sign in — done", "cancel"]

    def test_three_option_confirm_card(self):
                                                                   
                                                  
        self.assertEqual(self.pick("yes", self.TRIPLE), 0)
        self.assertEqual(self.pick("no", self.TRIPLE), 2)
        self.assertEqual(self.pick("always", self.TRIPLE), 1)
                                                                
                                                                    
        self.assertIsNone(self.pick("the second one", self.TRIPLE))
        self.assertIsNone(self.pick("2", self.TRIPLE))
                                                                       
               
        self.assertIsNone(self.pick("always delete it", self.TRIPLE))

    def test_handoff_done_cancel(self):
        self.assertEqual(self.pick("done", self.HANDOFF), 0)
        self.assertEqual(self.pick("yes", self.HANDOFF), 0)
        self.assertEqual(self.pick("cancel", self.HANDOFF), 1)
        self.assertEqual(self.pick("no", self.HANDOFF), 1)

                                                                     
    def test_option_text_overlap(self):
        self.assertEqual(self.pick("open firefox", self.APPS), 0)
        self.assertEqual(self.pick("godot please", self.APPS), 2)
        self.assertEqual(self.pick("use app:slack", self.APPS), 1)

    def test_overlap_ignores_short_words(self):
                                                          
        self.assertIsNone(self.pick("go for it", self.APPS))
        self.assertIsNone(self.pick("no", self.APPS))

    def test_overlap_case_and_punctuation(self):
        self.assertEqual(self.pick("FIREFOX.", self.APPS), 0)

    def test_ambiguous_and_empty_map_nothing(self):
        self.assertIsNone(self.pick("", self.APPS))
        self.assertIsNone(self.pick("hmm", self.APPS))
        self.assertIsNone(self.pick("yes", []))
        self.assertIsNone(voicepick.map_pick("yes", None))

                                                                      
    def test_is_stop(self):
        for u in ("stop", "cancel", "never mind", "wait", "abort",
                  "no wait hold on"):
            self.assertTrue(voicepick.is_stop(u), u)
        for u in ("", "keep going", "the second one"):
            self.assertFalse(voicepick.is_stop(u), u)


def _load_wispd():
    loader = importlib.machinery.SourceFileLoader(
        "wispd_va", str(ROOT / "wispd"))
    spec = importlib.util.spec_from_loader("wispd_va", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class VoiceAnswerWiringTest(unittest.TestCase):

    def setUp(self):
        self.w = _load_wispd()
        self.ctl = {"stop": threading.Event(), "busy": threading.Event(),
                    "interrupt": threading.Event(),
                    "choice_event": threading.Event(), "choice_pick": "",
                    "rec": None, "rec_lock": threading.Lock(),
                    "broker": cancel.PromptBroker(),
                    "token": cancel.CancelToken()}
        self.st = mock.Mock()
        self.st.current_turn.return_value = "t1"
        handle = self.w._handler(self.st, {}, self.ctl)
        peer = {"pid": os.getpid(), "uid": getattr(os, "getuid", lambda: 0)()}
        self.handle = lambda cmd, peer=peer: handle(cmd, peer)

    def _park(self, options):
        box = {}
        th = threading.Thread(
            target=lambda: box.__setitem__(
                "pick", self.ctl["broker"].waiter()(
                    30, prompt_id="p42", options=options)),
            daemon=True)
        th.start()
        for _ in range(400):
            if self.ctl["broker"].pending_id == "p42":
                return box, th
            time.sleep(0.005)
        self.fail("prompt never went pending")

    def _mini_turn(self, text="yes"):
        self.ctl["busy"].set()
        with mock.patch.object(self.w.pipeline, "record_start",
                               return_value={"t0": time.monotonic() - 1,
                                             "proc": None,
                                             "sampler_stop":
                                             threading.Event()}) as rs,\
             mock.patch.object(self.w.pipeline, "record_stop",
                               return_value=pathlib.Path("/tmp/x.wav")),\
             mock.patch.object(self.w.pipeline, "transcribe",
                               return_value=text):
            press = self.handle({"cmd": "listen"})
            rel = self.handle({"cmd": "listen"})
        return press, rel, rs

    def test_press_while_awaiting_choice_starts_mini_not_busy(self):
        box, th = self._park(["deploy — yes", "no"])
        press, rel, _ = self._mini_turn("yes do it")
        self.assertTrue(press["recording"])
        self.assertEqual(press["mini"], "choice")
        self.assertEqual(rel, {"ok": True})
        th.join(2)
        self.assertEqual(box["pick"], "deploy — yes")

    def test_spoken_no_resolves_the_prompt(self):
        box, th = self._park(["deploy — yes", "no"])
        _, rel, _ = self._mini_turn("nope")
        self.assertEqual(rel, {"ok": True})
        th.join(2)
        self.assertEqual(box["pick"], "no")

    def test_ordinal_picks_the_nth_option(self):
        box, th = self._park(["app:a", "app:b", "app:c"])
        _, rel, _ = self._mini_turn("the third one")
        self.assertEqual(rel, {"ok": True})
        th.join(2)
        self.assertEqual(box["pick"], "app:c")

    def test_unmapped_speech_leaves_the_prompt_pending(self):
        _, th = self._park(["deploy — yes", "no"])
        _, rel, _ = self._mini_turn("um what was the question")
        self.assertTrue(rel["ok"])
        self.assertFalse(rel["mapped"])
        self.assertEqual(self.ctl["broker"].pending_id, "p42")
                                                                     
        self.assertEqual(
            self.ctl["broker"].offer(index=1, prompt_id="p42"),
            {"ok": True})
        th.join(2)

    def test_prompt_timing_out_during_capture_is_not_an_error(self):
        _, th = self._park(["deploy — yes", "no"])
                                                                        
                                                          
        self.ctl["broker"].offer(index=1, prompt_id="p42")
        th.join(2)
        _, rel, _ = self._mini_turn("yes")
        self.assertTrue(rel["ok"])
        self.assertFalse(rel["mapped"])

    def test_mini_release_does_not_start_a_normal_turn(self):
        self._park(["deploy — yes", "no"])
        self.ctl["busy"].set()
        with mock.patch.object(self.w.threading, "Thread") as t,\
             mock.patch.object(self.w.pipeline, "record_start",
                               return_value={"t0": time.monotonic() - 1,
                                             "proc": None,
                                             "sampler_stop":
                                             threading.Event()}),\
             mock.patch.object(self.w.pipeline, "record_stop",
                               return_value=pathlib.Path("/tmp/x.wav")),\
             mock.patch.object(self.w.pipeline, "transcribe",
                               return_value="yes"):
            self.handle({"cmd": "listen"})
            self.handle({"cmd": "listen"})
                                                              
        for c in t.call_args_list:
            self.assertIsNot(c.kwargs.get("target"), self.w._run_listen)

    def test_spoken_stop_cancels_the_running_turn(self):
        self.ctl["busy"].set()                                        
        press, rel, _ = self._mini_turn("stop stop stop")
        self.assertEqual(press["mini"], "stop")
        self.assertEqual(rel["result"], "interrupted")
        self.assertTrue(self.ctl["interrupt"].is_set())
        self.assertTrue(self.ctl["token"].cancelled)

    def test_non_stop_speech_does_not_interrupt(self):
        self.ctl["busy"].set()
        _, rel, _ = self._mini_turn("also make it blue")
        self.assertFalse(rel.get("mapped", True))
        self.assertFalse(self.ctl["interrupt"].is_set())
        self.assertFalse(self.ctl["token"].cancelled)

    def test_idle_press_is_a_normal_recording_not_mini(self):
        with mock.patch.object(self.w.pipeline, "record_start",
                               return_value={"t0": time.monotonic()}) as rs:
            self.st.begin_turn.return_value = "t9"
            self.st.turn.return_value = mock.Mock()
            self.w.speech = mock.Mock()
            self.w._drop_speculation = mock.Mock()
            with mock.patch.object(self.w.pipeline,
                                   "speculative_context",
                                   return_value=mock.Mock()):
                r = self.handle({"cmd": "listen"})
        self.assertTrue(r["recording"])
        self.assertNotIn("mini", r)
        self.assertNotIn("mini", self.ctl)
        rs.assert_called_once()

    def test_stt_failure_is_a_clean_error(self):
        self._park(["deploy — yes", "no"])
        with mock.patch.object(self.w.pipeline, "transcribe",
                               side_effect=RuntimeError("no stt")),\
             mock.patch.object(self.w.pipeline, "record_stop",
                               return_value=pathlib.Path("/tmp/x.wav")):
            self.ctl["mini"] = "choice"
            self.ctl["rec"] = {"t0": time.monotonic() - 1, "proc": None,
                               "sampler_stop": threading.Event()}
            r = self.handle({"cmd": "listen"})
        self.assertEqual(r["error"], "stt_down")
        self.assertIsNone(self.ctl["rec"])
        self.assertNotIn("mini", self.ctl)


class ContinuityTest(unittest.TestCase):

    def test_asked_question_reaches_jev_context(self):
        from wisp import memory as mem, pipeline, session as sess
        from wisp import state as state_mod, trace
        import tempfile
        d = pathlib.Path(tempfile.mkdtemp())
        tf = d / "trace.jsonl"
        st = state_mod.StateBus(state_file=d / "state.json")
        captured = {}
                                                                  
                                                       
        turns = [{"transcript": "check the deployment",
                  "result": "ASK_USER which account?"},
                 {"transcript": "should I fix the connection first",
                  "result": "ASK_USER: fix the connection first?"}]

        def answer(text, cfg, session_text="", **kwargs):
            captured["context"] = session_text
            return "deploying"
        cfg = {"audio": {"seconds": "0"}, "agent": {},
               "brain": {"router": "chat"}}
        with mock.patch.object(trace, "TRACE_FILE", tf),\
             mock.patch.object(sess, "tail", return_value=turns),\
             mock.patch.object(pipeline, "transcribe",
                               return_value="yes do it"),\
             mock.patch.object(pipeline, "capture_screen",
                               return_value=None),\
             mock.patch.object(pipeline, "execute",
                               return_value="ANSWERED"),\
             mock.patch.object(pipeline, "ask_chat", side_effect=answer),\
             mock.patch.object(pipeline, "active_window",
                               return_value={}),\
             mock.patch.object(pipeline, "notify"),\
             mock.patch.object(pipeline.speech, "speak",
                               return_value=None),\
             mock.patch.object(mem, "context_block", return_value=""),\
             mock.patch.object(pipeline, "log_decision"):
            trace.reset_cache()
            rc = pipeline.run_listen(cfg, st, wav=d / "x.wav")
            trace.reset_cache()
        self.assertEqual(rc, 0)
                                                                    
        self.assertIn("wisp: asked: which account?",
                      captured["context"])
        self.assertIn("wisp: asked: fix the connection first?",
                      captured["context"])
        self.assertNotIn("ASK_USER", captured["context"])


if __name__ == "__main__":
    unittest.main()
