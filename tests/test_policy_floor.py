#!/usr/bin/env python3
"""Name floor (U7, R10, KTD5): a risky element, dialog or grounding-target
name forces a confirm whatever the tier says. The floor only adds asks."""
import json
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import platform, policy  # noqa: E402

FIX = json.loads((pathlib.Path(__file__).parent / "fixtures"
                  / "risky_names.json").read_text(encoding="utf-8"))


def setUpModule():
    global _P
    _P = mock.patch.object(platform, "active_window", return_value={
        "class": "firefox", "title": "Ordinary page"})
    _P.start()


def tearDownModule():
    _P.stop()


class Confirm:
    def __init__(self, answer=True):
        self.answer, self.prompts = answer, []
        self.last, self.rich = "", True

    def __call__(self, prompt, kind="confirm", always=False):
        self.prompts.append(prompt)
        self.last = "yes" if self.answer else "no"
        return self.answer


def _ctx(rows=None, target_desc=""):
    ctx = policy.gate_ctx()
    ctx["element"] = rows or {}
    if target_desc:
        ctx["target_desc"] = target_desc
    return ctx


def _asks(arg, ctx, name="click"):
    c = Confirm(True)
    out = policy.gate(name, arg, {}, c, ctx=ctx)
    return bool(c.prompts), out


class Fixture(unittest.TestCase):
    def test_risky_names_ask(self):
        for case in FIX["risky"]:
            with self.subTest(**case):
                self.assertTrue(policy.floor_risky(case["text"]))
                asked, _ = _asks("#1", _ctx({"#1": {"name": case["text"]}}))
                self.assertTrue(asked)

    def test_safe_names_do_not_trip(self):
        for case in FIX["safe"]:
            with self.subTest(**case):
                self.assertFalse(policy.floor_risky(case["text"]))
                asked, _ = _asks("#1", _ctx({"#1": {"name": case["text"]}}))
                self.assertFalse(asked)


