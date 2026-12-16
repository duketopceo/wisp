#!/usr/bin/env python3
"""Confirm card backend (W25, Ember U15): prompt ids, timeout, deny result.

The confirm prompt rides the same prompt-id channel as a clarify prompt
(#66): the daemon publishes `confirm` next to `choices`/`prompt_id`, a
reply with another id is ignored, and no reply inside `confirm_timeout`
seconds resolves as deny. The timeout is daemon-side (the waiter's own
deadline on an injectable clock); the shell adds no timer for it.
"""
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import act, cancel, confirm, copy as wcopy, state  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class ConfirmBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.st = state.State(pathlib.Path(self.tmp.name) / "state.json",
                              write_initial=False)
        self.clock = Clock()
        self.broker = cancel.PromptBroker(clock=self.clock)
        self.token = cancel.CancelToken()
        self.ask = confirm.make(self.st, self.broker.waiter(self.token),
                                self.token, "t1", {}, clock=self.clock)
        self.out = {}

    def run_confirm(self, prompt="run click: save?"):
        def go():
            try:
                self.out["ok"] = self.ask(prompt)
            except cancel.Cancelled:
                self.out["cancelled"] = True
        th = threading.Thread(target=go, daemon=True)
        th.start()
        self.addCleanup(th.join, 2)
        for _ in range(400):
            if self.broker.pending_id:
                return th
            time.sleep(0.005)
        self.fail("confirm never became pending")

    def wait_done(self, th):
        th.join(3)
        self.assertFalse(th.is_alive(), "confirm did not finish")


