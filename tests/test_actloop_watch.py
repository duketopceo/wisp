import sys
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from wisp import act, actloop, decide, send, settings_schema, tools              
from wisp.actloop import watch              
import frames as fr              
import test_actloop as base              


def setUpModule():
    global _P
    _P = mock.patch.object(act, "_write_pack")
    _P.start()


def tearDownModule():
    _P.stop()


POPUP = fr.frame((0, 0, 50, 40, 255))                                     
OTHER = fr.frame((60, 30, 30, 20, 255))


def verdict(question, p, ok=True, source="model"):
    return decide.Verdict(question, p, ok, source)


class FakeDecider:

    def __init__(self, done=0.0, replan=0.0, risk=0.0, replan_exc=None,
                 replan_verdict=None, risk_exc=None, risk_verdict=None):
        self.done, self.replan, self.risk_p = done, replan, risk
        self.replan_exc, self.risk_exc = replan_exc, risk_exc
        self.replan_verdict, self.risk_verdict = replan_verdict, risk_verdict
        self.calls = []

    local = False

    def local_only(self, cfg):
        return self.local

    def task_done(self, table, cfg, frame=None, goal=""):
        self.calls.append(("task_done", table, goal))
        return verdict("task_done", self.done)

    def needs_replan(self, table, cfg, frame=None, goal="", step=""):
        self.calls.append(("needs_replan", table, step))
        if self.replan_exc:
            raise self.replan_exc
        return self.replan_verdict or verdict("needs_replan", self.replan)

    def risk(self, table, cfg, frame=None, goal="", step=""):
        self.calls.append(("risk", table, step))
        if self.risk_exc:
            raise self.risk_exc
        return self.risk_verdict or verdict("risk", self.risk_p)

    def asked(self, q):
        return [c for c in self.calls if c[0] == q]


def join_thread(name, timeout=3.0):
    for t in threading.enumerate():
        if t.name == name:
            t.join(timeout)


class TimedScreen:

    def __init__(self, clock, plan):
        self.clock, self.plan = clock, plan

    def frame(self):
        cur = self.plan[0][1]
        for t, f in self.plan:
            if self.clock.t >= t:
                cur = f
        return cur


class WRig(base.Rig):
    def __init__(self, test, replies, *, decider=None, confirm=None, **kw):
        super().__init__(test, replies, **kw)
        self.decider = decider or FakeDecider()
        self.confirm = confirm
        self.hook = None
        self.frame_fn = None

    def stream(self, messages, cfg, on_delta=None, **kw):
        if self.hook:
            self.hook(len(self.streams))
        return super().stream(messages, cfg, on_delta=on_delta, **kw)

    def go(self, task="do it until finished"):
        with mock.patch.object(tools, "run", side_effect=self.run_tool),\
             base.ordinary_window(),\
             mock.patch.object(send, "release_all") as rel:
            self.released = rel
            return actloop.run(
                task, self.cfg, initial_image="aGk=", confirm=self.confirm,
                _stream=self.stream,
                _frame=self.frame_fn or self.screen.frame,
                _sleep=self.clock.sleep, _clock=self.clock.now,
                _table=self.table_fn, _decider=self.decider,
                _proof=base.Proven())


def early_cfg(**act_extra):
    return {"agent": {}, "act": {"early_done": "true", **act_extra}}


