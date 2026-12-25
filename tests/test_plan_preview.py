import base64
import json
import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")
from wisp import act, policy, tools              

_WRITE_PACK = None


def setUpModule():
    global _WRITE_PACK
    _WRITE_PACK = mock.patch.object(act, "_write_pack")
    _WRITE_PACK.start()


def tearDownModule():
    _WRITE_PACK.stop()


def msg(content=None, calls=None):
    m = {"role": "assistant", "content": content}
    if calls:
        m["tool_calls"] = calls
    return m


def call(name, arg="", i=0):
    return {"id": f"c{i}_{name}", "type": "function",
            "function": {"name": name,
                         "arguments": json.dumps({"arg": arg})}}


FOUR = [("click", "10,10"), ("type_text", "hello"), ("key", "enter"),
        ("scroll", "down")]


GATED = [("close", "w1"), ("close", "w2"), ("task_cancel", "helper")]


def four_calls():
    return [call(n, a, i) for i, (n, a) in enumerate(FOUR)]


def gated_calls():
    return [call(n, a, i) for i, (n, a) in enumerate(GATED)]


class Prompt(unittest.TestCase):
    def test_one_numbered_line_per_step(self):
        text = policy.plan_prompt(FOUR)
        lines = text.splitlines()
        self.assertEqual(lines[0], "run this plan (4 steps)?")
        self.assertEqual(lines[1:], ["1. click 10,10", "2. type_text hello",
                                     "3. key enter", "4. scroll down"])

    def test_the_card_is_bounded_to_twenty_lines(self):
        steps = [("click", f"{i},{i}") for i in range(35)]
        lines = policy.plan_prompt(steps).splitlines()
        self.assertEqual(len(lines), 1 + policy.PREVIEW_LINES + 1)
        self.assertEqual(lines[-1], "…and 15 more")

    def test_only_changing_steps_count(self):
        calls = [("screenshot", ""), ("click", "1,1"), ("screenshot", ""),
                 ("type_text", "x")]
        self.assertEqual(policy.mutating_steps(calls, {"agent": {}}),
                         [("click", "1,1"), ("type_text", "x")])

    def test_only_steps_that_would_ask_earn_the_card(self):
        calls = [("click", "1,1"), ("close", "w1"), ("type_text", "x"),
                 ("close", "w2")]
        with mock.patch("wisp.cua_safety.sensitive_surface",
                        return_value=""):
            self.assertEqual(policy.plan_steps(calls, {"agent": {}}),
                             [("close", "w1"), ("close", "w2")])


class Preview(unittest.TestCase):
    def test_below_the_minimum_no_card(self):
        asked = []
        steps, refusal = policy.plan_preview(
            FOUR[:2], {"agent": {}}, lambda p: asked.append(p) or True)
        self.assertEqual((steps, refusal, asked), ([], None, []))

    def test_no_confirm_channel_no_card(self):
        self.assertEqual(policy.plan_preview(FOUR, {"agent": {}}, None),
                         ([], None))

    def test_minimum_zero_turns_it_off(self):
        self.assertEqual(
            policy.plan_preview(FOUR, {"agent": {}}, lambda p: True,
                                minimum=0), ([], None))

    def test_reversible_steps_show_no_card(self):
        asked = []
        with mock.patch("wisp.cua_safety.sensitive_surface",
                        return_value=""):
            steps, refusal = policy.plan_preview(
                FOUR, {"agent": {}}, lambda p: asked.append(p) or True)
        self.assertEqual((steps, refusal, asked), ([], None, []))

    def test_a_no_without_a_run_context_refuses_the_plan(self):
        steps, refusal = policy.plan_preview(GATED, {"agent": {}},
                                             lambda p: False)
        self.assertEqual(len(steps), 3)
        self.assertEqual(refusal, "SKIPPED (plan declined by user)")

    def test_a_no_in_a_run_records_each_call_and_goes_on(self):
        ctx = policy.gate_ctx()
        steps, refusal = policy.plan_preview(GATED, {"agent": {}},
                                             lambda p: False, ctx=ctx)
        self.assertIsNone(refusal)
        self.assertEqual(ctx["declined_calls"], set(GATED))
        self.assertFalse(ctx["hard_declined"])

    def test_a_yes_grants_the_steps_for_the_app(self):
        st = mock.Mock()
        st.focus = {"app": "firefox"}
        st.confirmed = set()
        policy.plan_preview(GATED, {"agent": {}}, lambda p: True, state=st)
        self.assertIn(("task_cancel", "firefox"), st.confirmed)

    def test_an_always_grant_skips_the_card(self):
        st = mock.Mock()
        st.focus = {"app": "x"}
        st.confirmed = {policy.ALWAYS_GRANT}
        asked = []
        steps, refusal = policy.plan_preview(
            GATED, {"agent": {}}, lambda p: asked.append(p) or True,
            state=st)
        self.assertEqual((len(steps), refusal, asked), (3, None, []))


def _state():
    st = mock.Mock()
    st.focus = {"app": "org.example.notes"}
    st.confirmed = set()
    return st


def shot_2000x1000():
    raw = (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR"
           + (2000).to_bytes(4, "big") + (1000).to_bytes(4, "big"))
    return base64.b64encode(raw).decode()


GEMINI = {"name": "p", "model": "google/gemini-3.5-flash-lite",
          "vision": "true", "tools": "true"}


