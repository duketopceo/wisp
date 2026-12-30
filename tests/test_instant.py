import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import instant, stage_execute, stage_route              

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

    def test_partial_ending_in_joining_word_does_not_match_early(self):
        for t in ("scroll down and", "press ctrl+t and", "scroll down then",
                  "scroll down to", "zoom in with", "open firefox or",
                  "press ctrl+t but", "scroll down also", "next tab plus"):
            with self.subTest(t=t):
                self.assertIsNone(m(t))
        self.assertEqual(m("press control plus").arg, "ctrl+equal")
        self.assertEqual(m("press ctrl+plus").arg, "ctrl+equal")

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
                self.assertIsNone(m(t, TERMINAL))                    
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
        self.assertIsNone(m("open discord"))                            
        self.assertIsNone(m("open github.com and sign in"))
        self.assertIsNone(m("open the settings page"))

    def test_press_allowlisted_chords(self):
        cases = {"press page down": "pagedown", "press up": "up",
                 "hit home": "home", "press end": "end",
                 "press tab": "tab", "press shift tab": "shift+tab",
                 "press space": "space", "press f11": "f11",
                 "press control plus": "ctrl+equal",
                 "press ctrl+plus": "ctrl+equal",
                 "press control minus": "ctrl+minus",
                 "press ctrl 0": "ctrl+0"}
        for t, arg in cases.items():
            with self.subTest(t=t):
                a = m(t, TERMINAL)
                self.assertEqual((a.tool, a.arg), ("key", arg))

    def test_press_browser_chords_need_a_browser(self):
        for t, arg in {"press control t": "ctrl+t",
                       "press ctrl tab": "ctrl+tab",
                       "press control shift tab": "ctrl+shift+tab",
                       "press ctrl page down": "ctrl+pagedown",
                       "press alt left": "alt+left", "press f5": "f5",
                       "press ctrl+r": "ctrl+r"}.items():
            with self.subTest(t=t):
                self.assertEqual(m(t).arg, arg)
                self.assertIsNone(m(t, TERMINAL))

    def test_press_destructive_or_unknown_chords_go_to_the_model(self):
        for t in ("press enter", "hit return", "press delete",
                  "press backspace", "hit escape", "press ctrl+w",
                  "press control q", "press alt f4", "press super",
                  "press super d", "press control shift delete",
                  "press ctrl+l", "press control shift t",
                  "press the big red button", "press ctrl shift",
                  "press ctrl+l then type hello"):
            with self.subTest(t=t):
                self.assertIsNone(m(t))

    def test_again_repeats_the_last_instant_action(self):
        self.assertIsNone(m("again"))                                  
        instant.remember(m("scroll down 2"), BROWSER)
        a = m("again")
        self.assertEqual((a.tool, a.arg),
                         ("scroll", f"down {2 * instant.NOTCH_PX}"))
        self.assertEqual(m("do it again").arg, a.arg)

    def test_open_url_rules(self):
        for t in ("open notes.txt", "open readme.md", "open report.pdf",
                  "open run.sh", "open main.py", "open index.html",
                  "open data.json", "open sheet.csv", "open a.png",
                  "open pic.jpg", "open foo.xyz"):
            with self.subTest(t=t):
                self.assertIsNone(m(t))
        self.assertEqual(m("open www.example.xyz").arg, "www.example.xyz")
        self.assertEqual(m("open https://example.xyz/a").arg,
                         "https://example.xyz/a")
        for host in ("a.com", "a.org", "a.io", "a.dev", "a.co.uk"):
            self.assertIsNotNone(m("open " + host), host)

    def test_open_url_keeps_path_case(self):
        a = m("Open https://GitHub.com/Duke/Repo-Name/Blob/Main")
        self.assertEqual(a.arg, "https://GitHub.com/Duke/Repo-Name/Blob/Main")
        self.assertEqual(m("open Example.com/Some/Path").arg,
                         "Example.com/Some/Path")

    def test_last_tab_is_not_previous_tab(self):
        self.assertIsNone(m("last tab"))
        self.assertIsNone(m("go to the last tab"))
        self.assertEqual(m("previous tab").arg, "ctrl+pageup")

    def test_again_after_press_or_open_is_none(self):
        for t in ("press page down", "press control t", "open github.com",
                  "new tab", "back", "reload"):
            with self.subTest(t=t):
                instant.remember(m(t), BROWSER)
                self.assertIsNone(instant.last())
                self.assertIsNone(m("again"))

    def test_again_expires_after_the_ttl(self):
        now = [1000.0]
        with mock.patch.object(instant, "_clock", lambda: now[0]):
            instant.remember(m("scroll down"), BROWSER)
            now[0] += instant.AGAIN_TTL - 1
            self.assertIsNotNone(m("again"))
            now[0] += 2
            self.assertIsNone(m("again"))

    def test_again_needs_the_same_focus_class(self):
        instant.remember(m("zoom in", TERMINAL), TERMINAL)
        self.assertIsNotNone(m("again", TERMINAL))
        self.assertIsNone(m("again", BROWSER))
        self.assertIsNone(m("again", ""))

    def test_again_keeps_the_browser_requirement(self):
        instant.remember(m("next tab"), BROWSER)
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
        with mock.patch("wisp.brain.chat", side_effect=AssertionError),\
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

    def setUp(self):
        instant.forget()
        self.addCleanup(instant.forget)
        self.answers, _ = stage_route._instant_route("zoom in", APPS)

    def run_it(self, gate_result):
        with mock.patch("wisp.policy.gate",
                        return_value=gate_result) as gate,\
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
        self.assertIsNone(instant.last())                              

    def test_non_instant_route_forgets_the_last_action(self):
        instant.remember(instant.Instant("scroll", "down", "scroll"),
                         BROWSER)
        self.assertIsNotNone(instant.last())
        out = stage_execute.execute(
            {"route": {"choice": "answer"}}, {}, {}, detail="hi",
            state=None, confirm=None)
        self.assertEqual(out, "ANSWERED")
        self.assertIsNone(instant.last())

    def test_failed_run_forgets_the_previous_action(self):
        instant.remember(instant.Instant("scroll", "down", "scroll"),
                         BROWSER)
        with mock.patch("wisp.policy.gate", return_value=None),\
                mock.patch("wisp.tools.run", return_value="SKIP (x)"):
            stage_execute.execute(self.answers, {}, {}, detail="x",
                                  state=None, confirm=None)
        self.assertIsNone(instant.last())

    def test_failed_run_is_not_remembered(self):
        with mock.patch("wisp.policy.gate", return_value=None),\
                mock.patch("wisp.tools.run", return_value="SKIP (x)"):
            stage_execute.execute(self.answers, {}, {}, detail="x",
                                  state=None, confirm=None)
        self.assertIsNone(instant.last())

    def test_unknown_tool_name_fails_closed(self):
        self.answers["instant"]["tool"] = "rm_everything"
        with mock.patch("wisp.policy.gate") as gate,\
                mock.patch("wisp.tools.run") as run:
            out = stage_execute.execute(self.answers, {}, {}, detail="",
                                        state=None, confirm=None)
        self.assertTrue(out.startswith("SKIP"))
        gate.assert_not_called()
        run.assert_not_called()

    def test_real_gate_still_asks_before_a_chord_runs(self):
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
