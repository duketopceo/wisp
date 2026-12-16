"""U13 instant command grammar: anchored full-utterance matches run with no
model call, through the same policy gate and tool path as a model action."""
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import instant, stage_execute, stage_route  # noqa: E402

APPS = {"firefox": {"launch": "firefox"}}
BROWSER = "firefox"
TERMINAL = "foot"


def m(text, focus=BROWSER, apps=APPS):
    return instant.match(text, apps, focus)


class Grammar(unittest.TestCase):
    def setUp(self):
        instant.forget()
        self.addCleanup(instant.forget)

    def test_ae6_scroll_down_matches(self):
        a = m("scroll down")
        self.assertEqual((a.tool, a.arg), ("scroll", "down"))

    def test_ae6_compound_goes_to_the_model(self):
        self.assertIsNone(m("scroll down, next tab"))
        self.assertIsNone(m("scroll down and next tab"))
        self.assertIsNone(m("scroll down then next tab"))
        self.assertIsNone(m("open settings and turn on dark mode"))

    def test_scroll_counts(self):
        self.assertEqual(m("scroll up 3").arg, f"up {3 * instant.NOTCH_PX}")
        self.assertEqual(m("scroll down five times").arg,
                         f"down {5 * instant.NOTCH_PX}")
        self.assertIsNone(m("scroll down 0"))
        self.assertIsNone(m("scroll down 9999"))

    def test_leftover_words_go_to_the_model(self):
        for t in ("scroll down to the bottom", "scroll down a lot",
                  "zoom in on the chart", "reload the spreadsheet",
                  "page down twice and stop", "scroll"):
            with self.subTest(t=t):
                self.assertIsNone(m(t))

    def test_page_keys(self):
        self.assertEqual((m("page down").tool, m("page down").arg),
                         ("key", "pagedown"))
        self.assertEqual(m("Page up.").arg, "pageup")

    def test_zoom_matches_in_any_window(self):
        self.assertEqual(m("zoom in", TERMINAL).arg, "ctrl+equal")
        self.assertEqual(m("zoom out").arg, "ctrl+minus")

    def test_browser_commands(self):
        cases = {"next tab": "ctrl+pagedown", "previous tab": "ctrl+pageup",
                 "back": "alt+left", "go back": "alt+left",
                 "forward": "alt+right", "reload": "ctrl+r",
                 "refresh the page": "ctrl+r", "new tab": "ctrl+t",
                 "open a new tab": "ctrl+t"}
        for t, arg in cases.items():
            with self.subTest(t=t):
                self.assertEqual(m(t).arg, arg)
                self.assertIsNone(m(t, TERMINAL))     # not a browser
                self.assertIsNone(m(t, ""))

    def test_filler_is_normalized(self):
        for t in ("please scroll down", "uh can you scroll down please",
                  "Wisp, could you scroll down?", "um, scroll down for me"):
            with self.subTest(t=t):
                self.assertEqual(m(t).arg, "down")

    def test_open_url_and_app(self):
        a = m("open github.com")
        self.assertEqual((a.tool, a.arg), ("launch", "github.com"))
        self.assertEqual(m("open the firefox app").arg, "firefox")
        self.assertIsNone(m("open discord"))        # not in the catalog
        self.assertIsNone(m("open github.com and sign in"))
        self.assertIsNone(m("open the settings page"))

    def test_press_chord(self):
        self.assertEqual(m("press control shift t").arg, "ctrl+shift+t")
        self.assertEqual(m("press ctrl+l").arg, "ctrl+l")
        self.assertEqual(m("hit escape").arg, "esc")
        self.assertIsNone(m("press the big red button"))
        self.assertIsNone(m("press ctrl shift"))
        self.assertIsNone(m("press ctrl+l then type hello"))

    def test_again_repeats_the_last_instant_action(self):
        self.assertIsNone(m("again"))               # nothing to repeat
        instant.remember(m("scroll down 2"))
        a = m("again")
        self.assertEqual((a.tool, a.arg),
                         ("scroll", f"down {2 * instant.NOTCH_PX}"))
        self.assertEqual(m("do it again").arg, a.arg)

    def test_again_keeps_the_browser_requirement(self):
        instant.remember(m("next tab"))
        self.assertIsNotNone(m("again", BROWSER))
        self.assertIsNone(m("again", TERMINAL))

    def test_empty_and_filler_only(self):
        for t in ("", "   ", "please", "uh um"):
            self.assertIsNone(m(t))