class EarlyDone(unittest.TestCase):
    def rig(self, replies, done=0.85, **kw):
        rig = WRig(self, replies, decider=FakeDecider(done=done),
                   cfg=early_cfg(), **kw)
                                                                     
        rig.hook = lambda i: join_thread("early-done") if i == 1 else None
        return rig

    def test_off_by_default_never_asks_task_done(self):
        rig = WRig(self, ['click 1 1', 'done shows "Finished" "x"'], react=True,
                   decider=FakeDecider(done=0.99))
        r = rig.go()
        self.assertEqual(rig.decider.asked("task_done"), [])
        self.assertTrue(r.startswith("ACTED"), r)

    def test_unchanged_frame_does_not_end_the_task(self):
                                                                           
        rig = self.rig(['click 1 1', 'type "a"\ndone shows "Finished" "x"'],
                       react=False)
        rig.hook = None
        r = rig.go()
        self.assertEqual(rig.decider.asked("task_done"), [])
        self.assertEqual(len(rig.streams), 2)                              
        self.assertEqual([c[0] for c in rig.calls], ["click", "type_text"])
        self.assertTrue(r.startswith("ACTED"), r)

    def test_changed_frame_high_p_asks_the_model_for_its_checks(self):
        rig = self.rig(['click 1 1', 'click 2 2\ndone "x"',
                        'done shows "Finished" "checked"'], react=True)
        r = rig.go()
        self.assertEqual(len(rig.decider.asked("task_done")), 1)
        self.assertEqual(len(rig.streams), 3)
        self.assertIn("done needs a check", rig.fed_back(2))
        self.assertEqual([c[0] for c in rig.calls], ["click"])
        self.assertTrue(r.startswith("ACTED (1 steps)"), r)
        self.assertIn("checked", r)
        rig.released.assert_called()

    def test_below_the_bar_the_model_carries_on(self):
        rig = self.rig(['click 1 1', 'type "a"\ndone shows "Finished" "x"'], done=0.75,
                       react=True)
        r = rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["click", "type_text"])
        self.assertIn("x", r)

    def test_failing_verify_continues_and_early_done_stays_off(self):
        rig = self.rig(['click 1 1', 'type "a"', 'done shows "Finished" "ok"',
                        'done shows "Finished" "ok"'], react=True)
        with mock.patch.object(act, "_unsupported_done",
                               return_value="no sign it happened"):
            r = rig.go()
        self.assertEqual(len(rig.streams), 4)
        self.assertEqual([c[0] for c in rig.calls], ["click"])
        self.assertIn("not confirmed", rig.fed_back(3))
        self.assertEqual(len(rig.decider.asked("task_done")), 1)
        self.assertTrue(r.startswith("UNPROVEN"), r)

    def test_screen_moved_since_the_judged_frame_is_not_a_done(self):
        rig = self.rig(['click 1 1', 'type "a"', 'done shows "Finished" "ok"'], react=True)
        hook = rig.hook

        def moved(i):
            hook(i)
            if i == 1:
                rig.screen.value = OTHER
        rig.hook = moved
        rig.go()
        self.assertEqual(len(rig.streams), 3)
        self.assertEqual([c[0] for c in rig.calls], ["click"])

    def test_the_model_stream_does_not_wait_for_the_decider(self):
        gate = threading.Event()
        dec = FakeDecider(done=0.9)

        def slow(*a, **kw):
            gate.wait(5)
            return verdict("task_done", 0.0)
        dec.task_done = slow
        rig = WRig(self, ['click 1 1', 'done shows "Finished" "x"'], decider=dec,
                   cfg=early_cfg(), react=True)
        t0 = time.monotonic()
        try:
            r = rig.go()
        finally:
            gate.set()
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual(len(rig.streams), 2)
        self.assertTrue(r.startswith("ACTED"), r)

    def test_decider_failure_is_not_done(self):
        rig = self.rig(['click 1 1', 'type "a"\ndone shows "Finished" "x"'], react=True)
        rig.decider.task_done = lambda *a, **kw: (_ for _ in ()).throw(
            TimeoutError())
        rig.hook = lambda i: join_thread("early-done") if i == 1 else None
        rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["click", "type_text"])

    def test_a_failed_verdict_with_ok_false_is_not_done(self):
        rig = self.rig(['click 1 1', 'type "a"\ndone shows "Finished" "x"'], react=True)
        rig.decider.task_done = lambda *a, **kw: verdict(
            "task_done", 0.95, ok=False, source="default")
        rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["click", "type_text"])


class EarlyDoneGuards(unittest.TestCase):
    def test_asks_the_task_not_the_step(self):
        rig = WRig(self, ['click 1 1', 'click 2 2\ndone shows "Finished" "x"', 'done shows "Finished" "n"'],
                   decider=FakeDecider(done=0.9), cfg=early_cfg(),
                   react=True)
        rig.hook = lambda i: join_thread("early-done") if i == 1 else None
        rig.go("send the report")
        calls = rig.decider.asked("task_done")
        self.assertEqual(calls[0][2], "send the report")

    def test_a_refused_last_command_never_asks(self):
        rig = WRig(self, ['click 1 1', 'done shows "Finished" "x"'],
                   decider=FakeDecider(done=0.99), cfg=early_cfg(),
                   react=True)
        with mock.patch.object(act, "_gate", return_value="REFUSED: no"):
            rig.go()
        self.assertEqual(rig.decider.asked("task_done"), [])


