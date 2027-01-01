import importlib.util
import os
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from wisp import cua_safety
from wisp import (act, actloop, cancel, config, elements, ipc, send,
                  settings_schema, settle, tools, window_text)
import frames as fr              
from wisp.actloop import repeat              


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


class Proven:

    def windows(self):
        return {}

    def active(self):
        return {"id": "0x1", "title": "Finished", "app": "firefox"}

    def text(self, win):
        return window_text.Result("Finished", window_text.ATSPI, 0.0,
                                  fixed="Finished")

    def elements(self):
        return elements.ElementTable(frame_seq=1)

    def shown(self):
        return None


class Rig:
    def __init__(self, test, replies, *, react=False, results=None, cfg=None):
        self.replies = list(replies)
        self.screen = Screen(react)
        self.clock = Clock()
        self.calls = []                                    
        self.streams = []                                       
        self.stream_threads = []
        self.results = results or {}
        self.cfg = cfg or {"agent": {}}
        self.test = test
        self.shots = 0
        limiter = mock.patch.object(cua_safety, "_LIMITER",
                                    cua_safety.Limiter())
        limiter.start()
        test.addCleanup(limiter.stop)

    def stream(self, messages, cfg, on_delta=None, **kw):
        self.streams.append([dict(m) for m in messages])
        self.kw = kw
        self.stream_threads.append(threading.get_ident())
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, tuple):                             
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

    def go(self, task="open Finished", initial_image="aGk="):
        with mock.patch.object(tools, "run", side_effect=self.run_tool),\
             ordinary_window(),\
             mock.patch.object(send, "release_all") as rel:
            self.released = rel
            return actloop.run(
                task, self.cfg, initial_image=initial_image,
                _stream=self.stream, _frame=self.screen.frame,
                _sleep=self.clock.sleep, _clock=self.clock.now,
                _table=self.table_fn, _proof=Proven())

    table_fn = staticmethod(lambda: "")

    def fed_back(self, i):
        out = []
        for m in self.streams[i]:
            c = m.get("content")
            out.append(c if isinstance(c, str) else " ".join(
                p.get("text", "") for p in c))
        return "\n".join(out)


def fresh_table_each_turn(test, rig):
    from wisp import brain
    rig.table_fn = lambda: '#4 button "Save" @10,10'
    p = mock.patch.object(brain, "provider", return_value={"vision": "false"})
    p.start()
    test.addCleanup(p.stop)
    return rig


class FakeBrowserEngine:
    def __init__(self):
        self.observations = []
        self.proofs = []
        self.commands = []

    def observe(self, obs):
        self.observations.append(obs)
        return []

    def begin_turn(self):
        return []

    def command(self, verb, args=None, raw=""):
        self.commands.append((verb, args, raw))
        return {"decision": "act"}

    def guard(self, allowed, reason="", stop=False):
        return []

    def acted(self, changed, ok=True, result=""):
        return []

    def reject(self, reason=""):
        return []

    def proof(self, checks):
        self.proofs.append(checks)
        current = self.observations[-1] if self.observations else {}
        dom = current.get("dom") or {}
        ok = current.get("source") == "browser" and dom.get("ready") is True
        if ok:
            for check in checks:
                if check.get("kind") == "browser_dom":
                    ok = str(check.get("text", "")).lower() in str(
                        dom.get("text", "")).lower()
        return {"passed": ok, "status": "proven" if ok else "unproven",
                "reason": "" if ok else "browser proof requires DOM evidence",
                "snapshot_id": current.get("id", "")}

    def finish(self, outcome, summary=""):
        return {"status": outcome, "summary": summary}

    def close(self):
        pass


