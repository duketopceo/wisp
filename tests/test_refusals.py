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


class RetryNudge(unittest.TestCase):
    def run_loop(self, replies, results=None, confirm=None, cfg=None):
        sent = []
        replies = iter(replies)

        def post(messages, cfg_):
            sent.append([dict(m) for m in messages])
            return next(replies)

        def run(name, arg, cfg_, harness=None):
            return (results or {}).get(name, "OK")
        steps = []
        with mock.patch.object(act, "_post", side_effect=post),\
                mock.patch.object(tools, "run", side_effect=run),\
                mock.patch("wisp.grounding.model_wants_norm1000",
                           return_value=False):
            out = act.run_act_loop("do it", cfg or {"agent": {}},
                                   confirm=confirm, steps_out=steps)
        return out, sent, steps

    @staticmethod
    def nudges(sent):
        last = sent[-1] if sent else []
        return [m for m in last if m.get("role") == "user"
                and str(m.get("content", "")).startswith("Do not stop or offer")]

    @staticmethod
    def tool_texts(sent):
        return [m["content"] for m in (sent[-1] if sent else [])
                if m.get("role") == "tool"]

    def test_a_blocked_step_is_nudged_once_then_the_turn_ends(self):
        out, sent, _ = self.run_loop(
            [_msg(calls=[_call("launch", "kdenlive")]),
             _msg(content="I couldn't open it."),
             _msg(content="I couldn't open it.")],
            results={"launch": "ERROR (no app named kdenlive)"})
        self.assertEqual(len(sent), 3)
        self.assertEqual(len(self.nudges(sent)), 1)
        self.assertIn("try another way", self.tool_texts(sent)[0])

    def test_a_nudged_model_can_reach_the_goal_another_way(self):
        out, sent, steps = self.run_loop(
            [_msg(calls=[_call("launch", "kdenlive")]),
             _msg(content="I am unable to launch kdenlive."),
             _msg(calls=[_call("key", "super+space", 1)]),
             _msg(content="Opened the app launcher.")],
            results={"launch": "ERROR (no app named kdenlive)",
                     "key": "KEY super+space"})
        self.assertEqual([s["tool"] for s in steps], ["launch", "key"])
        self.assertTrue(out.startswith("ACTED"), out)

    def test_a_refusal_before_anything_landed_is_nudged(self):
        out, sent, _ = self.run_loop(
            [_msg(content="I can't launch robinhood.com. Would you like me "
                          "to open a browser?"),
             _msg(calls=[_call("launch", "robinhood.com")]),
             _msg(content="Opened robinhood.com.")],
            results={"launch": "LAUNCHED robinhood.com"})
        self.assertEqual(len(sent), 3)
        self.assertTrue(out.startswith("ACTED"), out)

    def test_a_closing_offer_after_a_landed_step_is_left_alone(self):
        out, sent, _ = self.run_loop(
            [_msg(calls=[_call("shell", "mkdir ~/x")]),
             _msg(content="Created the folder. Want me to open it?")],
            results={"shell": "SHELL rc=0"})
        self.assertEqual(len(sent), 2)
        self.assertEqual(self.nudges(sent), [])

    def test_ask_user_is_never_nudged(self):
        out, sent, _ = self.run_loop(
            [_msg(content="ASK_USER: which of the two notes files?")])
        self.assertEqual(len(sent), 1)

    def test_a_declined_step_counts_as_blocked(self):
        cfg = {"agent": {"allow_shell": "true"}}
        out, sent, _ = self.run_loop(
            [_msg(calls=[_call("shell", "xdg-open x")]),
             _msg(content="The command was declined."),
             _msg(content="The command was declined.")],
            confirm=lambda p, **k: False, cfg=cfg)
        self.assertEqual(len(sent), 3)
        self.assertIn("declined by user", self.tool_texts(sent)[0])
        self.assertIn("try another way", self.tool_texts(sent)[0])

    def test_a_hard_stop_no_is_never_nudged(self):
        out, sent, steps = self.run_loop(
            [_msg(calls=[_call("post_send", "hello team")]),
             _msg(content="I did not send it.")],
            confirm=lambda p, **k: False)
        self.assertEqual(len(sent), 2)
        self.assertEqual(self.nudges(sent), [])
        self.assertIn("hard stop", self.tool_texts(sent)[0])
                                                     
        self.assertNotIn("hard stop", steps[0]["result"])

    def test_a_reroute_after_a_hard_stop_no_reads_as_the_same_hard_stop(self):
        out, sent, steps = self.run_loop(
            [_msg(calls=[_call("post_send", "hello team")]),
             _msg(calls=[_call("type_text", "hello team", 1),
                         _call("key", "enter", 2)]),
             _msg(content="I did not send it.")],
            confirm=lambda p, **k: False)
        self.assertEqual([s["tool"] for s in steps],
                         ["post_send", "type_text", "key"])
        for s in steps:
            self.assertIn("declined by user", s["result"])
        for text in self.tool_texts(sent):
            self.assertIn("hard stop", text)
        self.assertEqual(self.nudges(sent), [])

    def test_the_kill_switch_is_never_nudged(self):
        out, sent, _ = self.run_loop(
            [_msg(calls=[_call("click", "500,300")]),
             _msg(content="Input is paused.")],
            results={"click": "REFUSED (cua kill switch is on)"})
        self.assertEqual(len(sent), 2)

    def test_the_kill_switch_holds_for_a_normalising_model(self):
        sent, ran = [], []
        replies = iter([_msg(calls=[_call("click", "500,500")]),
                        _msg(content="Input is paused.")])

        def post(messages, cfg_):
            sent.append(list(messages))
            return next(replies)

        def run(name, arg, cfg_, harness=None):
            ran.append((name, arg))
            return "REFUSED (cua kill switch is on)"
        with mock.patch("wisp.brain.provider", return_value=GEMINI),\
                mock.patch("wisp.brain.supports_tools", return_value=True),\
                mock.patch.object(act, "_post", side_effect=post),\
                mock.patch.object(tools, "run", side_effect=run),\
                mock.patch("wisp.platform.active_window", return_value={
                    "class": "kate", "title": "Doc"}):
            act.run_act_loop("do it", {"agent": {}},
                             initial_image=shot_2000x1000())
        self.assertEqual(ran, [("click", "1000,500")])
        self.assertEqual(len(sent), 2)
        self.assertIn("hard stop", sent[1][-1]["content"])

    def test_the_helper_directly(self):
        blocked = [{"tool": "launch", "result": "SKIPPED (x)"}]
        landed = [{"tool": "launch", "result": "LAUNCHED x"}]
        looked = [{"tool": "screenshot", "result": "SHOT 1"}]
        self.assertIsNotNone(act._retry_nudge("ok", blocked))
        self.assertIsNone(act._retry_nudge("Done. Want me to open it?",
                                           landed))
        self.assertIsNotNone(act._retry_nudge("Would you like me to open it?",
                                              looked))
        self.assertIsNone(act._retry_nudge("It is 4pm.", looked))
                                               
        for r in ("HANDED_OFF (x done by the user)", "DRYRUN (shell x)"):
            self.assertIsNone(act._retry_nudge(
                "ok", [{"tool": "click", "result": r}]))


class Prompts(unittest.TestCase):
    def test_act_system_states_the_policy(self):
        s = act.SYSTEM
        self.assertNotIn("do not retry it", s)
        for part in ("Never offer", "reach the same goal another way",
                     "a no is final", "spending money"):
            self.assertIn(part, s)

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