class Replan(unittest.TestCase):
    def rig(self, replies, plan, *, decider=None, **kw):
        rig = WRig(self, replies, decider=decider or FakeDecider(replan=0.7),
                   **kw)
        rig.frame_fn = TimedScreen(rig.clock, plan).frame
        return rig

    def test_popup_mid_queue_at_0_7_drops_the_rest(self):
                                                                       
                                                 
        rig = self.rig(['click 1 1\nwait 1500\ntype "a"\ndone shows "Finished" "x"',
                        'done shows "Finished" "ok"'],
                       [(0, fr.BLANK), (0.2, fr.MENU), (1.4, POPUP)])
        r = rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["click"])
        self.assertEqual(len(rig.decider.asked("needs_replan")), 1)
        self.assertIn(watch.REPLAN_FEEDBACK, rig.fed_back(1))
        self.assertIn('type "a"', rig.fed_back(1))                           
        self.assertTrue(r.startswith("ACTED"), r)

    def test_decider_timeout_during_a_popup_also_drops(self):
        dec = FakeDecider(replan_exc=TimeoutError("slow"))
        rig = self.rig(['click 1 1\nwait 1500\ntype "a"', 'done shows "Finished" "ok"'],
                       [(0, fr.BLANK), (0.2, fr.MENU), (1.4, POPUP)],
                       decider=dec)
        rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["click"])
        self.assertIn(watch.REPLAN_FEEDBACK, rig.fed_back(1))

    def test_failed_verdict_drops(self):
        dec = FakeDecider(replan_verdict=verdict(
            "needs_replan", 1.0, ok=False, source="default"))
        rig = self.rig(['click 1 1\nwait 1500\ntype "a"', 'done shows "Finished" "ok"'],
                       [(0, fr.BLANK), (0.2, fr.MENU), (1.4, POPUP)],
                       decider=dec)
        rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["click"])

    def test_low_p_keeps_the_queue_and_rebases(self):
        rig = self.rig(['click 1 1\nwait 1500\ntype "a"\ntype "b"\n'
                        'done shows "Finished" "x"'],
                       [(0, fr.BLANK), (0.2, fr.MENU), (1.4, POPUP)],
                       decider=FakeDecider(replan=0.5))
        r = rig.go()
        self.assertEqual([c[0] for c in rig.calls],
                         ["click", "type_text", "type_text"])
        self.assertEqual(len(rig.decider.asked("needs_replan")), 1)
        self.assertNotIn(watch.REPLAN_FEEDBACK, rig.fed_back(0))
        self.assertTrue(r.startswith("ACTED"), r)

    def test_wisps_own_last_action_does_not_trigger_a_replan(self):
                                                                      
                                                         
        rig = self.rig(['click 1 1\ntype "a"\ndone shows "Finished" "x"'],
                       [(0, fr.BLANK), (0.2, fr.MENU)])
        r = rig.go()
        self.assertEqual(rig.decider.asked("needs_replan"), [])
        self.assertEqual([c[0] for c in rig.calls], ["click", "type_text"])
        self.assertTrue(r.startswith("ACTED"), r)

    def test_a_late_reaction_inside_the_quiet_window_is_the_actions(self):
                                                                        
                                               
        rig = self.rig(['click 1 1\nwait 700\ntype "a"\ndone shows "Finished" "x"',
                        'done shows "Finished" "y"'],
                       [(0, fr.BLANK), (0.8, POPUP)],
                       cfg={"agent": {}, "act": {"settle_s": "0.3"}})
        rig.go()
        self.assertEqual(rig.decider.asked("needs_replan"), [])
        self.assertEqual([c[0] for c in rig.calls], ["click", "type_text"])

    def test_a_small_change_never_asks(self):
        rig = self.rig(['click 1 1\nwait 1500\ntype "a"\ndone shows "Finished" "x"'],
                       [(0, fr.BLANK), (0.2, fr.MENU),
                        (1.4, fr.frame((20, 5, 20, 30, 200),
                                       (10, 10, 2, 2, 255)))])
        rig.go()
        self.assertEqual(rig.decider.asked("needs_replan"), [])
        self.assertEqual(len(rig.calls), 2)

    def test_unreadable_frames_never_ask(self):
        rig = self.rig(['click 1 1\nwait 1500\ntype "a"\ndone shows "Finished" "x"'],
                       [(0, fr.BLANK)])
        rig.frame_fn = lambda: None
        rig.go()
        self.assertEqual(rig.decider.asked("needs_replan"), [])
        self.assertEqual(len(rig.calls), 2)


