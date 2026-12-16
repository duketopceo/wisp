"""U4: act loop v3 (wisp/actloop): DSL turns, settle, repeat, caps.

Fakes only: a scripted stream stands in for brain.chat_stream, a fake
screen stands in for grim, tools.run is patched. No live model.
"""
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from wisp import act, actloop, cancel, ipc, send, settle, tools  # noqa: E402
import frames as fr  # noqa: E402
from wisp.actloop import repeat  # noqa: E402


def setUpModule():
    global _P
    _P = mock.patch.object(act, "_write_pack")
    _P.start()


def tearDownModule():
    _P.stop()


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Screen:
    """The fake display: `react` makes the next screen-changing tool
    call change the frame."""

    def __init__(self, react=False):
        self.value, self.react = fr.BLANK, react
        self.flip = False

    def frame(self):
        return self.value

    def touch(self):
        if self.react:
            self.flip = not self.flip
            self.value = fr.MENU if self.flip else fr.BLANK


def ordinary_window():
    return mock.patch("wisp.platform.active_window", return_value={
        "class": "firefox", "title": "Ordinary page"})


class Rig:
    def __init__(self, test, replies, *, react=False, results=None, cfg=None):
        self.replies = list(replies)
        self.screen = Screen(react)
        self.clock = Clock()
        self.calls = []            # (tool, arg, thread id)
        self.streams = []          # message lists the model saw
        self.stream_threads = []
        self.results = results or {}
        self.cfg = cfg or {"agent": {}}
        self.test = test
        self.shots = 0

    def stream(self, messages, cfg, on_delta=None, **kw):
        self.streams.append([dict(m) for m in messages])
        self.kw = kw
        self.stream_threads.append(threading.get_ident())
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, tuple):          # (text, exception)
            text, exc = item
            for i in range(1, len(text) + 1):
                on_delta(text[:i])
            raise exc
        for i in range(1, len(item) + 1, 4):
            on_delta(item[:i])
        on_delta(item)
        return {"content": item}

    def run_tool(self, name, arg, cfg, harness=None):
        if name == "screenshot":
            self.shots += 1
            return "ok"
        self.calls.append((name, arg, threading.get_ident()))
        if name in ("click", "key", "launch", "scroll", "type_text"):
            self.screen.touch()
        return self.results.get(name, {"click": "CLICKED(1,1)",
                                       "key": "KEY x",
                                       "launch": "LAUNCHED x"}.get(name, "ok"))

    def go(self, task="do it"):
        with mock.patch.object(tools, "run", side_effect=self.run_tool), \
             ordinary_window(), \
             mock.patch.object(send, "release_all") as rel:
            self.released = rel
            return actloop.run(
                task, self.cfg, initial_image="aGk=",
                _stream=self.stream, _frame=self.screen.frame,
                _sleep=self.clock.sleep, _clock=self.clock.now,
                _table=self.table_fn)

    table_fn = staticmethod(lambda: "")

    def fed_back(self, i):
        """All text the model saw in stream call i."""
        out = []
        for m in self.streams[i]:
            c = m.get("content")
            out.append(c if isinstance(c, str) else " ".join(
                p.get("text", "") for p in c))
        return "\n".join(out)


