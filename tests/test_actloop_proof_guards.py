import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from wisp.actloop import goal_words
from wisp.actloop.history import history
from wisp import act, commands, elementtree, goals, window_text
import test_actloop_proof as t
from test_actloop_proof import Desk, Rig, adds, becomes, row


def setUpModule():
    t.setUpModule()


def tearDownModule():
    t.tearDownModule()


def hover(desk):
    desk.paint = (desk.paint + 120) % 251


def typed(*lines):
    def react(desk):
        desk.fields.extend(lines)
        hover(desk)
    return react


def shows_only(*lines):
    def react(desk):
        desk.lines = list(lines)
        hover(desk)
    return react


class Case(t.Base):

    def go(self, replies, desk, task="do it", gate=None, cfg=None):
        goals.CURRENT = None
        kw = {"cfg": cfg} if cfg else {}
        rig = self.rig(replies, desk, **kw)
        if gate is None:
            return rig, rig.go(task)
        with mock.patch.object(act, "_gate", side_effect=gate):
            return rig, rig.go(task)

    def ends(self, desk, action, check, task="do it", **kw):
        done = f'done {check} "Done."'
        return self.go([f"{action}\n{done}", done, done], desk, task, **kw)


class Release(Case):

    def desk(self, **on):
        desk = Desk(["Todo"])
        desk.on["type_text"] = typed("Ada")
        desk.on["press_el"] = on.get("press") or hover
        desk.on["click"] = hover
        desk.rows = [row(1, "push button", "Add")]
        return desk

    def test_a_hover_change_after_a_press_releases_nothing(self):
        for check in ('shows "Ada"', "changed"):
            with self.subTest(check=check):
                done = f"done {check}"
                desk = self.desk()
                self.unproven(self.go(
                    ['type "Ada"', "press #1", done, done, done], desk,
                    "add Ada to the list")[1])
                self.assertEqual(len(desk.dispatched), 2, desk.dispatched)

    def test_only_a_confirmed_enter_releases_typed_text(self):
        def step(tool, arg, changed=True):
            return {"tool": tool, "arg": arg, "result": "OK",
                    "progress": {"changed": changed}}
        typing = step("type_text", "Ada")
        for press in (step("click", "10,10"), step("press_el", "#1"),
                      step("key", "shift+enter"), step("key", "enter", None)):
            with self.subTest(press=press["arg"]):
                self.assertEqual(history([typing, press]).pending, ("ada",))
        self.assertEqual(history([typing, step("key", "Return")]).pending, ())

    def test_pressed_and_shown_outside_the_field_is_proven(self):
        def added(d):
            d.lines.append("Ada")
            hover(d)
        self.acted(self.ends(self.desk(press=added), 'type "Ada"\npress #1',
                             'shows "Ada"', "add Ada to the list")[1])

    def test_a_suggestion_without_any_press_proves_nothing(self):
        desk = self.desk()
        desk.on["type_text"] = adds("Ada")
        self.unproven(self.ends(desk, 'type "Ada"', 'shows "Ada"')[1])

    def test_a_shiftless_kp_enter_releases(self):
        desk = self.desk()
        desk.on["key"] = adds("Ada")
        self.acted(self.ends(desk, 'type "Ada"\npress kp_enter',
                             'shows "Ada"')[1])


class KeyScroll(Case):

    def test_every_keyboard_scroll_spelling_counts_as_scrolling(self):
        for key in ("Page_Down", "pagedown", "pgdn", "pgup", "PageUp", "End",
                    "home", "down", "arrowdown", "up", "left", "right",
                    "space", "ctrl+end", "shift+space", "kp_page_down",
                    "kp_end"):
            with self.subTest(key=key):
                desk = Desk(["Invoice 17", "Row 1"])
                desk.on["key"] = shows_only("Row 1", "Row 90")
                self.unproven(self.ends(desk, f"press {key}",
                                        'gone "Invoice 17"',
                                        "delete invoice 17")[1])
                desk = Desk(["Row 1"])
                desk.on["key"] = adds("Row 90")
                self.unproven(self.ends(desk, f"press {key}",
                                        'shows "Row 90"')[1])

    def test_gone_needs_the_surroundings_to_stay(self):
        for after in (["Folder", "Footer"], ["Settings", "Theme"]):
            with self.subTest(after=after):
                desk = Desk(["Folder", "Draft", "Report", "Footer"])
                desk.on["key"] = shows_only(*after)
                self.unproven(self.ends(desk, "press delete", 'gone "Draft"',
                                        "delete the draft")[1])