class Floor(unittest.TestCase):
    def test_delete_selected_asks_ae3(self):
        asked, out = _asks("#4", _ctx({"#4": {"name": "Delete selected"}}))
        self.assertTrue(asked)
        self.assertIsNone(out)  # yes -> runs

    def test_close_in_delete_dialog_asks(self):
        asked, _ = _asks("#2", _ctx({"#2": {
            "name": "Close", "dialog_title": "Delete account?"}}))
        self.assertTrue(asked)

    def test_cancel_in_plain_dialog_runs(self):
        asked, _ = _asks("#2", _ctx({"#2": {
            "name": "Cancel", "dialog_title": "Preferences"}}))
        self.assertFalse(asked)

    def test_unnamed_in_risky_dialog_asks(self):
        asked, _ = _asks("#3", _ctx({"#3": {
            "name": "", "dialog_title": "Delete account?"}}))
        self.assertTrue(asked)

    def test_unnamed_in_plain_dialog_runs(self):
        asked, _ = _asks("#3", _ctx({"#3": {
            "name": "", "dialog_title": "Preferences"}}))
        self.assertFalse(asked)

    def test_enviar_asks(self):
        asked, _ = _asks("#1", _ctx({"#1": {"name": "Enviar"}}))
        self.assertTrue(asked)

    def test_coordinate_click_grounded_send_asks(self):
        asked, _ = _asks("100,200", _ctx(target_desc="Send button"))
        self.assertTrue(asked)

    def test_coordinate_click_plain_runs(self):
        asked, _ = _asks("100,200", _ctx(target_desc="Search field"))
        self.assertFalse(asked)

    def test_v3_element_args_reach_the_floor(self):
        """The v3 loop's own element args (from _sig_tool) must ask on a
        risky row, bare N included (review P0)."""
        from wisp import commands
        from wisp.actloop import turn
        rows = [{"n": 3, "name": "Delete account",
                 "rect": (600, 460, 80, 40)}]
        for line in ("press #3", "focus #3", 'type #3 "x"'):
            cmd = next(i for i in commands.LineParser().finish(line)
                       if isinstance(i, commands.Command))
            name, arg = turn._sig_tool(cmd)
            asked, _ = _asks(arg, _ctx(rows), name=name)
            self.assertTrue(asked, (line, name, arg))
        for name in ("press_el", "focus_el"):
            asked, _ = _asks("3", _ctx(rows), name=name)
            self.assertTrue(asked, name)

    def test_pixel_click_on_a_shown_risky_row_asks(self):
        rows = [{"n": 1, "name": "Main window", "rect": (0, 0, 1920, 1080)},
                {"n": 2, "name": "Send", "rect": (600, 460, 80, 40)}]
        with mock.patch.object(policy, "_to_logical", return_value=None):
            asked, _ = _asks("640,480", _ctx(rows))
        self.assertTrue(asked)
        # screenshot px at half scale land on the logical row
        with mock.patch.object(policy, "_to_logical",
                               return_value=(640, 480)):
            asked, _ = _asks("320,240", _ctx(rows))
        self.assertTrue(asked)
        with mock.patch.object(policy, "_to_logical", return_value=None):
            asked, _ = _asks("100,100", _ctx(rows))
        self.assertFalse(asked)

    def test_search_field_runs(self):
        asked, _ = _asks("#5", _ctx({"#5": {"name": "Search",
                                            "role": "entry"}}))
        self.assertFalse(asked)

    def test_no_ctx_element_is_unchanged(self):
        asked, _ = _asks("#5", policy.gate_ctx())
        self.assertFalse(asked)

    def test_decline_blocks(self):
        c = Confirm(False)
        out = policy.gate("click", "#4", {}, c,
                          ctx=_ctx({"#4": {"name": "Delete selected"}}))
        self.assertTrue(str(out).startswith("SKIPPED"))

    def test_grant_does_not_cover_floor(self):
        st = mock.Mock(confirmed={policy.ALWAYS_GRANT}, focus={})
        c = Confirm(True)
        policy.gate("click", "#4", {}, c, state=st,
                    ctx=_ctx({"#4": {"name": "Delete selected"}}))
        self.assertTrue(c.prompts)


class Resolver(unittest.TestCase):
    def test_lookup_shapes(self):
        from wisp.elements import ElementRow, ElementTable
        row = ElementRow(n=4, role="push button", name="Pay", value="",
                         rect=(0, 0, 1, 1), path=(), enabled=True,
                         editable=False, showing=True, actions=(), pid=1,
                         start_time=None)
        for src in ({"#4": row}, {4: {"name": "Pay"}}, [row],
                    ElementTable(frame_seq=1, rows=[row]),
                    lambda ref: {"name": "Pay"}):
            with self.subTest(src=type(src).__name__):
                got = policy.resolve_element("#4", src)
                self.assertEqual(got["name"], "Pay")
                self.assertIn("dialog_title", got)
        self.assertIsNone(policy.resolve_element("#9", {}))


class NeverRelaxes(unittest.TestCase):
    def test_hard_stop_still_asks_with_safe_element(self):
        c = Confirm(True)
        policy.gate("click", "Delete", {}, c,
                    ctx=_ctx({"#1": {"name": "Search"}}))
        self.assertTrue(c.prompts)

    def test_floor_never_turns_hard_stop_into_run(self):
        # element resolves to a safe name, but the arg is itself a hard stop
        self.assertEqual(policy.hard_stop("click", "delete"), "irreversible")
        c = Confirm(False)
        out = policy.gate("click", "delete", {}, c,
                          ctx=_ctx({"delete": {"name": "Cancel"}}))
        self.assertTrue(str(out).startswith("SKIPPED"))

    def test_t3_stays_handoff(self):
        c = Confirm(True)
        out = policy.gate("mcp_call", "stripe checkout {}", {}, c,
                          ctx=_ctx())
        self.assertTrue(str(out).startswith("HANDED_OFF"))


if __name__ == "__main__":
    unittest.main()