class ReplanWatchUnit(unittest.TestCase):
    def make(self, answer):
        clock = base.Clock()
        screen = {"f": fr.BLANK}
        asked = []

        def ask(cur):
            asked.append(cur)
            if isinstance(answer, Exception):
                raise answer
            return answer
        w = watch.ReplanWatch(lambda: screen["f"], ask, clock.now)
        return w, clock, screen, asked

    def test_polls_at_the_settle_interval(self):
        w, clock, screen, asked = self.make(verdict("needs_replan", 0.9))
        w.dispatched()
        clock.t = 2.0
        screen["f"] = POPUP
        self.assertTrue(w.poll())
        self.assertEqual(len(asked), 1)
        w2, clock2, screen2, asked2 = self.make(verdict("needs_replan", 0.1))
        w2.dispatched()
        clock2.t = 0.1                                                
        screen2["f"] = POPUP
        self.assertFalse(w2.poll())
        self.assertEqual(asked2, [])

    def test_exactly_one_second_after_is_still_the_actions(self):
        w, clock, screen, asked = self.make(verdict("needs_replan", 0.9))
        w.dispatched()
        clock.t = 1.0
        screen["f"] = POPUP
        self.assertFalse(w.poll())
        self.assertEqual(asked, [])

    def test_garbage_answers_fail_closed(self):
        for bad in (None, object(), types.SimpleNamespace(p=float("nan")),
                    types.SimpleNamespace(p=True)):
            w, clock, screen, asked = self.make(bad)
            w.dispatched()
            clock.t = 2.0
            screen["f"] = POPUP
            self.assertTrue(w.poll(), bad)

    def test_disarmed_watch_is_silent(self):
        w, clock, screen, asked = self.make(verdict("needs_replan", 0.9))
        w.dispatched()
        w.disarm()
        clock.t = 2.0
        screen["f"] = POPUP
        self.assertFalse(w.poll())