class Attempted(Case):

    def test_a_declined_blocked_or_dry_action_is_never_already(self):
        for refusal in ("SKIP (click declined by user)", "BLOCKED (no)",
                        "DRYRUN (click)", "STOPPED (kill)", "GUIDE(1,1)"):
            with self.subTest(refusal=refusal):
                desk = Desk(["Draft to Bob", "Message sent"])
                out = self.ends(desk, "click 10 10", 'shows "Message sent"',
                                "send the message",
                                gate=lambda *a, **k: refusal)[1]
                self.unproven(out)

    def test_an_unsupported_command_counts_as_attempted(self):
        desk = Desk(["Spotify"])
        desk.app = "spotify"
        out = self.ends(desk, "double 10 10", 'shows "Spotify"',
                        "open Spotify")[1]
        self.unproven(out)

    def test_a_declined_last_action_is_not_proven(self):
        desk = Desk(["Inbox"])
        desk.on["key"] = adds("Draft stored")

        desk.rows = [row(1, "push button", "Send")]
        refused = []

        def gate(name, arg, *a, **k):
            if name != "press_el":
                return None
            refused.append(name)
            return "SKIP (click declined by user)"
        done = 'done shows "Draft stored"'
        self.unproven(self.go(["press tab", "press #1", done, done, done],
                              desk, gate=gate)[1])
        self.assertEqual(refused, ["press_el"])


class Already(Case):

    def already(self, task, check, desk):
        return self.go([f'done {check} "x"'] * 3, desk, task)[1]

    def test_an_unrelated_check_is_not_already(self):
        for task, check in (("open Spotify", 'shows "File"'),
                            ("turn on dark mode", 'shows "Edit"'),
                            ("delete invoice 17", 'gone "invoice 17"'),
                            ("send the message", 'shows "Message"'),
                            ("save the file", 'shows "File"')):
            with self.subTest(task=task):
                self.unproven(self.already(
                    task, check, Desk(["File", "Edit", "Message"])))

    def test_text_that_appeared_by_itself_is_not_the_task(self):
        desk = Desk(["12:00"])
        real = desk.text

        def later(win):
            got = real(win)
            desk.lines = ["12:00", "12:01"]
            return got
        desk.text = later
        self.unproven(self.already("send the message", 'shows "12:01"', desk))

    def test_an_open_goal_needs_every_named_word_in_the_window(self):
        desk = Desk(["Home"])
        desk.title, desk.app = "Mozilla Firefox", "firefox"
        self.unproven(self.already("open Firefox history",
                                   'shows "Firefox"', desk))

    def test_an_open_goal_needs_the_window_to_be_that_thing(self):
        desk = Desk(["Spotify", "Home"])
        self.unproven(self.already("open Spotify", 'shows "Spotify"', desk))
        desk.app = "spotify"
        self.assertIn("nothing was needed",
                      self.already("open Spotify", 'shows "Spotify"', desk))

    def test_a_related_state_is_already(self):
        desk = Desk(["Dark mode on"], rows=[row(1, "check box", "Wifi",
                                                state="off")])
        for task, check in (("turn on dark mode", 'shows "Dark mode on"'),
                            ("turn off Wifi", "#1 off")):
            with self.subTest(task=task):
                desk.lines = ["Dark mode on"]
                self.assertIn("nothing was needed",
                              self.already(task, check, desk))
        for task, check in (("add Ada", 'shows "Ada"'),
                            ("\u663e\u793a\u8bbe\u7f6e", 'shows "\u8bbe\u7f6e"')):
            with self.subTest(task=task):
                desk.lines = ["Ada", "\u8bbe\u7f6e"]
                self.unproven(self.already(task, check, desk))

    def test_the_wrong_direction_is_not_already(self):
        desk = Desk(rows=[row(1, "check box", "Wifi", state="off")])
        self.unproven(self.already("turn on Wifi", "#1 off", desk))


