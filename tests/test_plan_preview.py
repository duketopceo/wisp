import base64
import json
import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")
from wisp import policy              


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


if __name__ == "__main__":
    unittest.main()