class Loop(unittest.TestCase):
    def run_loop(self, replies, confirm, windows=None, cfg=None,
                 live_window=None, state=None):
        ran = []

        def run(name, arg, cfg_, harness=None):
            if name != "screenshot":                                    
                ran.append((name, arg))
            return "ok"
        wins = iter(windows or [])
        with mock.patch.object(act, "_post", side_effect=replies),\
                mock.patch.object(tools, "run", side_effect=run),\
                mock.patch("wisp.grounding.model_wants_norm1000",
                           return_value=False),\
                mock.patch("wisp.platform.active_window", return_value=(
                    live_window if live_window is not None else {
                        "class": "org.example.notes",
                        "title": "Synthetic notes"})),\
                mock.patch.object(act, "_focus_class",
                                  side_effect=lambda: next(wins, "term")):
            out = act.run_act_loop("do it", cfg or {"agent": {}},
                                   confirm=confirm, state=state)
        return out, ran

    def test_unknown_surface_is_not_authorized_by_the_plan_card(self):
        cards = []
        out, ran = self.run_loop(
            [msg(calls=four_calls()), msg(content="done")],
            lambda p: cards.append(p) or True, live_window={})
        self.assertEqual(len(cards), 4)                                 
        self.assertTrue(cards[0].startswith("run this plan"))
        self.assertTrue(cards[1].startswith("run click"))
        self.assertEqual(ran, FOUR)

    def test_four_reversible_steps_run_without_a_card(self):
        cards = []
        out, ran = self.run_loop(
            [msg(calls=four_calls()), msg(content="all done")],
            lambda p: cards.append(p) or True)
        self.assertEqual(cards, [])
        self.assertEqual(ran, FOUR)
        self.assertTrue(out.startswith("ACTED"), out)

    def test_a_normalising_model_with_a_screenshot_gets_one_card(self):
        cards = []
        with mock.patch("wisp.brain.provider", return_value=GEMINI),\
                mock.patch("wisp.brain.supports_tools", return_value=True),\
                mock.patch.object(tools, "run", return_value="ok") as ran,\
                mock.patch.object(act, "_post", side_effect=[
                    msg(calls=gated_calls()), msg(content="all done")]),\
                mock.patch.object(act, "_focus_class", return_value="term"),\
                mock.patch("wisp.platform.active_window", return_value={
                    "class": "org.example.notes",
                    "title": "Synthetic notes"}):
            act.run_act_loop("do it", {"agent": {}}, state=_state(),
                             confirm=lambda p: cards.append(p) or True,
                             initial_image=shot_2000x1000())
        self.assertEqual(len(cards), 1)
        self.assertEqual(len(cards[0].splitlines()) - 1, 3)
        self.assertEqual([c.args[:2] for c in ran.call_args_list
                          if c.args[0] != "screenshot"], GATED)

    def test_three_gated_steps_make_exactly_one_card(self):
        cards = []
        out, ran = self.run_loop(
            [msg(calls=gated_calls()), msg(content="all done")],
            lambda p: cards.append(p) or True, state=_state())
        self.assertEqual(len(cards), 1)
        self.assertEqual(len(cards[0].splitlines()) - 1, 3)
        self.assertEqual(ran, GATED)

    def test_declined_plan_runs_none_of_it_and_the_run_goes_on(self):
        out, ran = self.run_loop(
            [msg(calls=gated_calls()), msg(content="Left them open."),
             msg(content="Left them open.")], lambda p: False)
        self.assertEqual(ran, [])
        self.assertTrue(out.startswith("ACTED (3 steps)"), out)

    def test_after_a_declined_plan_the_same_tool_with_another_target_runs(self):
                                                                    
        out, ran = self.run_loop(
            [msg(calls=gated_calls()), msg(calls=[call("close", "w9", 9)]),
             msg(content="Closed w9.")],
            lambda p: not p.startswith("run this plan"))
        self.assertEqual(ran, [("close", "w9")])

    def test_a_focus_change_between_steps_stops_with_a_reason(self):
                                                                       
        out, ran = self.run_loop([msg(calls=four_calls())], lambda p: True,
                                 windows=["term", "term", "browser"])
        self.assertTrue(out.startswith("ABORTED (screen changed: focus "
                                       "moved from term to browser before "
                                       "step 2 of 4)"), out)
        self.assertEqual(ran, FOUR[:1])                                 

    def test_focus_change_while_the_card_was_open_stops_before_step_one(self):
        out, ran = self.run_loop([msg(calls=four_calls())], lambda p: True,
                                 windows=["term", "browser"])
        self.assertIn("before step 1 of 4", out)
        self.assertEqual(ran, [])

    def test_one_and_two_step_turns_are_unchanged(self):
        cards = []
        replies = [msg(calls=[call("click", "1,1"), call("key", "enter", 1)]),
                   msg(content="ok")]
        out, ran = self.run_loop(replies, lambda p: cards.append(p) or True,
                                 windows=["a", "b"])
        self.assertEqual(cards, [])
        self.assertEqual(len(ran), 2)
        self.assertTrue(out.startswith("ACTED"), out)

    def test_the_threshold_is_configurable(self):
        cards = []
        cfg = {"agent": {}, "agents": {"act_preview_min": "2"}}
        replies = [msg(calls=[call("close", "a"), call("close", "b", 1)]),
                   msg(content="ok")]
        self.run_loop(replies, lambda p: cards.append(p) or True, cfg=cfg,
                      state=_state())
        self.assertEqual(len(cards), 1)


if __name__ == "__main__":
    unittest.main()