class ViewOnly(Case):

    def desk(self):
        desk = Desk(["To: Bob", "Message"])
        desk.on["click"] = adds("Failed to send")
        return desk

    def test_changed_proves_no_outcome(self):
        for task in ("delete report.pdf", "email Bob the report", "do it",
                     "untick Wifi", "add a row", "scroll down and delete it",
                     "back up my files", "open the menu"):
            with self.subTest(task=task):
                rig, out = self.ends(self.desk(), "click 10 10", "changed",
                                     task)
                self.unproven(out)
                self.assertIn("shows", rig.fed_back(1))

    def test_changed_proves_a_view_goal(self):
        for task in ("scroll down", "expand the folder", "zoom in",
                     "show the sidebar", "hide the menu", "go back",
                     "next page", "collapse the tree"):
            with self.subTest(task=task):
                self.acted(self.ends(self.desk(), "click 10 10", "changed",
                                     task)[1])

    def test_changed_ignores_every_typed_string(self):
        desk = Desk(["Page"])
        desk.on["type_text"] = adds("zoom level")
        desk.on[("key", "enter")] = hover
        self.unproven(self.ends(desk, 'type "zoom level"\npress enter',
                                "changed", "zoom in")[1])


class Windows(Case):

    def test_a_window_first_read_after_an_action_has_no_baseline(self):
        desk = Desk()
        desk.open.add("0x2")

        def switched(d):
            d.win, d.lines = "0x2", ["Order added"]
            hover(d)
        desk.on["key"] = switched
        self.unproven(self.go(['press tab', 'done shows "Order added"',
                               'done shows "Order added"'], desk)[1])

    def firefox(self):
        desk = Desk(["Notes"])
        desk.open.add("0x2")
        desk.others["0x2"] = {"title": "New Tab", "app": "firefox"}

        def switched(d):
            d.win, d.app, d.title = "0x2", "firefox", "New Tab"
            d.source = window_text.NONE
            hover(d)
        desk.on["launch"] = switched
        return desk

    def test_switching_is_proven_by_the_active_window(self):
        self.acted(self.ends(self.firefox(), 'open "firefox"',
                             'shows "Firefox"', "switch to Firefox")[1])

    def test_a_title_proves_nothing_for_another_goal(self):
        self.unproven(self.ends(self.firefox(), 'open "firefox"',
                                'shows "Firefox"', "email Bob")[1])

    def closing(self):
        desk = Desk(["Invoice 17", "Total"])
        desk.title, desk.app = "Invoice 17", "viewer"
        desk.open.add("0x2")
        desk.others["0x2"] = {"title": "Desktop", "app": "files"}

        def closed(d):
            d.open.discard("0x1")
            d.win, d.title, d.app = "0x2", "Desktop", "files"
            d.lines = ["Other"]
            hover(d)
        desk.on["key"] = closed
        return desk

    def test_a_closed_window_proves_a_close_goal(self):
        for task in ("close the invoice", "quit the viewer",
                     "close this window"):
            check = 'gone "viewer"' if "viewer" in task else\
                'gone "Invoice 17"'
            with self.subTest(task=task):
                self.acted(self.ends(self.closing(), "press ctrl+w", check,
                                     task)[1])

    def test_a_closed_window_never_proves_a_delete(self):
        self.unproven(self.ends(self.closing(), "press ctrl+w",
                                'gone "Invoice 17"', "delete invoice 17")[1])

    def test_closing_the_wrong_window_is_not_proof(self):
        self.unproven(self.ends(self.closing(), "press ctrl+w",
                                'gone "Invoice 17"', "close the chat")[1])