class TestConfirmPublish(ConfirmBase):
    def test_confirm_absent_by_default(self):
        self.assertIsNone(self.st.snapshot()["confirm"])

    def test_pending_confirm_publishes_card_with_prompt_id(self):
        th = self.run_confirm()
        snap = self.st.snapshot()
        pid = self.broker.pending_id
        self.assertEqual(snap["status"], "awaiting_choice")
        self.assertEqual(snap["prompt_id"], pid)
        self.assertEqual(snap["confirm"]["prompt_id"], pid)
        self.assertEqual(snap["confirm"]["prompt"], "run click: save?")
        self.assertEqual(snap["confirm"]["timeout_s"], 120)
        self.assertEqual(snap["choices"], ["run click: save? — yes", "no"])
        self.broker.offer(pick="no", prompt_id=pid)
        self.wait_done(th)

    def test_answer_clears_the_card(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        self.assertTrue(self.broker.offer(index=1, prompt_id=pid)["ok"])
        self.wait_done(th)
        self.assertTrue(self.out["ok"])
        self.assertEqual(self.ask.last, "yes")
        snap = self.st.snapshot()
        self.assertIsNone(snap["confirm"])
        self.assertEqual((snap["status"], snap["choices"], snap["prompt_id"]),
                         ("acting", [], ""))

    def test_no_is_deny(self):
        th = self.run_confirm()
        self.broker.offer(pick="no", prompt_id=self.broker.pending_id)
        self.wait_done(th)
        self.assertFalse(self.out["ok"])
        self.assertEqual(self.ask.last, "no")


class TestPromptIdMismatch(ConfirmBase):
    def test_reply_with_another_prompt_id_is_ignored(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        r = self.broker.offer(pick="no", prompt_id="p-old")
        self.assertEqual(r, {"ok": False, "error": "stale_prompt"})
        self.assertTrue(th.is_alive())
        self.assertEqual(self.st.snapshot()["confirm"]["prompt_id"], pid)
        # the right id still answers it
        self.assertTrue(self.broker.offer(index=1, prompt_id=pid)["ok"])
        self.wait_done(th)
        self.assertTrue(self.out["ok"])

    def test_reply_after_the_confirm_ended_is_stale(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        self.broker.offer(pick="no", prompt_id=pid)
        self.wait_done(th)
        self.assertEqual(self.broker.offer(pick="no", prompt_id=pid),
                         {"ok": False, "error": "stale_prompt"})

    def test_a_pick_that_was_not_offered_is_rejected(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        r = self.broker.offer(pick="yes please", prompt_id=pid)
        self.assertEqual(r["error"], "not_offered")
        self.assertTrue(th.is_alive())
        self.broker.offer(pick="no", prompt_id=pid)
        self.wait_done(th)


class TestConfirmTimeout(ConfirmBase):
    def test_timeout_resolves_as_deny_and_clears_the_card(self):
        th = self.run_confirm()
        self.clock.t += 119.0
        time.sleep(0.08)
        self.assertTrue(th.is_alive(), "denied before the deadline")
        self.assertIsNotNone(self.st.snapshot()["confirm"])
        self.clock.t += 2.0
        self.wait_done(th)
        self.assertFalse(self.out["ok"])
        self.assertEqual(self.ask.last, "timeout")
        snap = self.st.snapshot()
        self.assertIsNone(snap["confirm"])
        self.assertEqual((snap["status"], snap["prompt_id"]), ("acting", ""))

    def test_late_reply_after_timeout_is_stale(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        self.clock.t += 500
        self.wait_done(th)
        self.assertEqual(self.broker.offer(pick="no", prompt_id=pid)["error"],
                         "stale_prompt")

    def test_timeout_is_configurable_and_clamped(self):
        t = confirm.timeout_s
        self.assertEqual(t({}), 120)
        self.assertEqual(t({"agent": {"confirm_timeout": "45"}}), 45)
        self.assertEqual(t({"agent": {"confirm_timeout": "1"}}), 5)
        self.assertEqual(t({"agent": {"confirm_timeout": "99999"}}), 600)
        self.assertEqual(t({"agent": {"confirm_timeout": "soon"}}), 120)

    def test_published_timeout_follows_config(self):
        ask = confirm.make(self.st, self.broker.waiter(self.token),
                           self.token, "t1",
                           {"agent": {"confirm_timeout": "30"}},
                           clock=self.clock)
        th = threading.Thread(target=lambda: ask("p?"), daemon=True)
        th.start()
        for _ in range(400):
            if self.broker.pending_id:
                break
            time.sleep(0.005)
        self.assertEqual(self.st.snapshot()["confirm"]["timeout_s"], 30)
        self.clock.t += 31
        th.join(3)
        self.assertFalse(th.is_alive())

    def test_stop_during_confirm_cancels(self):
        th = self.run_confirm()
        self.token.cancel()
        th.join(3)
        self.assertFalse(th.is_alive())
        self.assertTrue(self.out.get("cancelled"))  # token.check() raised


class TestConfirmActionStream(ConfirmBase):
    """U2: the confirm card is a state in the action stream — an
    `awaiting` entry carrying the offered picks, transitioned on the
    same answer path the card resolves."""

    def last_entry(self, kind="confirm"):
        return [a for a in self.st.snapshot()["actions"]
                if a["kind"] == kind][-1]

    def test_pending_confirm_publishes_an_awaiting_entry(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        e = self.last_entry()
        self.assertEqual(e["status"], "awaiting")
        self.assertEqual(e["label"], "run click: save?")
        self.assertEqual(e["prompt_id"], pid)
        self.assertEqual(e["options"], ["run click: save? — yes", "no"])
        self.broker.offer(pick="no", prompt_id=pid)
        self.wait_done(th)

    def test_yes_transitions_the_entry_to_done(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        e = self.last_entry()
        self.broker.offer(index=1, prompt_id=pid)
        self.wait_done(th)
        self.assertTrue(self.out["ok"])
        done = self.last_entry()
        self.assertEqual(done["id"], e["id"])  # same entry, not a new row
        self.assertEqual(done["status"], "done")

    def test_no_transitions_to_cancelled_denied(self):
        th = self.run_confirm()
        self.broker.offer(pick="no", prompt_id=self.broker.pending_id)
        self.wait_done(th)
        e = self.last_entry()
        self.assertEqual(e["status"], "cancelled")
        self.assertEqual(e["reason"], "denied")

    def test_timeout_transitions_to_cancelled_timeout(self):
        th = self.run_confirm()
        self.clock.t += 500
        self.wait_done(th)
        e = self.last_entry()
        self.assertEqual(e["status"], "cancelled")
        self.assertEqual(e["reason"], "timeout")

    def test_interrupt_transitions_to_cancelled_interrupted(self):
        th = self.run_confirm()
        self.token.cancel()
        self.wait_done(th)
        e = self.last_entry()
        self.assertEqual(e["status"], "cancelled")
        self.assertEqual(e["reason"], "interrupted")


class TestHandoffAndAlways(ConfirmBase):
    """U3: kind="handoff" swaps the card to done/cancel (the user takes
    the step, wisp never runs it) and carries the kind through
    state.confirm + the stream entry; always=True adds the session
    grant pick."""

    def run_kind(self, prompt="needs you: sign in", kind="confirm",
                 always=False):
        def go():
            try:
                self.out["ok"] = self.ask(prompt, kind=kind,
                                          always=always)
            except cancel.Cancelled:
                self.out["cancelled"] = True
        th = threading.Thread(target=go, daemon=True)
        th.start()
        self.addCleanup(th.join, 2)
        for _ in range(400):
            if self.broker.pending_id:
                return th
            time.sleep(0.005)
        self.fail("confirm never became pending")

    def test_handoff_card_options_and_state(self):
        th = self.run_kind(kind="handoff")
        snap = self.st.snapshot()
        self.assertEqual(snap["confirm"]["kind"], "handoff")
        self.assertEqual(snap["choices"],
                         ["needs you: sign in — done", "cancel"])
        e = [a for a in snap["actions"] if a["kind"] == "handoff"][-1]
        self.assertEqual(e["status"], "awaiting")
        self.assertEqual(e["options"], snap["choices"])
        self.broker.offer(index=2, prompt_id=self.broker.pending_id)
        self.wait_done(th)
        self.assertFalse(self.out["ok"])     # cancel -> the step skipped
        self.assertEqual(self.ask.last, "no")

    def test_handoff_done_is_a_yes(self):
        th = self.run_kind(kind="handoff")
        self.broker.offer(index=1, prompt_id=self.broker.pending_id)
        self.wait_done(th)
        self.assertTrue(self.out["ok"])
        self.assertEqual(self.ask.last, "yes")
        e = [a for a in self.st.snapshot()["actions"]
             if a["kind"] == "handoff"][-1]
        self.assertEqual(e["status"], "done")

    def test_always_adds_the_grant_pick(self):
        th = self.run_kind(always=True)
        snap = self.st.snapshot()
        self.assertEqual(snap["choices"],
                         ["needs you: sign in — yes", "always", "no"])
        self.broker.offer(pick="always",
                          prompt_id=self.broker.pending_id)
        self.wait_done(th)
        self.assertTrue(self.out["ok"])
        self.assertEqual(self.ask.last, "always")
        e = [a for a in self.st.snapshot()["actions"]
             if a["kind"] == "confirm"][-1]
        self.assertEqual(e["status"], "done")
        self.assertEqual(e["reason"], "always")

    def test_rich_marker_and_default_kind(self):
        self.assertTrue(self.ask.rich)
        th = self.run_kind()                 # no kwargs -> plain confirm
        snap = self.st.snapshot()
        self.assertEqual(snap["confirm"]["kind"], "confirm")
        self.assertEqual(snap["choices"],
                         ["needs you: sign in — yes", "no"])
        self.broker.offer(pick="no", prompt_id=self.broker.pending_id)
        self.wait_done(th)


class TestDenyResult(unittest.TestCase):
    def gate(self, last):
        def ask(prompt):
            return False
        ask.last = last
        return act._gate("close", "w1", {}, ask, state=None)

    def test_timeout_publishes_its_own_result(self):
        r = self.gate("timeout")
        self.assertEqual(r, "SKIPPED (close confirmation timed out)")
        self.assertEqual(wcopy.translate_result(r)["text"],
                         "skipped, no answer")

    def test_a_no_still_reads_you_said_no(self):
        r = self.gate("no")
        self.assertEqual(r, "SKIPPED (close declined by user)")
        self.assertEqual(wcopy.translate_result(r)["text"],
                         "skipped, you said no")


class TestSourceField(ConfirmBase):
    """U7: `source` names who raised the published prompt (empty for a
    turn's own card) and rides the snapshot beside prompt_id."""

    def test_source_defaults_empty_and_publishes(self):
        self.assertEqual(self.st.snapshot()["source"], "")
        self.st.transition("awaiting_choice", choices=["Allow", "No"],
                           prompt_id="p1", source="agent:scout")
        self.assertEqual(self.st.snapshot()["source"], "agent:scout")
        self.st.transition("idle", source="")
        self.assertEqual(self.st.snapshot()["source"], "")


class TestCountdownPill(ConfirmBase):
    """U9 (R12): the daemon owns the clock and publishes the deadline; a
    hover pause shifts it, capped at 30 s in total; only a timeout, the
    pause cap or a no resolves unconfirmed."""

    def pause(self, pid=None):
        return self.broker.pause(prompt_id=pid or self.broker.pending_id)

    def resume(self, pid=None):
        return self.broker.resume(prompt_id=pid or self.broker.pending_id)

    def traced(self):
        events = []
        from wisp import trace
        return events, mock.patch.object(
            trace, "emit", side_effect=lambda *a, **k: events.append(a))

    def test_card_publishes_deadline_and_paused(self):
        with mock.patch.object(confirm.time, "time", return_value=5000.0):
            th = self.run_confirm()
        c = self.st.snapshot()["confirm"]
        self.assertEqual(c["deadline_ts"], 5120.0)
        self.assertEqual(c["remaining_s"], 120)
        self.assertIs(c["paused"], False)
        self.broker.offer(pick="no", prompt_id=self.broker.pending_id)
        self.wait_done(th)

    def test_timeout_is_not_confirmed_and_records_confirm_timeout(self):
        events, patcher = self.traced()
        with patcher:
            th = self.run_confirm()
            self.clock.t += 121
            self.wait_done(th)
        self.assertFalse(self.out["ok"])
        self.assertEqual(self.ask.last, "timeout")
        self.assertIn("confirm_timeout", [e[1] for e in events])

    def test_pause_and_resume_keep_the_remaining_time(self):
        th = self.run_confirm()
        self.clock.t += 100.0                 # 20 s left
        self.assertTrue(self.pause()["ok"])
        self.clock.t += 25.0                  # paused: the clock is held
        time.sleep(0.08)
        self.assertTrue(th.is_alive())
        snap = self.broker.snapshot()
        self.assertTrue(snap["paused"])
        self.assertAlmostEqual(snap["remaining_s"], 20.0, places=3)
        self.assertTrue(self.resume()["ok"])
        self.assertAlmostEqual(self.broker.snapshot()["remaining_s"], 20.0,
                               places=3)
        self.clock.t += 19.0
        time.sleep(0.08)
        self.assertTrue(th.is_alive(), "denied 1 s early after a pause")
        self.clock.t += 2.0
        self.wait_done(th)
        self.assertEqual(self.ask.last, "timeout")

    def test_pause_publishes_state_and_resume_shifts_the_deadline(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        with mock.patch.object(confirm.time, "time", return_value=9000.0):
            self.pause(pid)
            confirm.publish_timing(self.st, self.broker)
        c = self.st.snapshot()["confirm"]
        self.assertIs(c["paused"], True)
        self.assertEqual(c["deadline_ts"], 9120.0)
        self.assertEqual(c["remaining_s"], 120.0)
        self.assertEqual(c["prompt_id"], pid)
        self.clock.t += 10
        self.resume(pid)
        with mock.patch.object(confirm.time, "time", return_value=9010.0):
            confirm.publish_timing(self.st, self.broker)
        c = self.st.snapshot()["confirm"]
        self.assertIs(c["paused"], False)
        self.assertEqual(c["deadline_ts"], 9130.0)
        self.broker.offer(pick="no", prompt_id=pid)
        self.wait_done(th)

    def test_published_timeout_is_the_effective_one_under_a_run_deadline(self):
        # P3: park_prompt shortens the wait under the run's wall-clock
        # bound; the pill's bar must start full against that, not drained
        self.ask._run_deadline = time.monotonic() + 30
        th = self.run_confirm()
        c = self.st.snapshot()["confirm"]
        self.assertLessEqual(c["timeout_s"], 30)
        self.assertGreater(c["timeout_s"], 20)
        self.assertEqual(c["timeout_s"], c["remaining_s"])
        self.broker.offer(pick="no", prompt_id=self.broker.pending_id)
        self.wait_done(th)

    def test_published_timeout_is_unchanged_without_a_deadline(self):
        th = self.run_confirm()
        self.assertEqual(self.st.snapshot()["confirm"]["timeout_s"], 120)
        self.broker.offer(pick="no", prompt_id=self.broker.pending_id)
        self.wait_done(th)

    def handler(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader(
            "wispd_confirm_test", str(ROOT / "wispd"))
        spec = importlib.util.spec_from_loader("wispd_confirm_test", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        ctl = {"stop": threading.Event(), "busy": threading.Event(),
               "interrupt": threading.Event(),
               "choice_event": threading.Event(), "choice_pick": "",
               "broker": self.broker, "token": None, "rec": None,
               "rec_lock": threading.Lock()}
        return mod._handler(self.st, {}, ctl)

    def test_confirm_pause_without_an_id_needs_a_pending_confirm(self):
        me = {"pid": os.getpid(), "uid": os.getuid()}
        handle = self.handler()
        # nothing pending: refused, not a silent pause of nothing
        r = handle({"cmd": "confirm_pause", "paused": True}, me)
        self.assertEqual(r["error"], "bad_request")
        # a pending non-confirm prompt (a question) is never paused blind
        th = self.run_confirm()
        pid = self.broker.pending_id
        self.st.transition("awaiting_choice", confirm={
            "prompt_id": pid, "prompt": "q", "timeout_s": 120,
            "kind": "question", "deadline_ts": 1.0, "paused": False})
        r = handle({"cmd": "confirm_pause", "paused": True}, me)
        self.assertEqual(r["error"], "bad_request")
        self.assertIsNone(self.broker.snapshot()["paused"] or None)
        # a pending plain confirm may be held without the id (the CLI)
        self.st.transition("awaiting_choice", confirm={
            "prompt_id": pid, "prompt": "q", "timeout_s": 120,
            "kind": "confirm", "deadline_ts": 1.0, "paused": False})
        r = handle({"cmd": "confirm_pause", "paused": True}, me)
        self.assertTrue(r["ok"], r)
        # with the id it works as before
        r = handle({"cmd": "confirm_pause", "paused": False,
                    "prompt_id": pid}, me)
        self.assertTrue(r["ok"], r)
        self.broker.offer(pick="no", prompt_id=pid)
        self.wait_done(th)

    def test_a_31s_pause_resolves_to_no(self):
        events, patcher = self.traced()
        with patcher:
            th = self.run_confirm()
            self.pause()
            self.clock.t += 29.0
            time.sleep(0.08)
            self.assertTrue(th.is_alive())
            self.clock.t += 2.0               # 31 s total
            self.wait_done(th)
        self.assertFalse(self.out["ok"])
        self.assertEqual(self.ask.last, "timeout")
        self.assertIn("confirm_timeout", [e[1] for e in events])
        self.assertIsNone(self.st.snapshot()["confirm"])

    def test_pause_budget_is_total_across_pauses(self):
        th = self.run_confirm()
        self.pause()
        self.clock.t += 20
        self.resume()
        self.pause()
        self.clock.t += 9
        time.sleep(0.08)
        self.assertTrue(th.is_alive())
        self.assertAlmostEqual(self.broker.snapshot()["pause_left_s"], 1.0,
                               places=3)
        self.clock.t += 2
        self.wait_done(th)
        self.assertFalse(self.out["ok"])

    def test_pause_after_the_confirm_ended_is_stale(self):
        th = self.run_confirm()
        pid = self.broker.pending_id
        self.pause()
        self.clock.t += 30
        self.wait_done(th)
        self.assertEqual(self.broker.pause(prompt_id=pid)["error"],
                         "stale_prompt")

    def test_turn_cancel_while_paused_cancels_the_confirm(self):
        th = self.run_confirm()
        self.pause()
        self.token.cancel()
        th.join(3)
        self.assertFalse(th.is_alive())
        self.assertTrue(self.out.get("cancelled"))
        # the turn unwinds to idle itself (the card is cleared there), but
        # the broker no longer holds the prompt: nothing can answer it
        self.assertEqual(self.broker.pending_id, "")

    def test_pause_for_another_prompt_or_none_is_stale(self):
        self.assertEqual(self.broker.pause(prompt_id="p1")["error"],
                         "stale_prompt")
        th = self.run_confirm()
        self.assertEqual(self.broker.pause(prompt_id="other")["error"],
                         "stale_prompt")
        self.assertEqual(self.broker.resume(prompt_id="other")["error"],
                         "stale_prompt")
        self.broker.offer(pick="no", prompt_id=self.broker.pending_id)
        self.wait_done(th)

    def test_now_is_option_one_and_cancel_is_no(self):
        th = self.run_confirm()
        self.assertTrue(self.broker.offer(
            index=1, prompt_id=self.broker.pending_id)["ok"])
        self.wait_done(th)
        self.assertTrue(self.out["ok"])
        th = self.run_confirm()
        self.broker.offer(pick="no", prompt_id=self.broker.pending_id)
        self.wait_done(th)
        self.assertFalse(self.out["ok"])
        self.assertEqual(self.ask.last, "no")

    def test_a_pick_while_paused_still_resolves(self):
        th = self.run_confirm()
        self.pause()
        self.assertTrue(self.broker.offer(
            index=1, prompt_id=self.broker.pending_id)["ok"])
        self.wait_done(th)
        self.assertTrue(self.out["ok"])


class TestCountdownSurface(unittest.TestCase):
    """U9: static checks on the QML surface (the renderer and qmltestrunner
    are not available everywhere; these run on the source)."""

    def read(self, rel):
        return (ROOT / rel).read_text(encoding="utf-8")

    def test_pill_controls_are_named_and_show_focus(self):
        qml = self.read("shell-plugin/components/ConfirmPill.qml")
        self.assertIn("Accessible.name: v.name", qml)
        # Now and Cancel are Chips: each has Accessible.name from its
        # label and a focus ring (Chip draws M.scale.focusRing when
        # focusable); the pill sets both explicitly
        for obj in ("confirmNow", "confirmCancel"):
            i = qml.index(f'objectName: "{obj}"')
            block = qml[i:i + 400]
            self.assertIn("focusable: true", block, obj)
            self.assertIn("Accessible.name: label", block, obj)
        chip = self.read("shell-plugin/components/Chip.qml")
        self.assertIn("activeFocus ? M.scale.focusRing", chip)
        self.assertIn("activeFocus ? tk.accent", chip)

    def test_now_is_option_one_and_cancel_is_the_deny(self):
        qml = self.read("shell-plugin/components/ConfirmPill.qml")
        self.assertRegex(qml, r"confirmNow[\s\S]*root\.card\.allow")
        self.assertRegex(qml, r"confirmCancel[\s\S]*root\.card\.deny")

    def test_pill_has_no_color_literals_or_copy_literals(self):
        qml = self.read("shell-plugin/components/ConfirmPill.qml")
        self.assertNotRegex(qml, r"#[0-9a-fA-F]{3,8}\b")
        for key in ("ui.confirm.now", "ui.confirm.cancel"):
            self.assertIn(key, qml)
            self.assertIn(key, wcopy.STRINGS)
        js = self.read("shell-plugin/lib/copy.js")
        for key in ("ui.confirm.now", "ui.confirm.a11y",
                    "ui.confirm.a11y.paused", "ui.confirm.paused"):
            self.assertIn(key, js)

    def test_scenes_cover_start_half_and_paused(self):
        import json
        scenes = json.loads(self.read("tests/qml/harness/scenes.json"))
        v = scenes["ConfirmPill"]["variants"]
        self.assertEqual(set(v), {"start", "half", "paused"})
        total, dl = v["start"]["card"]["timeoutS"], v["start"]["card"]["deadlineTs"]
        left = lambda x: dl - x["nowMs"] / 1000.0
        self.assertEqual(left(v["start"]), total)
        self.assertEqual(left(v["half"]), total / 2)
        self.assertIs(v["paused"]["card"]["paused"], True)

    def test_wiring_masks_the_pill_and_forwards_hold(self):
        comp = self.read("shell-plugin/Companion.qml")
        self.assertIn("layer.confirmPill", comp)
        self.assertIn("confirmHold", comp)
        svc = self.read("shell-plugin/WispService.qml")
        self.assertIn("function confirmHold", svc)
        self.assertIn('"--pause"', svc)

    def test_state_reader_carries_the_deadline(self):
        js = self.read("shell-plugin/lib/state.js")
        for token in ("deadlineTs", "remainingS", "paused"):
            self.assertIn(token, js)

    def test_bubble_hides_its_confirm_card_when_the_pill_shows(self):
        # P1: one plain confirm must not draw both the pill and the card
        bub = self.read("shell-plugin/components/Bubble.qml")
        self.assertIn('import "../lib/confirm.js" as Confirm', bub)
        self.assertRegex(bub, r"pilled:\s*Confirm\.view\(card,[^)]*\)[^\n]*\.show")
        self.assertIn("cardBody: card !== null && !pilled", bub)
        self.assertNotRegex(bub, r"visible: root\.card !== null\b")
        self.assertIn("has: cardBody ||", bub)
        # the pill leaves a card with a detail or an "always" pick to the
        # bubble: it cannot show the one or answer the other
        js = self.read("shell-plugin/lib/confirm.js")
        self.assertIn("card.detail", js)
        self.assertIn("card.middle", js)
        ol = self.read("shell-plugin/components/OverlayLayer.qml")
        self.assertNotIn("a confirm card replaces the pill (it carries", ol)

    def test_confirm_hold_never_writes_last_action(self):
        # P2: a stale_prompt or pause_exhausted reply to a hover hold must
        # not surface in the Now tab or overwrite the real choice result
        svc = self.read("shell-plugin/WispService.qml")
        self.assertIn('verb !== "confirm_hold"', svc)
        self.assertIn('verb === "confirm_hold"', svc)
        i = svc.index("function finishAction")
        block = svc[i:i + 900]
        self.assertIn('actionVerb === "confirm_hold"', block)
        self.assertLess(block.index("confirm_hold"),
                        block.index("root.lastAction = {"))


class TestCountdownCopy(unittest.TestCase):
    def test_pill_words_live_in_the_copy_table(self):
        self.assertEqual(wcopy.STRINGS["ui.confirm.now"], "now")
        self.assertIn("{prompt}", wcopy.STRINGS["ui.confirm.a11y"])
        self.assertIn("{n}", wcopy.STRINGS["ui.confirm.a11y"])


if __name__ == "__main__":
    unittest.main()