class Turns(unittest.TestCase):
    def test_commands_run_through_the_gate_and_done_ends_acted(self):
        rig = Rig(self, ['open "discord"\ndone "opened it"'], react=True)
        r = rig.go("open discord")
        self.assertTrue(r.startswith("ACTED (1 steps)"), r)
        self.assertIn("opened it", r)
        self.assertEqual([c[:2] for c in rig.calls], [("launch", "discord")])

    def test_stream_gets_first_token_and_max_tokens_from_config(self):
        rig = Rig(self, ['done "ok"'],
                  cfg={"agent": {}, "act": {"first_token_s": "5",
                                            "max_tokens": "321"}})
        rig.go()
        self.assertEqual(rig.kw["first_token_s"], 5.0)
        self.assertEqual(rig.kw["max_tokens"], 321)

    def test_callback_only_parses_the_loop_thread_executes(self):
        rig = Rig(self, ['click 10 20\ndone "ok"'], react=True)
        rig.go()
        me = threading.get_ident()
        self.assertEqual([c[2] for c in rig.calls], [me])
        self.assertNotIn(me, rig.stream_threads)

    def test_a_verb_with_no_registered_tool_is_feedback_not_a_crash(self):
        rig = Rig(self, ["double 10 20", 'done "gave up"'])
        r = rig.go()
        self.assertEqual(rig.calls, [])
        self.assertIn("double 10 20", rig.fed_back(1))
        self.assertTrue(r.startswith("ACTED"), r)

    def test_element_press_sees_the_table_the_model_was_shown(self):
        """U2+U4: #N actions and the name floor read the same table."""
        from wisp import element_actions, elements

        class Table:
            rows = [{"n": 3, "name": "Save", "rect": (0, 0, 20, 20)}]

            def render(self, seq):
                return '#3 button "Save" @10,10'
        shown = Table()
        seen = {}
        rig = Rig(self, ["press #3", 'done "ok"'], react=True)
        rig.table_fn = None
        real = rig.run_tool

        def run_tool(name, arg, cfg, harness=None):
            if name == "press_el":
                seen["table"] = element_actions.current_table()
                seen["arg"] = arg
            return real(name, arg, cfg, harness)
        rig.run_tool = run_tool
        gates = []
        from wisp import act as _act
        orig_gate = _act._gate

        def gate(name, arg, cfg, confirm, **kw):
            gates.append((name, (kw.get("ctx") or {}).get("element")))
            return orig_gate(name, arg, cfg, confirm, **kw)
        with mock.patch.object(elements, "read_table", return_value=shown), \
                mock.patch.object(_act, "_gate",
                                  side_effect=gate):
            rig.go()
        self.assertIs(seen.get("table"), shown)
        self.assertEqual(seen.get("arg"), "#3")
        self.assertIn(("press_el", shown), gates)

    def test_inspect_attaches_the_crop_when_the_model_sees_images(self):
        from wisp import act as _act, brain
        rig = Rig(self, ["inspect 10 20 30 40", 'done "ok"'],
                  results={"observe": "SHOT /tmp/crop.png"})
        attached = []
        with mock.patch.object(brain, "provider",
                               return_value={"vision": "true"}), \
                mock.patch.object(_act, "_attach_image",
                                  side_effect=lambda m, path, cfg, **kw:
                                  attached.append((path, kw))):
            rig.go()
        self.assertIn(("/tmp/crop.png", {"coords": False}), attached)

    def test_rejected_line_costs_only_that_line(self):
        rig = Rig(self, ['bogus\nopen "x"\ndone "ok"'], react=True)
        rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["launch"])

    def test_stream_failure_after_a_dispatch_ends_the_turn_with_feedback(self):
        err = RuntimeError("socket reset")
        err.committed = True      # brain marks "text already seen"
        rig = Rig(self, [("click 1 2\n", err), 'done "ok"'], react=True)
        r = rig.go()
        self.assertEqual(len(rig.streams), 2)      # no provider retry here
        self.assertEqual([c[0] for c in rig.calls], ["click"])
        self.assertIn("stream failed", rig.fed_back(1))
        self.assertTrue(r.startswith("ACTED"), r)

    def test_stream_failure_before_anything_dispatched_propagates(self):
        rig = Rig(self, [RuntimeError("down")])
        with self.assertRaises(RuntimeError):
            rig.go()
        rig.released.assert_called()


class SettleAndDone(unittest.TestCase):
    def test_no_change_click_then_done_is_refused_and_turn_continues(self):
        # AE2
        rig = Rig(self, ['click 10 20\ndone "clicked it"',
                         'click 30 40\ndone "now really"'])
        rig.screen.react = False
        calls = []
        orig = rig.run_tool

        def tool(name, arg, cfg, harness=None):
            if len(calls) == 1:       # the second click does change it
                rig.screen.react = True
            calls.append(name)
            return orig(name, arg, cfg, harness)
        with mock.patch.object(tools, "run", side_effect=tool), \
             ordinary_window(), \
             mock.patch.object(send, "release_all"):
            r = actloop.run("go", rig.cfg, initial_image="aGk=",
                            _stream=rig.stream, _frame=rig.screen.frame,
                            _sleep=rig.clock.sleep, _clock=rig.clock.now,
                            _table=lambda: "")
        self.assertEqual(len(rig.streams), 2)
        self.assertIn("changed nothing", rig.fed_back(1))
        self.assertTrue(r.startswith("ACTED (2 steps)"), r)
        self.assertIn("now really", r)

    def test_settle_waits_at_most_settle_s(self):
        rig = Rig(self, ['click 1 1', 'done "x"'],
                  cfg={"agent": {}, "act": {"settle_s": "1.5"}})
        rig.go()
        self.assertGreaterEqual(rig.clock.t, 1.5)
        self.assertLess(rig.clock.t, 2.5)

    def test_unreadable_frames_do_not_refuse_done(self):
        rig = Rig(self, ['click 1 1\ndone "ok"'])
        rig.screen.frame = lambda: None
        r = rig.go()
        self.assertTrue(r.startswith("ACTED"), r)

    def test_done_runs_terminal_verify_on_every_acted_exit(self):
        rig = Rig(self, ['done "ok"'])
        with mock.patch.object(act, "_terminal_verify") as tv:
            rig.go()
        tv.assert_called_once()

    def test_done_after_unsupported_effect_is_nudged_once_then_honest(self):
        rig = Rig(self, ['open "foot"\ndone "Stripe is open"',
                         'done "Stripe is open"'], react=True,
                  results={"launch": "FOCUSED foot -> foot (already running)"})
        r = rig.go("open up my stripe tablet")
        self.assertIn("could not confirm", r)