class BrowserTurns(unittest.TestCase):
    CFG = {"agent": {}, "browser": {"lane": "extension"},
           "cua": {"audit": "false"}}

    def go(self, rig, engine, dom):
        from wisp import engine_core
        from wisp import act
        with mock.patch.object(engine_core, "open_session",
                               return_value=engine), \
             mock.patch.object(act, "_gate", return_value=None), \
             mock.patch.object(tools.browser, "latest_dom",
                               side_effect=lambda: dom.get("value")), \
             mock.patch.object(tools.browser, "forget_dom"):
            return rig.go('browser snapshot')

    def test_browser_task_completes_on_dom_proof(self):
        dom = {"value": {"ready": True, "url": "https://x.test",
                         "title": "Saved", "text": "Saved the form"}}
        rig = Rig(self, ["browser snapshot\n",
                         'done shows "Saved" "saved the form"'],
                  cfg=self.CFG, results={"browser": "OK (browser, 1 steps)"})
        eng = FakeBrowserEngine()
        r = self.go(rig, eng, dom)
        self.assertTrue(r.startswith("ACTED (1 steps)"), r)
        self.assertEqual([c[0] for c in rig.calls], ["browser"])
        self.assertEqual(eng.proofs,
                         [[{"kind": "browser_dom", "text": "Saved"}]])
        self.assertEqual(eng.observations[-1]["source"], "browser")

    def test_browser_done_without_dom_proof_is_refused(self):
        dom = {"value": None}
        rig = Rig(self, ["browser snapshot\n"] + [
            'done shows "Saved" "saved"' for _ in range(7)],
                  cfg=self.CFG, results={"browser": "OK (browser, 1 steps)"})
        eng = FakeBrowserEngine()
        r = self.go(rig, eng, dom)
        self.assertTrue(r.startswith(("UNPROVEN", "ABORTED")), r)
        self.assertTrue(eng.proofs)
        self.assertTrue(all(p[0]["kind"] == "browser_dom"
                            for p in eng.proofs))
        self.assertIn("browser proof", rig.fed_back(2))

    def test_browser_status_does_not_switch_to_dom_proof(self):
        rig = Rig(self, ["browser status\n"] + [
            'done shows "Finished" "paired"' for _ in range(7)],
                  cfg=self.CFG,
                  results={"browser": "OK (the browser lane is paired)"})
        eng = FakeBrowserEngine()
        r = self.go(rig, eng, {"value": None})
        self.assertTrue(r.startswith("UNPROVEN"), r)
        self.assertNotIn("browser proof", r)
        self.assertTrue(eng.proofs)
        self.assertTrue(all(c["kind"] == "shows"
                            for p in eng.proofs for c in p))


