import base64
import json
import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")
from wisp import act, memory, platform, policy, skills, stage_route, tools              

_PATCHES = []


def setUpModule():
                                                                           
                                          
    for p in (mock.patch.object(act, "_write_pack"),
              mock.patch.object(platform, "active_window", return_value={
                  "class": "firefox", "title": "Ordinary page"})):
        p.start()
        _PATCHES.append(p)


def tearDownModule():
    for p in reversed(_PATCHES):
        p.stop()


def _call(name, arg="", i=0):
    return {"id": f"c{i}_{name}", "type": "function",
            "function": {"name": name, "arguments": json.dumps({"arg": arg})}}


def _msg(content=None, calls=None):
    m = {"role": "assistant", "content": content}
    if calls:
        m["tool_calls"] = calls
    return m


def _state(confirmed=()):
    st = mock.Mock()
    st.focus = {"app": "firefox"}
    st.confirmed = set(confirmed)
    return st


class HardStop(unittest.TestCase):
    def test_each_category(self):
        cases = {
            ("post_send", "hello"): "send",
            ("click", "Buy now button"): "money",
            ("click", "Place order"): "money",
            ("fill", "checkout 4111"): "money",
            ("click", "Send"): "send",
            ("click", "Post button"): "send",
            ("click", "Delete button"): "irreversible",
            ("click", "Empty trash"): "irreversible",
            ("shell", "rm ~/notes.txt"): "irreversible",
            ("shell", "git push origin main"): "irreversible",
            ("shell", "echo hi > ~/notes.txt"): "irreversible",
            ("shell", "cat ~/.ssh/id_ed25519"): "credentials",
            ("shell", "sed -i s/a/b/ ~/notes.txt"): "irreversible",
            ("shell", "find ~/old -delete"): "irreversible",
            ("shell", "sudo pacman -Syu"): "irreversible",
            ("shell", "curl --data x=1 https://example.com"): "irreversible",
            ("shell", "rsync -a ~/x host:"): "irreversible",
            ("memory", "user|remove|old fact"): "irreversible",
            ("skill_manage", "delete|weather"): "irreversible",
            ("mcp_call", "gmail send_email {}"): "send",
            ("mcp_call", "drive delete_file {}"): "irreversible",
            ("mcp_call", "shop checkout {}"): "money",
            ("mcp_call", "github oauth_login {}"): "credentials",
            ("click", "verify you are human checkbox"): "always_human",
        }
        for (name, arg), want in cases.items():
            with self.subTest(name=name, arg=arg):
                self.assertEqual(policy.hard_stop(name, arg), want)

    def test_ordinary_calls_are_not_hard_stops(self):
        for name, arg in (("launch", "kdenlive"), ("tab", "stripe"),
                          ("scroll", "down"), ("click", "500,300@logical"),
                          ("click", "Save button"), ("type_text", "hello"),
                          ("shell", "ls ~"), ("shell", "mkdir ~/x"),
                          ("shell", "xdg-open https://example.com"),
                          ("close", "w1"), ("task_cancel", "t1"),
                          ("memory", "user|add|likes tea"),
                          ("mcp_call", "github list_issues {}")):
            with self.subTest(name=name, arg=arg):
                self.assertIsNone(policy.hard_stop(name, arg))

    def test_a_fill_value_is_typed_text_not_a_target(self):
                                                                       
                               
        self.assertIsNone(policy.hard_stop("fill", "search buy milk"))


class Tiers(unittest.TestCase):
    def test_shell_lines_by_classification(self):
        self.assertEqual(policy.tier_of("shell", "ls ~"), "T0")
        self.assertEqual(policy.tier_of("shell", "mkdir ~/x"), "T1")
        self.assertEqual(policy.tier_of("shell", "rm ~/x"), "T2")

    def test_a_hard_stop_word_promotes_a_click(self):
        self.assertEqual(policy.tier_of("click", "Save button"), "T1")
        self.assertEqual(policy.tier_of("click", "Buy now button"), "T2")
        self.assertEqual(policy.tier_of("click", "500,300"), "T1")

    def test_safe_lines_skip_the_shell_switch_others_do_not(self):
        self.assertIsNone(policy.preempted("shell", "ls ~", {"agent": {}}))
        self.assertIn("shell disabled",
                      policy.preempted("shell", "cat ~/.ssh/id_ed25519",
                                       {"agent": {}}))