class Off(Case):

    def desk(self, after="off", before="on"):
        desk = Desk(rows=[row(1, "check box", "Wifi", state=before)])
        desk.on["press_el"] = becomes(row(1, "check box", "Wifi",
                                          state=after))
        return desk

    def test_off_after_on_is_proven(self):
        self.acted(self.ends(self.desk(), "press #1", "#1 off",
                             "turn off Wifi")[1])

    def test_unknown_or_unchanged_state_is_not_proof(self):
        for before, after in (("on", ""), ("", "off"), ("off", "off"),
                              ("on", "on")):
            with self.subTest(before=before, after=after):
                self.unproven(self.ends(self.desk(after, before), "press #1",
                                        "#1 off", "turn off Wifi")[1])

    def test_the_grammar_and_the_prompt(self):
        got = commands.LineParser().finish('done #3 off "Off."')[0]
        self.assertEqual(got.args["checks"], (("off", 3, ""),))
        self.assertIsInstance(commands.LineParser().finish("done #3 offf")[0],
                              commands.Rejected)
        self.assertEqual(commands.LineParser().finish(
            "done off it goes")[0].args, {"summary": "off it goes"})
        from wisp.actloop import prompt, proof
        self.assertIn("#N off", prompt.SYSTEM_V3)
        self.assertIn("#N off", proof.ASK_CHECKS)


class Newline(Case):

    def test_a_typed_newline_submits(self):
        desk = Desk([])
        desk.term = ["$"]

        def run(d):
            d.term.extend(["$ date", "Fri Dec 25", "$"])
            hover(d)
        desk.on["type_text"] = run
        out = self.ends(desk, r'type "date\n"', 'shows "Fri Dec 25"',
                        "run date")[1]
        self.unproven(out)
        self.assertIn("only ran", out)

    def test_text_after_the_last_newline_is_still_pending(self):
        desk = Desk(["$"])
        desk.on["type_text"] = typed("$ date", "$ rm x")
        self.unproven(self.ends(desk, r'type "date\nrm x"', 'shows "rm x"')[1])

    def test_typing_into_a_document_stays_unproven(self):
        desk = Desk([""])
        desk.on["type_text"] = typed("hello world")
        self.unproven(self.ends(desk, 'type "hello world"',
                                'shows "hello world"',
                                "type hello world into the document")[1])


class Caps(Case):

    def test_proof_reads_past_the_normal_text_cap(self):
        lines = [f"row {i} " + "x" * 60 for i in range(400)]

        class Tree(elementtree.ElementTree):
            def texts(self):
                return lines + ["long " * 300]

        def read(**kw):
            return window_text.collect({}, window={"class": "editor",
                                                   "title": "t"},
                                       tree=Tree, cua=lambda _w: "",
                                       which=lambda _n: None, **kw)
        self.assertTrue(read(tree_text=True).partial)
        self.assertLessEqual(len(read(tree_text=True).text),
                             window_text.MAX_CHARS)
        from wisp.actloop import proof
        with mock.patch.object(window_text, "collect",
                               wraps=window_text.collect) as seen,\
             mock.patch.object(window_text, "_text_tree", Tree),\
             mock.patch.object(window_text, "_sensitive",
                               return_value=False):
            got = proof.Reader({}).text({"app": "editor", "title": "t"})
        self.assertTrue(seen.called)
        self.assertFalse(got.partial)
        self.assertIn("row 399", got.text)

    def test_editable_text_is_kept_apart(self):
        class State:
            def __init__(self, *flags):
                self.flags = flags

            def contains(self, flag):
                return flag in self.flags

        class Node:
            def __init__(self, role, text, *flags, kids=()):
                self.role, self.text, self.kids = role, text, list(kids)
                self.flags = ("showing", *flags)

            def get_role_name(self):
                return self.role

            def get_name(self):
                return ""

            def get_state_set(self):
                return State(*self.flags)

            def get_component_iface(self):
                box = mock.Mock(x=1, y=1, width=5, height=5)
                return mock.Mock(get_extents=lambda _c: box)

            def get_text_iface(self):
                return mock.Mock(get_character_count=lambda: len(self.text),
                                 get_text=lambda: None,
                                 read=lambda a, b: self.text[a:b])

            def get_child_count(self):
                return len(self.kids)

            def get_child_at_index(self, i):
                return self.kids[i]

        atspi = mock.Mock()
        atspi.StateType.SHOWING = "showing"
        atspi.StateType.EDITABLE = "editable"
        atspi.Text.get_text = lambda iface, a, b: iface.read(a, b)
        top = Node("frame", "", kids=[
            Node("label", "Saved"), Node("entry", "typed here"),
            Node("terminal", "$ pwd"),
            Node("document web", "", "editable",
                 kids=[Node("paragraph", "draft words")])])
        tree = elementtree.AtspiTree(atspi=atspi, read_text=True)
        tree._frame = (0, 0, 100, 100)
        tree._walk(atspi, top)
        self.assertEqual(tree._fixed, ["Saved"])
        self.assertIn("draft words", tree._texts)