class Turns(unittest.TestCase):
    def test_commands_run_through_the_gate_and_done_ends_acted(self):
        rig = Rig(self, ['open "discord"\ndone shows "Finished" "opened it"'], react=True)
        r = rig.go("open discord")
        self.assertTrue(r.startswith("ACTED (1 steps)"), r)
        self.assertIn("opened it", r)
        self.assertEqual([c[:2] for c in rig.calls], [("launch", "discord")])

    def test_stream_gets_first_token_and_max_tokens_from_config(self):
        rig = Rig(self, ['done shows "Finished" "ok"'],
                  cfg={"agent": {}, "act": {"first_token_s": "5",
                                            "max_tokens": "321"}})
        rig.go()
        self.assertEqual(rig.kw["first_token_s"], 5.0)
        self.assertEqual(rig.kw["max_tokens"], 321)

    def test_callback_only_parses_the_loop_thread_executes(self):
        rig = Rig(self, ['click 10 20\ndone shows "Finished" "ok"'], react=True)
        rig.go()
        me = threading.get_ident()
        self.assertEqual([c[2] for c in rig.calls], [me])
        self.assertNotIn(me, rig.stream_threads)

    def test_a_verb_with_no_registered_tool_is_feedback_not_a_crash(self):
        done = 'done shows "Finished" "gave up"'
        rig = Rig(self, ["double 10 20", done, done, done])
        r = rig.go()
        self.assertEqual(rig.calls, [])
        self.assertIn("double 10 20", rig.fed_back(1))
        self.assertTrue(r.startswith("UNPROVEN"), r)

    def test_element_press_sees_the_table_the_model_was_shown(self):
        from wisp import element_actions, elements

        class Table:
            rows = [{"n": 3, "name": "Save", "rect": (0, 0, 20, 20)}]

            def render(self, seq):
                return '#3 button "Save" @10,10'
        shown = Table()
        seen = {}
        rig = Rig(self, ["press #3", 'done shows "Finished" "ok"'], react=True)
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
        with mock.patch.object(elements, "read_table", return_value=shown),\
                mock.patch.object(_act, "_gate",
                                  side_effect=gate):
            rig.go()
        self.assertIs(seen.get("table"), shown)
        self.assertEqual(seen.get("arg"), "#3")
        self.assertIn(("press_el", shown), gates)

    def test_inspect_attaches_the_crop_when_the_model_sees_images(self):
        from wisp import act as _act, brain
        rig = Rig(self, ["inspect 10 20 30 40", 'done shows "Finished" "ok"'],
                  results={"observe": "SHOT /tmp/crop.png"})
        attached = []
        with mock.patch.object(brain, "provider",
                               return_value={"vision": "true"}),\
                mock.patch.object(_act, "_attach_image",
                                  side_effect=lambda m, path, cfg, **kw:
                                  attached.append((path, kw))):
            rig.go()
        self.assertIn(("/tmp/crop.png", {"coords": False}), attached)

    def test_rejected_line_costs_only_that_line(self):
        rig = Rig(self, ['bogus\nopen "x"\ndone shows "Finished" "ok"'], react=True)
        rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["launch"])

    def test_stream_failure_after_a_dispatch_ends_the_turn_with_feedback(self):
        err = RuntimeError("socket reset")
        err.committed = True                                       
        rig = Rig(self, [("click 1 2\n", err), 'done shows "Finished" "ok"'], react=True)
        r = rig.go()
        self.assertEqual(len(rig.streams), 2)                              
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
             
        rig = Rig(self, ['click 10 20\ndone shows "Finished" "clicked it"',
                         'click 30 40\ndone shows "Finished" "now really"'])
        rig.screen.react = False
        fresh_table_each_turn(self, rig)
        calls = []
        orig = rig.run_tool

        def tool(name, arg, cfg, harness=None):
            if len(calls) == 1:                                        
                rig.screen.react = True
            calls.append(name)
            return orig(name, arg, cfg, harness)
        with mock.patch.object(tools, "run", side_effect=tool),\
             ordinary_window(),\
             mock.patch.object(send, "release_all"):
            r = actloop.run("go", rig.cfg, initial_image="aGk=",
                            _stream=rig.stream, _frame=rig.screen.frame,
                            _sleep=rig.clock.sleep, _clock=rig.clock.now,
                            _table=rig.table_fn, _proof=Proven())
        self.assertEqual(len(rig.streams), 2)
        self.assertIn("changed nothing", rig.fed_back(1))
        self.assertTrue(r.startswith("ACTED (2 steps)"), r)
        self.assertIn("now really", r)

    def test_settle_waits_at_most_settle_s(self):
        rig = Rig(self, ['click 1 1', 'done shows "Finished" "x"'],
                  cfg={"agent": {}, "act": {"settle_s": "1.5"}})
        rig.go()
        self.assertGreaterEqual(rig.clock.t, 1.5)
        self.assertLess(rig.clock.t, 2.5)

    def test_unreadable_frames_do_not_refuse_done(self):
        rig = Rig(self, ['click 1 1\ndone shows "Finished" "ok"'])
        rig.screen.frame = lambda: None
        r = rig.go()
        self.assertTrue(r.startswith("ACTED"), r)

    def test_done_runs_terminal_verify_on_every_acted_exit(self):
        rig = Rig(self, ['done shows "Finished" "ok"'])
        with mock.patch.object(act, "_terminal_verify") as tv:
            rig.go()
        tv.assert_called_once()

    def test_done_after_unsupported_effect_is_nudged_once_then_honest(self):
        rig = Rig(self, ['open "foot"\ndone shows "Finished" "Stripe is open"',
                         'done shows "Finished" "Stripe is open"'], react=True,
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
        rig = fresh_table_each_turn(self, Rig(self, ["click 10 20"] * 4))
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
        rig = Rig(self, ["", 'done shows "Finished" "fine"'])
        self.assertTrue(rig.go().startswith("ACTED (0 steps)"))


class Table:
    rows = [{"n": 4, "name": "Save", "rect": (0, 0, 20, 20)}]

    def render(self, seq):
        return '#4 button "Save" @10,10'


class StaleCoordinates(unittest.TestCase):
    def names(self, rig):
        return [c[0] for c in rig.calls]

    def seeing(self, rig, *, shot="SHOT /tmp/s.png", attaches=True):
        from wisp import brain
        real = rig.run_tool

        def run_tool(name, arg, cfg, harness=None):
            out = real(name, arg, cfg, harness)
            return shot if name == "screenshot" else out
        rig.run_tool = run_tool

        def attach(messages, path, cfg=None, **kw):
            if attaches:
                messages.append({"role": "user", "content": [
                    {"type": "text", "text": "[new screen]"},
                    {"type": "image_url", "image_url": {
                        "url": "data:image/png;base64,AAAA"}}]})
        for p in (mock.patch.object(brain, "provider",
                                    return_value={"vision": "true"}),
                  mock.patch.object(act, "_attach_image", side_effect=attach)):
            p.start()
            self.addCleanup(p.stop)
        return rig

    def test_scroll_then_click_skips_the_click(self):
        rig = Rig(self, ["scroll 5 5 0 3\nclick 10 20", 'done shows "Finished" "ok"'])
        rig.go()
        self.assertEqual(self.names(rig), ["scroll"])
        fed = rig.fed_back(1)
        self.assertIn("Skipped: click 10 20", fed)
        self.assertIn("send it again", fed)

    def test_type_then_click_skips_the_click(self):
        rig = Rig(self, ['type "hi"\nclick 10 20', 'done shows "Finished" "ok"', 'done shows "Finished" "ok"'])
        rig.go()
        self.assertEqual(self.names(rig), ["type_text"])
        self.assertIn("Skipped: click 10 20", rig.fed_back(1))

    def test_scroll_then_element_press_runs(self):
        from wisp import element_actions, elements
        shown = Table()
        rig = Rig(self, ["scroll 5 5 0 3\npress #4", 'done shows "Finished" "ok"'])
        rig.table_fn = None
        seen = []
        real = rig.run_tool

        def run_tool(name, arg, cfg, harness=None):
            if name == "press_el":
                seen.append(element_actions.current_table())
            return real(name, arg, cfg, harness)
        rig.run_tool = run_tool
        with mock.patch.object(elements, "read_table", return_value=shown):
            rig.go()
        self.assertEqual(self.names(rig), ["scroll", "press_el"])
        self.assertEqual(seen, [shown])

    def test_wait_or_say_then_click_runs(self):
        rig = Rig(self, ['wait 100\nsay "here"\nclick 10 20', 'done shows "Finished" "ok"'],
                  react=True)
        rig.go()
        self.assertEqual(self.names(rig), ["click"])

    def test_two_scrolls_both_run(self):
        rig = Rig(self, ["scroll 5 5 0 3\nscroll 5 5 0 3", 'done shows "Finished" "ok"'])
        rig.go()
        self.assertEqual(self.names(rig), ["scroll", "scroll"])

    def test_double_and_drag_are_skipped_as_stale(self):
        rig = Rig(self, ["scroll 5 5 0 3\ndouble 10 20\ndrag 1 2 3 4",
                         'done shows "Finished" "ok"'])
        rig.go()
        fed = rig.fed_back(1)
        self.assertIn("Skipped: double 10 20", fed)
        self.assertIn("Skipped: drag 1 2 3 4", fed)

    def test_done_after_a_skipped_click_is_refused(self):
        rig = Rig(self, ['scroll 5 5 0 3\nclick 10 20\ndone shows "Finished" "saved"',
                         'done shows "Finished" "gave up"'])
        r = rig.go()
        self.assertNotIn("saved", r)
        self.assertIn("done refused", rig.fed_back(1))

    def test_fresh_image_after_a_scroll_allows_the_click(self):
        rig = self.seeing(Rig(self, ["scroll 5 5 0 3", "click 10 20",
                                     'done shows "Finished" "ok"'], react=True))
        rig.go()
        self.assertIn("[new screen]", rig.fed_back(1))
        self.assertEqual(self.names(rig), ["scroll", "click"])

    def test_failed_screenshot_keeps_coordinates_stale(self):
        rig = self.seeing(Rig(self, ["scroll 5 5 0 3", "click 10 20",
                                     'done shows "Finished" "ok"']), shot="ERROR (no grim)")
        rig.go()
        self.assertEqual(self.names(rig), ["scroll"])
        fed = rig.fed_back(2)
        self.assertIn("Skipped: click 10 20", fed)
        self.assertNotIn(actloop.turn.prompt.EMPTY_NUDGE, fed)

    def test_image_that_never_attaches_keeps_coordinates_stale(self):
        rig = self.seeing(Rig(self, ["scroll 5 5 0 3", "click 10 20",
                                     'done shows "Finished" "ok"']), attaches=False)
        rig.go()
        self.assertEqual(self.names(rig), ["scroll"])

    def test_without_vision_only_a_fresh_table_clears_stale(self):
        from wisp import brain
        for table, want in (("", ["scroll"]),
                            ('#4 button "Save" @10,10', ["scroll", "click"])):
            rig = Rig(self, ["scroll 5 5 0 3", "click 10 20", 'done shows "Finished" "ok"'],
                      react=True)
            rig.table_fn = lambda t=table: t
            with mock.patch.object(brain, "provider",
                                   return_value={"vision": "false"}):
                rig.go()
            self.assertEqual(self.names(rig), want, repr(table))


class ChangeTriggeredCaptures(unittest.TestCase):
    def sees(self, rig, state, *, attaches=True, on_call=None,
             capture_sig=None):
        from wisp import act as _act, brain, stage_capture, trace
        from wisp.actloop import progress
        real = rig.run_tool

        def run_tool(name, arg, cfg, harness=None):
            if name == "screenshot":
                rig.shots += 1
                out = "SHOT /tmp/s.png"
            else:
                out = real(name, arg, cfg, harness)
            if on_call:
                on_call(name, arg)
            return out
        rig.run_tool = run_tool

        def attach(messages, path, cfg=None, **kw):
            if attaches:
                kept = 0
                for m in reversed(messages):
                    c = m.get("content")
                    if isinstance(c, list):
                        imgs = [p for p in c if isinstance(p, dict)
                                and p.get("type") == "image_url"]
                        if imgs:
                            kept += 1
                            if kept >= _act.MAX_IMAGES:
                                m["content"] = [
                                    p for p in c
                                    if p.get("type") != "image_url"]
                messages.append({"role": "user", "content": [
                    {"type": "text", "text": "[new screen]"},
                    {"type": "image_url", "image_url": {
                        "url": "data:image/png;base64,AAAA"}}]})

        def hypr():
            return (("0x1", "firefox", state["title"], 1, ("0x1",)),
                    None)
        self.skips = []

        def emit(turn, step, kind, data=None, **kw):
            if step == "screen_capture_skipped":
                self.skips.append(dict(data or {}))

        def take(path):
            if capture_sig:
                got = capture_sig(path)
                if got is not None:
                    return got
            return stage_capture.screen_signature(rig.screen.frame)

        patches = [
            mock.patch.object(brain, "provider",
                              return_value={"vision": "true"}),
            mock.patch.object(_act, "_attach_image", side_effect=attach),
            mock.patch.object(stage_capture, "take_capture_signature",
                              side_effect=take),
            mock.patch.object(progress, "hypr_state", side_effect=hypr),
            mock.patch.object(trace, "emit", side_effect=emit),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return rig

    def test_unchanged_screen_skips_capture_and_records_trace(self):
        state = {"title": "Ordinary page"}
        rig = Rig(self, ["scroll 5 5 0 3", "click 10 20",
                         'done shows "Finished" "ok"'])
        self.sees(rig, state)
        r = rig.go()
        self.assertTrue(r.startswith("ACTED"), r)
        self.assertEqual(rig.shots, 1)
        self.assertEqual([c[0] for c in rig.calls], ["scroll", "click"])
        self.assertIn(actloop.turn.SCREEN_UNCHANGED, rig.fed_back(2))
        self.assertEqual(len(self.skips), 1)
        self.assertEqual(self.skips[0]["reason"], "unchanged")
        self.assertEqual(self.skips[0]["app"], "firefox")
        self.assertEqual(self.skips[0]["title"], "Ordinary page")

    def test_title_only_change_captures(self):
        state = {"title": "Ordinary page"}
        rig = Rig(self, ["scroll 5 5 0 3", "scroll 5 5 0 4",
                         'done shows "Finished" "ok"'])

        def changed(name, arg):
            if name == "scroll" and arg == "down 4":
                state["title"] = "Saved - Editor"
        self.sees(rig, state, on_call=changed)
        r = rig.go()
        self.assertTrue(r.startswith("ACTED"), r)
        self.assertEqual(state["title"], "Saved - Editor")
        self.assertEqual(rig.shots, 2)
        self.assertEqual(rig.fed_back(1).count("[new screen]"), 1)
        self.assertEqual(rig.fed_back(2).count("[new screen]"), 2)
        self.assertEqual(self.skips, [])

    def test_failed_upload_does_not_become_the_baseline(self):
        state = {"title": "Ordinary page"}
        rig = Rig(self, ["scroll 5 5 0 3", "wait 100",
                         'done shows "Finished" "ok"'])
        self.sees(rig, state, attaches=False)
        r = rig.go()
        self.assertTrue(r.startswith("ACTED"), r)
        self.assertEqual(rig.shots, 2)
        self.assertEqual(self.skips, [])

    def test_a_proof_read_always_captures(self):
        state = {"title": "Ordinary page"}
        rig = Rig(self, ["scroll 5 5 0 3",
                         'type "hi"\ndone shows "Finished" "ok"',
                         'done shows "Finished" "ok"'])
        self.sees(rig, state)
        r = rig.go()
        self.assertTrue(r.startswith("ACTED"), r)
        self.assertEqual(rig.shots, 2)
        self.assertIn(act._VERIFY_DONE_NUDGE, rig.fed_back(2))

    def test_a_marked_capture_keeps_the_screen_signature(self):
        from wisp import scribble, stage_capture
        sig = ("abc", ("0x1", "firefox", "Ordinary page", 1,
                        ("0x1",), None))
        shot = stage_capture._framed(
            "data:image/png;base64,AAAA", "tenths", sig)
        marks = {"strokes": [[[1, 2], [3, 4]]]}
        with mock.patch.object(scribble, "apply",
                               side_effect=[("marked", "hint"),
                                            ("drawn", "")]):
            out, hint = stage_capture._marked(shot, marks)
        self.assertEqual(hint, "hint")
        self.assertEqual(out, "marked")
        self.assertEqual(getattr(out, "sig", None), sig)
        self.assertEqual(out.tenths, "drawn")
        self.assertEqual(getattr(out.tenths, "sig", None), sig)

    def test_a_marked_capture_without_tenths_keeps_the_signature(self):
        from wisp import scribble, stage_capture
        sig = ("abc", ("0x1", "firefox", "Ordinary page", 1,
                        ("0x1",), None))
        shot = stage_capture._framed("data:image/png;base64,AAAA", sig=sig)
        marks = {"strokes": [[[1, 2], [3, 4]]]}
        with mock.patch.object(scribble, "apply",
                               return_value=("marked", "hint")):
            out, hint = stage_capture._marked(shot, marks)
        self.assertEqual(hint, "hint")
        self.assertEqual(out, "marked")
        self.assertEqual(getattr(out, "sig", None), sig)
        self.assertIsNone(getattr(out, "tenths", None))

    def test_a_vetted_retry_uses_the_signature_of_the_kept_capture(self):
        from wisp import pipeline, stage_capture
        order = []
        ident = ("0x1", "firefox", "Ordinary page", 1, ("0x1",), None)
        stale = ("retry", ident)
        kept = ("kept", ident)
        shots = iter(["/tmp/blank.png", "/tmp/kept.png"])

        def capture(**kw):
            order.append("capture")
            return next(shots)

        def vet(shot, retry=None, **kw):
            order.append("vet")
            return retry()

        def take(path):
            order.append(("take", path))
            return stale if path == "/tmp/blank.png" else kept

        with mock.patch.object(stage_capture, "_wants_tenths",
                               return_value=False), \
                mock.patch.object(stage_capture, "take_capture_signature",
                                  side_effect=take), \
                mock.patch.object(pipeline, "capture_screen",
                                  side_effect=capture), \
                mock.patch.object(stage_capture._blank, "vet",
                                  side_effect=vet), \
                mock.patch.object(stage_capture, "_png_b64",
                                  return_value="aGk="):
            out = stage_capture._vetted_b64(None)
        self.assertEqual(out, "aGk=")
        self.assertEqual(getattr(out, "sig", None), kept)
        self.assertEqual(order,
                         ["capture", "vet", "capture",
                          ("take", "/tmp/blank.png"),
                          ("take", "/tmp/kept.png")])

    def test_a_vetted_capture_without_a_bound_frame_gets_no_signature(self):
        from wisp import pipeline, stage_capture
        with mock.patch.object(stage_capture, "_wants_tenths",
                               return_value=False), \
                mock.patch.object(stage_capture, "take_capture_signature",
                                  return_value=None), \
                mock.patch.object(pipeline, "capture_screen",
                                  return_value="/tmp/kept.png"), \
                mock.patch.object(stage_capture._blank, "vet",
                                  side_effect=lambda shot, **kw: shot), \
                mock.patch.object(stage_capture, "_png_b64",
                                  return_value="aGk="):
            out = stage_capture._vetted_b64(None)
        self.assertEqual(out, "aGk=")
        self.assertIsNone(getattr(out, "sig", None))

    def test_a_fallback_initial_screenshot_seeds_the_baseline(self):
        state = {"title": "Ordinary page"}
        rig = Rig(self, ["scroll 5 5 0 3", "click 10 20",
                         'done shows "Finished" "ok"'])
        self.sees(rig, state)
        with mock.patch("wisp.tools.system.model_image",
                        return_value="aGk="):
            r = rig.go(initial_image=None)
        self.assertTrue(r.startswith("ACTED"), r)
        self.assertEqual(rig.shots, 1)
        self.assertEqual(len(self.skips), 2)

    def test_screen_signature_preserves_color_changes(self):
        from wisp import stage_capture
        from wisp.actloop import progress
        ident = ("0x1", "firefox", "Ordinary page", 1, ("0x1",), None)
        samples = iter([(1, 1, b"\xff\x00\x00"),
                        (1, 1, b"\x00\xff\x00")])
        with mock.patch.object(stage_capture, "raw_screen_rgb",
                               side_effect=lambda: next(samples)), \
                mock.patch.object(progress, "hypr_state",
                                  return_value=(ident, None)):
            red = stage_capture.screen_signature()
            green = stage_capture.screen_signature()
        self.assertIsNotNone(red)
        self.assertIsNotNone(green)
        self.assertNotEqual(red[0], green[0])

    def test_a_pruned_baseline_image_forces_a_new_capture(self):
        state = {"title": "Ordinary page"}
        replies = (["scroll 5 5 0 3"] + ["inspect 10 20 30 40"] * 3
                   + ["scroll 5 5 0 4", 'done shows "Finished" "ok"'])
        rig = Rig(self, replies)
        rig.results["observe"] = "SHOT /tmp/o.png"
        self.sees(rig, state)
        r = rig.go()
        self.assertTrue(r.startswith("ACTED"), r)
        self.assertEqual(rig.shots, 2)
        self.assertEqual(self.skips, [])

    def test_a_capture_of_b_does_not_match_a_later_a_frame(self):
        state = {"title": "A"}
        rig = Rig(self, ["scroll 5 5 0 3", "scroll 5 5 0 4",
                         'done shows "Finished" "ok"'])
        ident = ("0x1", "firefox", "A", 1, ("0x1",), None)
        captured_b = ("captured-b", ident)
        taken = []

        def capture_sig(path):
            taken.append(path)
            if len(taken) == 1:
                return captured_b
            return None
        self.sees(rig, state, capture_sig=capture_sig)
        r = rig.go()
        self.assertTrue(r.startswith("ACTED"), r)
        self.assertEqual(rig.shots, 2)
        self.assertEqual(rig.fed_back(1).count("[new screen]"), 1)
        self.assertEqual(rig.fed_back(2).count("[new screen]"), 2)
        self.assertEqual(self.skips, [])

    def test_fallback_initial_capture_of_b_does_not_match_a_later_a(self):
        state = {"title": "A"}
        rig = Rig(self, ["scroll 5 5 0 3",
                         'done shows "Finished" "ok"'])
        ident = ("0x1", "firefox", "A", 1, ("0x1",), None)
        captured_b = ("captured-b", ident)
        taken = []

        def capture_sig(path):
            taken.append(path)
            if len(taken) == 1:
                return captured_b
            return None
        self.sees(rig, state, capture_sig=capture_sig)
        with mock.patch("wisp.tools.system.model_image",
                        return_value="aGk="):
            r = rig.go(initial_image=None)
        self.assertTrue(r.startswith("ACTED"), r)
        self.assertEqual(rig.shots, 2)
        self.assertEqual(self.skips, [])

    def test_a_vetted_capture_carries_the_screen_signature(self):
        from wisp import pipeline, stage_capture
        sig = ("abc", ("0x1", "firefox", "Ordinary page", 1, ("0x1",),
                        None))
        with mock.patch.object(stage_capture, "_wants_tenths",
                               return_value=False), \
                mock.patch.object(stage_capture, "take_capture_signature",
                                  return_value=sig), \
                mock.patch.object(pipeline, "capture_screen",
                                  return_value="/tmp/s.png"), \
                mock.patch.object(stage_capture._blank, "vet",
                                  side_effect=lambda shot, **kw: shot), \
                mock.patch.object(stage_capture, "_png_b64",
                                  return_value="aGk="):
            out = stage_capture._vetted_b64(None)
        self.assertEqual(out, "aGk=")
        self.assertEqual(getattr(out, "sig", None), sig)
        self.assertIsNone(getattr(out, "tenths", None))


class ScreenChanging(unittest.TestCase):
    def test_every_verb_is_classified_from_the_command_kinds(self):
        from wisp import commands
        quiet = {"wait", "say", "done", "inspect", "point", "circle",
                 "arrow", "browser"}
        parsed = set(commands.VERBS) | {"type_el", "press_el", "focus_el"}
        for verb in parsed:
            self.assertEqual(commands.can_change_screen(verb),
                             verb not in quiet, verb)
        self.assertTrue(commands.can_change_screen("teleport"))

    def test_only_coordinate_presses_need_a_fresh_view(self):
        from wisp import commands

        def cmd(verb, **args):
            return commands.Command(verb, args, verb)
        for c in (cmd("click", x=1, y=1), cmd("double", x=1, y=1),
                  cmd("drag", x1=1, y1=1, x2=2, y2=2),
                  cmd("teleport", x=1, y=1)):
            self.assertTrue(commands.needs_fresh_view(c), c.verb)
        for c in (cmd("scroll", x=1, y=1, dx=0, dy=1), cmd("press_el", el=1),
                  cmd("type", text="a"), cmd("point", x=1, y=1),
                  cmd("inspect", x=1, y=1, w=2, h=2)):
            self.assertFalse(commands.needs_fresh_view(c), c.verb)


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
        for replies in (['done shows "Finished" "ok"'], ["click 1 1"] * 3, [""] * 2):
            rig = fresh_table_each_turn(self, Rig(self, replies))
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


SEEDED = """[agent]
# keep me \u00e9

[act]
# which act loop runs desktop tasks: "v2" (tool calls, the default) or
# "v3" (one command per line; waits for the screen to change after a
# click and refuses "done" when nothing changed)
engine = "v2"
first_token_s = "8"         # v3: seconds to the model's first token
"""
ROOT = pathlib.Path(__file__).resolve().parents[1]


class Engine(unittest.TestCase):
    def test_run_act_loop_always_uses_v3(self):
        with mock.patch.object(actloop, "run", return_value="V3") as v3:
            r = act.run_act_loop("x", {"agent": {}, "act": {"engine": "v2"}},
                                 initial_image="aGk=")
        self.assertEqual(r, "V3")
        v3.assert_called_once()

    def test_engine_selector_is_gone(self):
        from wisp import settings_schema
        self.assertNotIn("engine", config._default_cfg_dict()["act"])
        self.assertIsNone(settings_schema.field("act.engine"))
        self.assertNotIn("DEFAULT_ENGINE", vars(config))
        self.assertNotIn("unseed_engine", vars(config))


if __name__ == "__main__":
    unittest.main()