class GrantsNeverCoverAHardStop(unittest.TestCase):
    def _ask(self, answer=True):
        asked = []

        def confirm(prompt, kind="confirm", always=False):
            asked.append(prompt)
            return answer
        return confirm, asked

    def test_an_app_grant_or_the_wildcard_still_shows_a_card(self):
        for grant in (("post_send", "firefox"), policy.ALWAYS_GRANT):
            with self.subTest(grant=grant):
                confirm, asked = self._ask()
                st = _state([grant])
                self.assertIsNone(policy.gate("post_send", "hi", {"agent": {}},
                                              confirm, state=st))
                self.assertEqual(len(asked), 1)

    def test_the_wildcard_still_covers_an_ordinary_t2_step(self):
        confirm, asked = self._ask()
        st = _state([policy.ALWAYS_GRANT])
        self.assertIsNone(policy.gate("close", "w1", {"agent": {}}, confirm,
                                      state=st))
        self.assertEqual(asked, [])

    def test_a_hard_stop_is_never_batched_into_another_card(self):
        confirm, asked = self._ask()
        ctx = policy.gate_ctx()
        policy.gate("close", "w1", {"agent": {}}, confirm, state=_state(),
                    batch=[("post_send", "hi"), ("close", "w2")], ctx=ctx)
        self.assertEqual(len(asked), 1)
        self.assertNotIn("post_send", asked[0])

    def test_a_hard_stop_no_locks_input_for_the_run(self):
        ctx = policy.gate_ctx()
        confirm, asked = self._ask(answer=False)
        out = policy.gate("post_send", "hi", {"agent": {}}, confirm,
                          state=_state(), ctx=ctx)
        self.assertIn("declined by user", out)
        self.assertTrue(ctx["hard_declined"])
                                                                
        for name, arg in (("type_text", "hi"), ("key", "enter"),
                          ("click", "500,300")):
            with self.subTest(name=name):
                n = len(asked)
                policy.gate(name, arg, {"agent": {}}, confirm,
                            state=_state(), ctx=ctx)
                self.assertEqual(len(asked), n + 1)
                                        
        self.assertIsNone(policy.gate("launch", "firefox", {"agent": {}},
                                      confirm, state=_state(), ctx=ctx))

    def test_no_grant_covers_an_input_step_after_a_hard_stop_no(self):
        for grant in (("type_text", "firefox"), policy.ALWAYS_GRANT):
            with self.subTest(grant=grant):
                ctx = policy.gate_ctx()
                ctx["hard_declined"] = True
                confirm, asked = self._ask(answer=False)
                out = policy.gate("type_text", "hi", {"agent": {}}, confirm,
                                  state=_state([grant]), ctx=ctx)
                self.assertIn("declined by user", out)
                self.assertEqual(len(asked), 1)

    def test_a_yes_to_a_hard_stop_grants_nothing_for_later(self):
        st = _state()
        confirm, _ = self._ask(answer=True)
        policy.gate("post_send", "hi", {"agent": {}}, confirm, state=st,
                    ctx=policy.gate_ctx())
        self.assertEqual(st.confirmed, set())

    def test_a_declined_plan_call_is_not_run_by_an_earlier_grant(self):
        ctx = policy.gate_ctx()
        ctx["declined_calls"].add(("close", "w1"))
        st = _state([policy.ALWAYS_GRANT])
        out = policy.gate("close", "w1", {"agent": {}}, lambda p, **k: True,
                          state=st, ctx=ctx)
        self.assertIn("declined by user", out)
                                                               
        self.assertIsNone(policy.gate("close", "w2", {"agent": {}},
                                      lambda p, **k: True, state=st, ctx=ctx))

    def test_a_plan_with_a_hard_stop_asks_despite_the_wildcard(self):
        st = _state([policy.ALWAYS_GRANT])
        ctx = policy.gate_ctx()
        asked = []
        steps, refusal = policy.plan_preview(
            [("close", "w1"), ("close", "w2"), ("post_send", "hi")],
            {"agent": {}}, lambda p, **k: asked.append(p) or False,
            state=st, ctx=ctx)
        self.assertEqual(len(asked), 1)
        self.assertIsNone(refusal)
        self.assertTrue(ctx["hard_declined"])

    def test_a_declined_handoff_locks_input(self):
        ctx = policy.gate_ctx()
        out = policy.gate("mcp_call", "github oauth_login {}", {"agent": {}},
                          lambda p, **k: False, state=_state(), ctx=ctx)
        self.assertFalse(out.startswith("HANDED_OFF"), out)
        self.assertTrue(ctx["hard_declined"])

    def test_an_ordinary_no_does_not_lock_input(self):
        ctx = policy.gate_ctx()
        confirm, _ = self._ask(answer=False)
        policy.gate("close", "w1", {"agent": {}}, confirm, state=_state(),
                    ctx=ctx)
        self.assertFalse(ctx["hard_declined"])
        self.assertIsNone(policy.gate("type_text", "hi", {"agent": {}},
                                      confirm, state=_state(), ctx=ctx))


def shot_2000x1000():
    raw = (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR"
           + (2000).to_bytes(4, "big") + (1000).to_bytes(4, "big"))
    return base64.b64encode(raw).decode()


GEMINI = {"name": "p", "model": "google/gemini-3.5-flash-lite",
          "vision": "true", "tools": "true"}


class Prompts(unittest.TestCase):

    def test_the_skills_block_says_skills_are_shortcuts(self):
        with mock.patch.object(skills, "index_text", return_value="- w: x"):
            block = memory.context_block("")
        self.assertIn("[skills]\n" + skills.SKILLS_NOTE, block)


class LiveQuestionsLeaveTheAnswerLane(unittest.TestCase):
    OR = {"brain": {"default": "openrouter:some/model"},
          "providers": {}}

    def test_without_search_a_live_question_goes_to_act(self):
        cfg = {"web": {"search": "false"}}
        self.assertIsNone(stage_route.fast_route("What's the weather like?",
                                                 {}, cfg))

    def test_a_plain_question_stays_on_the_fast_answer_path(self):
        cfg = {"web": {"search": "false"}}
        self.assertIsNotNone(stage_route.fast_route(
            "What is the capital of France?", {}, cfg))

    def test_with_openrouter_search_a_live_question_stays_fast(self):
        with mock.patch("wisp.livequery.web_request",
                        return_value={"max_results": 3}):
            self.assertIsNotNone(stage_route.fast_route(
                "What's the weather like?", {}, {}))


if __name__ == "__main__":
    unittest.main()