class Repeats(unittest.TestCase):
    def test_tracker_feedback_on_second_stuck_on_third(self):
        t = repeat.Tracker()
        self.assertEqual(t.note(("click 1 2",), False), "")
        self.assertEqual(t.note(("click 1 2",), False), "repeat")
        self.assertEqual(t.note(("click 1 2",), False), "stuck")

    def test_a_change_or_different_lines_reset_the_count(self):
        t = repeat.Tracker()
        t.note(("click 1 2",), False)
        self.assertEqual(t.note(("click 1 2",), True), "")
        t.note(("click 1 2",), False)
        self.assertEqual(t.note(("click 5 6",), False), "")

    def test_unknown_change_neither_counts_nor_resets(self):
        t = repeat.Tracker()
        for _ in range(4):
            self.assertEqual(t.note(("scroll down 3",), None), "")
        t.note(("click 1 2",), False)
        t.note(("click 1 2",), None)
        self.assertEqual(t.note(("click 1 2",), False), "repeat")

    def test_three_identical_no_change_turns_are_stuck_and_a_failure(self):
        rig = Rig(self, ["click 10 20"] * 4)
        r = rig.go()
        self.assertTrue(r.startswith("STALLED (stuck"), r)
        self.assertEqual(len(rig.streams), 3)
        self.assertIn("same", rig.fed_back(2).lower())

    def test_empty_reply_nudged_once_then_stalled(self):
        rig = Rig(self, ["", ""])
        r = rig.go()
        self.assertEqual(r, "STALLED (the model gave no answer)")
        self.assertEqual(len(rig.streams), 2)

    def test_empty_reply_then_done_recovers(self):
        rig = Rig(self, ["", 'done "fine"'])
        self.assertTrue(rig.go().startswith("ACTED (0 steps)"))


class Caps(unittest.TestCase):
    def test_six_model_turns_per_task(self):
        rig = Rig(self, [f"scroll 5 5 0 {100 + i}" for i in range(9)],
                  react=True)
        r = rig.go()
        self.assertEqual(len(rig.streams), actloop.MAX_TURNS)
        self.assertEqual(actloop.MAX_TURNS, 6)
        self.assertTrue(r.startswith("ABORTED (max 6 turns)"), r)

    def test_step_cap_still_applies(self):
        rig = Rig(self, ["scroll 1 1 0 10\nscroll 1 1 0 20\nscroll 1 1 0 30"
                         for _ in range(3)], react=True,
                  cfg={"agent": {}, "agents": {"act_max_steps": "2"}})
        r = rig.go()
        self.assertTrue(r.startswith("ABORTED (max 2 steps)"), r)

    def test_release_all_on_every_exit(self):
        for replies in (['done "ok"'], ["click 1 1"] * 3, [""] * 2):
            rig = Rig(self, replies)
            rig.go()
            rig.released.assert_called()

    def test_release_all_when_the_loop_raises(self):
        rig = Rig(self, [RuntimeError("boom")])
        with self.assertRaises(RuntimeError):
            rig.go()
        rig.released.assert_called()

    def test_cancel_is_interrupted(self):
        rig = Rig(self, [cancel.Cancelled()])
        self.assertEqual(rig.go(), "INTERRUPTED (user)")
        rig.released.assert_called()


class Engine(unittest.TestCase):
    def test_v3_dispatches_to_actloop_and_v2_does_not(self):
        with mock.patch.object(actloop, "run", return_value="V3") as v3:
            r = act.run_act_loop("x", {"agent": {}, "act": {"engine": "v3"}})
        self.assertEqual(r, "V3")
        v3.assert_called_once()
        with mock.patch.object(actloop, "run") as v3, \
             mock.patch.object(act, "_post",
                               return_value={"role": "assistant",
                                             "content": "hi"}):
            r = act.run_act_loop("x", {"agent": {}, "act": {"engine": "v2"}},
                                 initial_image="aGk=")
            r2 = act.run_act_loop("x", {"agent": {}}, initial_image="aGk=")
        v3.assert_not_called()
        self.assertTrue(r.startswith("ACTED") and r2.startswith("ACTED"))

    def test_engine_is_a_safety_key(self):
        self.assertIn("act.engine", ipc.SAFETY_CONFIG_KEYS)
        self.assertTrue(ipc.is_safety_config_key("act.engine"))


if __name__ == "__main__":
    unittest.main()