class FastRouteWiring(unittest.TestCase):
    def setUp(self):
        instant.forget()
        self.addCleanup(instant.forget)

    def fast(self, text, cfg=None, focus=BROWSER):
        with mock.patch.object(
                instant, "_focus_class", side_effect=lambda f: focus):
            return stage_route.fast_route(text, APPS, cfg or {})

    def test_match_returns_tool_route_without_a_model(self):
        with mock.patch("wisp.brain.chat", side_effect=AssertionError), \
                mock.patch("wisp.brain.chat_stream",
                           side_effect=AssertionError):
            answers, rule = self.fast("scroll down")
        self.assertEqual(rule, "instant_scroll")
        self.assertEqual(answers["route"]["choice"], "tool")
        self.assertEqual(answers["tool"]["choice"], "scroll")
        self.assertEqual(answers["instant"]["arg"], "down")

    def test_compound_is_none(self):
        self.assertIsNone(self.fast("scroll down, next tab"))

    def test_disabled_fast_path_matches_nothing(self):
        cfg = {"brain": {"fast_path": "false"}}
        for t in ("scroll down", "zoom in", "again", "open github.com"):
            self.assertIsNone(self.fast(t, cfg), t)

    def test_catalog_launch_keeps_its_lane(self):
        self.assertEqual(self.fast("open firefox")[1], "bare_launch")

    def test_next_tab_outside_browser_goes_to_the_model(self):
        self.assertIsNone(self.fast("next tab", focus=TERMINAL))


class Dispatch(unittest.TestCase):
    """The match runs through policy.gate then tools.run, never around."""

    def setUp(self):
        instant.forget()
        self.addCleanup(instant.forget)
        self.answers, _ = stage_route._instant_route("zoom in", APPS)

    def run_it(self, gate_result):
        with mock.patch("wisp.policy.gate",
                        return_value=gate_result) as gate, \
                mock.patch("wisp.tools.run", return_value="KEY") as run:
            out = stage_execute.execute(
                self.answers, {}, {}, detail="ctrl+equal", state=None,
                confirm=None)
        return out, gate, run

    def test_allowed_action_is_gated_then_run(self):
        out, gate, run = self.run_it(None)
        self.assertEqual(out, "KEY")
        self.assertEqual(gate.call_args.args[:2], ("key", "ctrl+equal"))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[:2], ("key", "ctrl+equal"))
        self.assertEqual(instant.last().arg, "ctrl+equal")

    def test_gate_refusal_blocks_the_tool_and_is_the_result(self):
        refusal = "SKIPPED (key needs user confirmation)"
        out, gate, run = self.run_it(refusal)
        self.assertEqual(out, refusal)
        run.assert_not_called()
        self.assertIsNone(instant.last())           # nothing to repeat

    def test_failed_run_is_not_remembered(self):
        with mock.patch("wisp.policy.gate", return_value=None), \
                mock.patch("wisp.tools.run", return_value="SKIP (x)"):
            stage_execute.execute(self.answers, {}, {}, detail="x",
                                  state=None, confirm=None)
        self.assertIsNone(instant.last())

    def test_unknown_tool_name_fails_closed(self):
        self.answers["instant"]["tool"] = "rm_everything"
        with mock.patch("wisp.policy.gate") as gate, \
                mock.patch("wisp.tools.run") as run:
            out = stage_execute.execute(self.answers, {}, {}, detail="",
                                        state=None, confirm=None)
        self.assertTrue(out.startswith("SKIP"))
        gate.assert_not_called()
        run.assert_not_called()

    def test_real_gate_still_asks_before_a_chord_runs(self):
        """No gate mock: always_ask autonomy with no confirm channel must
        stop the key press, so the instant path cannot skip the policy."""
        cfg = {"agent": {"autonomy": "always_ask"}}
        answers, _ = stage_route._instant_route("zoom in", None)
        with mock.patch("wisp.tools.run") as run:
            out = stage_execute.execute(answers, cfg, {}, detail="x",
                                        state=None, confirm=None)
        run.assert_not_called()
        self.assertTrue(out.startswith("SKIPPED"), out)
        self.assertIsNone(instant.last())


if __name__ == "__main__":
    unittest.main()