class ReplanArming(unittest.TestCase):
    def rig(self, dec, cfg=None):
        rig = WRig(self, ['click 1 1\nwait 1500\ntype "a"', 'done shows "Finished" "ok"'],
                   decider=dec, cfg=cfg)
        rig.frame_fn = TimedScreen(rig.clock, [
            (0, fr.BLANK), (0.2, fr.MENU), (1.4, POPUP)]).frame
        return rig

    def test_local_only_decider_never_arms_the_watch(self):
        dec = FakeDecider(replan=1.0)
        dec.local = True
        rig = self.rig(dec)
        rig.go()
        self.assertEqual(dec.asked("needs_replan"), [])
        self.assertEqual([c[0] for c in rig.calls], ["click", "type_text"])

    def test_setting_off_never_arms_the_watch(self):
        dec = FakeDecider(replan=1.0)
        rig = self.rig(dec, cfg={"agent": {}, "act": {"replan_watch": "false"}})
        rig.go()
        self.assertEqual(dec.asked("needs_replan"), [])

    def test_armed_decider_failure_still_drops(self):
        dec = FakeDecider(replan_exc=TimeoutError("slow"))
        rig = self.rig(dec)
        rig.go()
        self.assertEqual([c[0] for c in rig.calls], ["click"])

    def test_drops_are_capped_at_two_per_run(self):
        popups = [POPUP, OTHER, POPUP, OTHER, POPUP, OTHER]
        dec = FakeDecider(replan=1.0)
        reps = ['click 1 1\nwait 1500\ntype "a"'] * 3 + ['done shows "Finished" "ok"']
        rig = WRig(self, reps, decider=dec)
        t = rig.clock

        def f():
                                                 
            return popups[int(t.t // 1.4) % len(popups)]
        rig.frame_fn = f
        rig.go()
        self.assertLessEqual(len(dec.asked("needs_replan")), watch.MAX_DROPS)

    def test_stop_during_a_slow_ask_is_prompt(self):
        gate = threading.Event()
        stop = {"v": False}
        clock = base.Clock()
        screen = {"f": fr.BLANK}

        def ask(cur):
            stop["v"] = True
            gate.wait(5)
            return verdict("needs_replan", 0.0)
        w = watch.ReplanWatch(lambda: screen["f"], ask, clock.now,
                              stopped=lambda: stop["v"])
        w.dispatched()
        clock.t = 2.0
        screen["f"] = POPUP
        t0 = time.monotonic()
        try:
            self.assertFalse(w.poll())
        finally:
            gate.set()
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_two_drops_disarm_the_unit(self):
        clock = base.Clock()
        screen = {"f": fr.BLANK}
        drops = {"n": 0}
        w = watch.ReplanWatch(lambda: screen["f"],
                              lambda c: verdict("needs_replan", 1.0),
                              clock.now, drops=drops)
        hits = []
        for i in range(4):
            w.dispatched()
            clock.t += 2.0
            screen["f"] = POPUP if i % 2 == 0 else OTHER
            hits.append(w.poll())
        self.assertEqual(hits, [True, True, False, False])


class RiskCheck(unittest.TestCase):
    TABLE = '#1 button "Next" @10,10'

    def run_rig(self, decider, on, confirm_answer=True):
        cfg = {"agent": {}}
        if on:
            cfg["decider"] = {"risk_check": "true"}
        confirm = _Confirm(confirm_answer)
        rig = WRig(self, ['click 1 1\ndone shows "Finished" "x"', 'done shows "Finished" "gave up"',
                         'done shows "Finished" "gave up"'],
                   decider=decider, cfg=cfg,
                   confirm=confirm, react=True)
        rig.table_fn = staticmethod(lambda: self.TABLE)
        return rig, confirm, rig.go()

    def test_off_makes_no_risk_call(self):
        dec = FakeDecider(risk=1.0)
        rig, confirm, _ = self.run_rig(dec, False)
        self.assertEqual(dec.asked("risk"), [])
        self.assertEqual(confirm.prompts, [])
        self.assertEqual([c[0] for c in rig.calls], ["click"])

    def test_on_with_high_risk_asks(self):
        dec = FakeDecider(risk=0.9)
        rig, confirm, _ = self.run_rig(dec, True)
        self.assertEqual(len(dec.asked("risk")), 1)
        self.assertEqual(len(confirm.prompts), 1)
                                                                       
                             
        _, table, step = dec.asked("risk")[0]
        self.assertEqual(table, self.TABLE)
        self.assertEqual(step, "click 1,1")
        self.assertEqual([c[0] for c in rig.calls], ["click"])            

    def test_a_no_to_the_risk_ask_skips_the_action(self):
        dec = FakeDecider(risk=0.9)
        rig, confirm, _ = self.run_rig(dec, True, confirm_answer=False)
        self.assertEqual(len(confirm.prompts), 1)
        self.assertEqual(rig.calls, [])

    def test_on_with_low_risk_runs_without_asking(self):
        dec = FakeDecider(risk=0.1)
        rig, confirm, _ = self.run_rig(dec, True)
        self.assertEqual(len(dec.asked("risk")), 1)
        self.assertEqual(confirm.prompts, [])
        self.assertEqual([c[0] for c in rig.calls], ["click"])

    def test_on_with_a_decider_failure_asks(self):
        for kw in ({"risk_exc": TimeoutError("slow")},
                   {"risk_verdict": verdict("risk", 0.0, ok=False,
                                            source="default")},
                   {"risk_verdict": verdict("risk", 1.0, ok=False,
                                            source="default")}):
            dec = FakeDecider(**kw)
            rig, confirm, _ = self.run_rig(dec, True)
            self.assertEqual(len(confirm.prompts), 1, kw)


class _Confirm:
    def __init__(self, answer=True):
        self.answer, self.prompts = answer, []
        self.last, self.rich = "", True

    def __call__(self, prompt, kind="confirm", always=False):
        self.prompts.append(prompt)
        self.last = "yes" if self.answer else "no"
        return self.answer


class Settings(unittest.TestCase):
    def test_keys_are_declared_default_off_and_safety_keys(self):
        from wisp import ipc
        fields = {f.key: f for f in settings_schema.FIELDS}
        for k in ("act.early_done", "decider.risk_check"):
            self.assertIn(k, fields)
            self.assertEqual(fields[k].default, "false")
        self.assertTrue(ipc.is_safety_config_key("decider.risk_check"))
        for k in ("act.early_done", "act.replan_watch"):
            self.assertTrue(ipc.is_safety_config_key(k), k)
        self.assertEqual(fields["act.replan_watch"].default, "true")
        self.assertTrue(watch.replan_watch_on({}))
        self.assertFalse(watch.replan_watch_on(
            {"act": {"replan_watch": "false"}}))
        self.assertFalse(watch.early_done_on({}))
        self.assertFalse(watch.risk_check_on({}))
        self.assertTrue(watch.early_done_on({"act": {"early_done": "true"}}))
        self.assertTrue(watch.risk_check_on(
            {"decider": {"risk_check": "true"}}))


if __name__ == "__main__":
    unittest.main()