class Limits(Case):

    def test_a_limit_after_a_refused_done_is_unproven(self):
        desk = Desk()
        desk.on["key"] = adds("x")
        replies = ['press tab\ndone shows "Nope"'] + ["press tab"] * 5
        out = self.go(replies, desk)[1]
        self.unproven(out)
        self.assertIn("max 6 turns", out)

    def test_a_step_limit_after_a_refused_done_is_unproven(self):
        desk = Desk()
        desk.on["key"] = adds("x")
        cfg = {"agents": {"act_max_steps": "2"}, "agent": {},
               "cua": {"max_clicks_per_min": "1000"}}
        with mock.patch.object(act, "_limit",
                               lambda c, k, d: 2 if k == "act_max_steps"
                               else d):
            out = self.go(['press tab\ndone shows "Nope"', "press tab"],
                          desk, cfg=cfg)[1]
        self.unproven(out)

    def test_a_limit_with_no_refused_done_is_still_aborted(self):
        desk = Desk()
        desk.on["key"] = adds("x")
        out = self.go(["press tab"] * 6, desk)[1]
        self.assertTrue(out.startswith("ABORTED (max 6 turns)"), out)


class SecondPass(Case):

    def check(self, desk, actions, check, task):
        done = f'done {check} "Done."'
        return self.go([*actions, done, done, done], desk, task)[1]

    def test_checks_that_prove_nothing_was_needed_are_an_allowlist(self):
        cases = (
            ("delete report.pdf", "report.pdf", "report.pdf"),
            ("close Spotify", "Spotify", "Spotify"),
            ("rename draft.txt to final.txt", "draft.txt", "draft.txt"),
            ("install Spotify", "Spotify", "Spotify"),
            ("please email Bob", "Bob", "Bob"),
            ("turn on dark mode", "Turn on dark mode", "Turn on dark mode"),
            ("turn off bluetooth", "Turn off Bluetooth",
             "Turn off Bluetooth"),
            ("turn on dark mode", "Enable dark mode on", "Enable dark mode on"),
            ("turn off Wifi", "Disable Wifi off", "Disable Wifi off"),
            ("turn on dark mode and save", "Dark mode on", "Dark mode on"),
            ("open Spotify then play jazz", "Spotify", "Spotify"),
        )
        for task, needle, line in cases:
            with self.subTest(task=task, needle=needle):
                desk = Desk([line])
                desk.title, desk.app = "Spotify", "spotify"
                self.unproven(self.check(desk, [], f'shows "{needle}"', task))

    def test_open_needs_every_short_word_in_the_window(self):
        desk = Desk(["zip code"])
        desk.title, desk.app = "Zip code lookup", "firefox"
        self.unproven(self.check(desk, [], 'shows "code"', "open VS Code"))

    def test_enter_with_the_text_still_in_the_field_releases_nothing(self):
        for actions, needle in (
                (['type "Ada"', "press enter"], "Ada"),
                (['type "hello bob\\n"'], "hello bob"),
                (['type "pwd\\n"'], "pwd")):
            with self.subTest(actions=actions):
                desk = Desk(["To: Bob"])
                desk.on["type_text"] = typed(needle)
                desk.on["key"] = hover
                self.unproven(self.check(desk, actions, f'shows "{needle}"',
                                         "send it"))

    def terminal(self, *after):
        desk = Desk([])
        desk.term = ["$"]

        def run(d):
            d.term.extend(after)
            hover(d)
        desk.on["type_text"] = run
        return desk

    def test_a_submitted_command_is_never_proven_by_its_output(self):
        desk = self.terminal("$ echo hello", "hello", "$")
        self.unproven(self.check(desk, ['type "echo hello\\n"'],
                                 'shows "hello"', "run echo hello"))
        desk = self.terminal("$ echo hello", "$")
        self.unproven(self.check(desk, ['type "echo hello\\n"'],
                                 'shows "hello"', "run echo hello"))
        desk = self.terminal("$ pwd")
        self.unproven(self.check(desk, ['type "pwd"'], 'shows "pwd"',
                                 "run pwd"))

    def pressing(self, name, *, clears):
        desk = Desk(["Todo"])
        desk.rows = [row(1, "push button", name)]

        def type_(d):
            d.fields.append("Ada")
            d.lines.append("Ada suggestion")
            hover(d)

        def press(d):
            d.has_field = True
            if clears:
                d.fields.clear()
            d.lines.append("Ada added")
            hover(d)
        desk.on["type_text"], desk.on["press_el"] = type_, press
        return self.check(desk, ['type "Ada"', "press #1"], 'shows "Ada added"',
                          "add Ada to the list")

    def test_a_press_releases_only_if_submit_like_or_the_field_cleared(self):
        for name in ("Help", "Address book", "Go back"):
            with self.subTest(name=name):
                self.unproven(self.pressing(name, clears=False))
        for name in ("Add", "Save changes", "OK"):
            with self.subTest(name=name):
                self.acted(self.pressing(name, clears=False))
        self.acted(self.pressing("Help", clears=True))

    def test_a_suggestion_equal_to_the_field_does_not_release_it(self):
        desk = Desk(["Todo"])
        desk.rows = [row(1, "push button", "Help")]

        def press(d):
            d.lines.append("Ada")
            hover(d)
        desk.on["type_text"], desk.on["press_el"] = typed("Ada"), press
        self.unproven(self.check(desk, ['type "Ada"', "press #1"],
                                 'shows "Ada"', "add Ada to the list"))

    def saving(self, actions, **rows):
        desk = Desk(["Todo"])
        desk.rows = [row(1, "entry", "Name")]

        def saved(d):
            if "enter" in str(d.dispatched[-1][1]).lower():
                d.lines.append("Saved Ada")
            hover(d)
        desk.on["type_text"], desk.on["key"] = typed("Ada"), saved
        desk.on["focus_el"] = hover
        return self.check(desk, actions, 'shows "Saved Ada"',
                          "add Ada to the list")

    def test_field_keys_and_focus_are_not_scrolling(self):
        for actions in (['focus #1', 'type "Ada"', "press enter"],
                        ['focus #1', "press home", "press enter"],
                        ['type "Ada"', "press down", "press enter"],
                        ["press down", "press enter"]):
            with self.subTest(actions=actions):
                self.acted(self.saving(actions))

    def test_real_page_scrolling_is_still_guarded(self):
        for key in ("Page_Down", "End"):
            with self.subTest(key=key):
                desk = Desk(["Row 1"])
                desk.on["key"] = adds("Row 90")
                self.unproven(self.check(desk, [f"press {key}"],
                                         'shows "Row 90"', "add Row 90"))

    def test_changed_takes_one_view_clause_only(self):
        for goal in ("go back and unsubscribe", "next page and checkout",
                     "go back and unfollow him", "zoom in, buy it",
                     "scroll down then accept", "scroll down to unsubscribe",
                     "unsubscribe by scrolling down, scroll"):
            with self.subTest(goal=goal):
                self.assertFalse(goal_words.view_only(goal))
        for goal in ("scroll down", "zoom in.", "please go back",
                     "show the sidebar", "next page\nnext page",
                     "collapse the Downloads section"):
            with self.subTest(goal=goal):
                self.assertTrue(goal_words.view_only(goal))

    def test_a_limit_after_a_blocked_step_keeps_its_reason(self):
        desk = Desk(["Inbox"])
        desk.rows = [row(1, "push button", "Send")]

        def gate(name, arg, *a, **k):
            return "BLOCKED (not allowed here)" if name == "press_el" else None
        out = self.go(['press tab\ndone shows "Nope"', "press #1",
                       "press #1", "press #1", "press #1", "press #1"],
                      desk, gate=gate)[1]
        self.assertTrue(out.startswith("ABORTED"), out)
        self.assertIn("not allowed here", out)


if __name__ == "__main__":
    unittest.main()
