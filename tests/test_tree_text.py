import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from test_element_actions import Env, make, n_of
from test_elements import FOCUS, FakeAtspi, Node
from wisp import element_actions as ea
from wisp import elementtree as et
from wisp import gauntlet, send, window_text
from wisp.actloop import proof

WIN = {"class": "editor", "title": "main"}
TOKEN = "sk-abcdefghijklmnop1234"


def tree_of(*kids, **kw):
    kw.setdefault("read_text", True)
    frame = Node("main", "frame", (0, 0, 800, 600),
                 states=("showing", "active"), kids=kids)
    app = Node("Fixture App", "application", pid=4242, kids=[frame])
    return et.AtspiTree(focused=lambda: dict(FOCUS), clients=lambda: [],
                        atspi=FakeAtspi([app]), **kw)


def node(role, name="", text=None, *, kids=(), states=("showing",)):
    return Node(name, role, (0, 0, 9, 9), states=states, text=text,
                kids=kids)


class OptIn(unittest.TestCase):
    def collect(self, **kw):
        tree = tree_of(node("label", "Saved", "Saved"))
        return window_text.collect(
            {}, window=WIN, tree=lambda: tree, cua=lambda _w: "from cua",
            which=lambda _n: None, **kw)

    def test_a_caller_that_does_not_ask_gets_the_fallback(self):
        r = self.collect()
        self.assertEqual((r.source, r.text), ("cua", "from cua"))
        self.assertTrue(r.partial)
        self.assertEqual((r.fixed, r.terminal, r.field), ("", "", False))

    def test_field_text_is_kept_apart_from_equal_text_outside(self):
        tree = tree_of(node("entry", "", "Ada", states=(
            "showing", "editable")), node("label", "", "Ada"),
            node("terminal", "", "$ ls"))
        r = window_text.collect({}, window=WIN, tree=lambda: tree,
                                tree_text=True)
        self.assertEqual((r.text, r.fixed, r.fields, r.terminal),
                         ("Ada\n$ ls", "Ada", "Ada", "$ ls"))

    def test_repeated_terminal_lines_over_the_cap_are_partial(self):
        text = "\n".join(["same line"] * 20 + ["$ echo one two"])
        for cap, partial in ((100, True), (1000, False)):
            tree = tree_of(node("terminal", "", text))
            r = window_text.collect({}, window=WIN, tree=lambda: tree,
                                    tree_text=True, cap=cap)
            self.assertIs(r.partial, partial, cap)

    def test_a_window_that_turned_private_is_not_read(self):
        tree = tree_of(node("label", "", "Saved"))
        for private, want in (("", "Saved"), ("main", "")):
            with mock.patch.object(
                    window_text, "_sensitive",
                    side_effect=lambda _c, w: w.get("title") == private):
                r = window_text.collect(
                    {}, window={**WIN, "title": "before"},
                    tree=lambda: tree, cua=lambda _w: "",
                    which=lambda _n: None, tree_text=True)
            self.assertEqual(r.text, want)

    def test_a_private_window_is_neither_walked_nor_captured(self):
        label = node("label", "", "Saved")
        label.get_text_iface = mock.Mock(side_effect=AssertionError)
        tree, others = tree_of(label), mock.Mock(return_value="words")
        with mock.patch.object(
                window_text, "_sensitive",
                side_effect=lambda _c, w: w.get("title") == "main"):
            r = window_text.collect(
                {}, window={**WIN, "title": "before"}, tree=lambda: tree,
                cua=others, capture=others, ocr=others,
                which=lambda _n: "/usr/bin/tesseract", tree_text=True)
        self.assertEqual((r.text, r.source), ("", window_text.NONE))
        others.assert_not_called()
        label.get_text_iface.assert_not_called()

    def test_a_visible_name_without_a_size_is_partial(self):
        for role, name, partial in (("label", "draft", True),
                                    ("label", "", False),
                                    ("panel", "draft", False)):
            tree = tree_of(node("label", "", "Saved"),
                           Node(name, role, (0, 0, 0, 0)))
            r = window_text.collect({}, window=WIN, tree=lambda: tree,
                                    tree_text=True)
            self.assertEqual((r.text, r.partial), ("Saved", partial), role)

    def test_visible_text_without_a_size_is_partial(self):
        for text, partial in (("Order failed", True), ("", False),
                              (None, False)):
            tree = tree_of(node("label", "", "Saved"),
                           Node("", "label", (0, 0, 0, 0), text=text))
            r = window_text.collect({}, window=WIN, tree=lambda: tree,
                                    tree_text=True)
            self.assertEqual((r.text, r.partial), ("Saved", partial))

    def test_text_of_another_window_is_not_read(self):
        def read(address, pid=4242, *others):
            frames = [Node(name, "frame", (0, 0, 800, 600),
                           states=("showing", *state),
                           kids=[node("label", "", "Saved")])
                      for name, state in others or [("main", ("active",))]]
            app = Node(FOCUS["class"], "application", pid=pid, kids=frames)
            tree = et.AtspiTree(focused=lambda: dict(FOCUS),
                                clients=lambda: [], read_text=True,
                                atspi=FakeAtspi([app]))
            return window_text.collect(
                {}, window={**WIN, "address": address}, tree=lambda: tree,
                cua=lambda _w: "", which=lambda _n: None, tree_text=True).text
        here = FOCUS["address"]
        self.assertEqual(read(here), "Saved")
        self.assertEqual(read(here, 4242, ("renamed", ("active",))), "Saved")
        self.assertEqual(read("0xother"), "")
        self.assertEqual(read(here, 1), "")
        self.assertEqual(read(here, 4242, ("main", ()),
                              ("settings", ("active",))), "")
        self.assertEqual(read(here, 4242, ("main", ()),
                              ("main", ("active",))), "")
        self.assertEqual(read(here, 4242, ("settings", ()),
                              ("main", ("active",))), "Saved")

    def test_a_caller_that_asks_gets_the_tree_text(self):
        r = self.collect(tree_text=True)
        self.assertEqual((r.source, r.text), ("atspi", "Saved"))
        self.assertFalse(r.partial)

    def test_the_tree_does_not_read_text_unless_asked(self):
        leaf = node("paragraph", text="Body")
        tree = tree_of(leaf, read_text=False)
        self.assertEqual(tree.texts(), [])
        self.assertFalse(tree.truncated)
        self.assertEqual(leaf.text_reads, 0)

    def test_only_the_v3_reader_asks(self):
        seen = []
        with mock.patch.object(window_text, "collect",
                               side_effect=lambda *a, **k: seen.append(k)):
            proof.Reader({}).text({"app": "editor", "title": "t"})
        self.assertTrue(seen[0]["tree_text"])


class Secrets(unittest.TestCase):
    def test_a_password_subtree_is_never_read(self):
        inner = node("text", "", "hunter2")
        tree = tree_of(node("password text", "", "hunter2", kids=[inner]),
                       node("label", "", "Saved"))
        self.assertEqual(tree.texts(), ["Saved"])
        self.assertTrue(tree.truncated)
        self.assertEqual(inner.text_reads, 0)

    def test_a_field_with_a_sensitive_name_is_never_read(self):
        inner = node("paragraph", "", "s3cr3t-value")
        for role in ("entry", "text", "combo box"):
            tree = tree_of(node(role, "API key", "s3cr3t-value",
                                kids=[inner]))
            self.assertEqual(tree.texts(), [], role)
            self.assertTrue(tree.truncated)
        self.assertEqual(inner.text_reads, 0)

    def test_tokens_are_redacted_in_text_and_names(self):
        tree = tree_of(node("terminal", "", f"$ echo {TOKEN}"),
                       node("link", f"use {TOKEN}"))
        out = "\n".join(tree.texts() + tree.terminal_texts()
                        + tree.fixed_texts())
        self.assertNotIn(TOKEN, out)
        self.assertIn("[redacted]", out)
        self.assertTrue(tree.truncated)


class Unread(unittest.TestCase):
    def test_named_nodes_are_part_of_the_text(self):
        tree = tree_of(node("link", "Read more"), node("push button", "Send"),
                       node("list item", "Milk"))
        self.assertEqual(tree.texts(), ["Read more", "Send", "Milk"])
        self.assertEqual(tree.fixed_texts(), ["Read more", "Send", "Milk"])
        self.assertFalse(tree.truncated)

    def test_the_name_of_a_field_is_not_outside_the_field(self):
        tree = tree_of(node("entry", "typed words", "", states=(
            "showing", "editable")))
        self.assertEqual(tree.fixed_texts(), [])

    def test_a_field_without_a_size_still_holds_typed_text(self):
        for role, kept in (("entry", "fields"), ("terminal", "terminal")):
            tree = tree_of(Node("", role, (0, 0, 0, 0), states=(
                "showing", "editable"), kids=[
                    node("paragraph", "", "confirmed")]))
            r = window_text.collect({}, window=WIN, tree=lambda: tree,
                                    tree_text=True)
            self.assertEqual((r.fixed, getattr(r, kept)), ("", "confirmed"))

    def test_text_of_a_container_is_read(self):
        tree = tree_of(node("section", "", "inside a div"))
        self.assertEqual(tree.texts(), ["inside a div"])

    def test_a_hole_in_a_sentence_is_partial(self):
        tree = tree_of(node("paragraph", "", "See \ufffc for more"))
        self.assertNotIn("\ufffc", "".join(tree.texts()))
        self.assertTrue(tree.truncated)

    def test_a_placeholder_alone_is_not_partial(self):
        tree = tree_of(node("section", "", "\ufffc", kids=[
            node("link", "Docs")]))
        self.assertEqual(tree.texts(), ["Docs"])
        self.assertFalse(tree.truncated)

    def test_something_visible_and_unreadable_is_partial(self):
        for kid in (node("image", "Chart of sales"), node("slider"),
                    node("canvas")):
            tree = tree_of(kid)
            tree.texts()
            self.assertTrue(tree.truncated, kid.role)

    def test_a_large_picture_is_partial_named_or_not(self):
        for name in ("", "Preview"):
            for size, partial in (((et.ICON_MAX_PX, 90), False),
                                  ((et.ICON_MAX_PX + 1, 90), True),
                                  ((90, et.ICON_MAX_PX + 1), True)):
                tree = tree_of(
                    Node(name, "image", (0, 0, *size),
                         states=("showing",)),
                    node("label", "", "Preview"))
                self.assertEqual(tree.texts(), ["Preview"])
                self.assertIs(tree.truncated, partial, (name, size))

    def test_a_picture_named_like_its_label_is_not_partial(self):
        for kids in ([node("image", "Home"), node("label", "", "Home")],
                     [node("label", "", "Home"), node("image", "Home")]):
            tree = tree_of(*kids)
            self.assertEqual(tree.texts(), ["Home"])
            self.assertFalse(tree.truncated)

    def test_a_picture_name_must_match_a_whole_line(self):
        tree = tree_of(node("image", "Error"),
                       node("label", "", "No Error found"))
        tree.texts()
        self.assertTrue(tree.truncated)

    def test_a_picture_is_not_matched_by_typed_words(self):
        tree = tree_of(node("image", "Saved"), node("entry", "", "Saved"))
        tree.texts()
        self.assertTrue(tree.truncated)

    def test_a_picture_outside_a_terminal_is_not_matched_by_its_text(self):
        tree = tree_of(node("image", "Saved"), node("terminal", "", "Saved"))
        tree.texts()
        self.assertTrue(tree.truncated)

    def test_a_picture_matches_one_line_of_a_longer_text(self):
        tree = tree_of(node("image", "Home"),
                       node("paragraph", "", "Places\nHome\nTrash"))
        tree.texts()
        self.assertFalse(tree.truncated)

    def test_text_below_the_deeper_limit_is_partial(self):
        deep = node("label", "", "Deep")
        for _ in range(et.TEXT_MAX_DEPTH + 1):
            deep = node("panel", kids=[deep])
        tree = tree_of(deep)
        self.assertEqual(tree.texts(), [])
        self.assertTrue(tree.truncated)

    def test_text_deeper_than_the_plain_walk_is_read(self):
        deep = node("label", "", "Deep")
        for _ in range(et.MAX_DEPTH + 4):
            deep = node("panel", kids=[deep])
        tree = tree_of(deep)
        self.assertEqual(tree.texts(), ["Deep"])
        self.assertFalse(tree.truncated)
        plain = tree_of(deep, read_text=False)
        plain.texts()
        self.assertTrue(plain.truncated)

    def test_gone_never_holds_on_an_incomplete_read(self):
        judge = proof.Proof("delete the draft", "", SimpleNamespace())
        page = proof.Page(True, ("inbox",), True)
        found = judge._gone("draft", proof.history([]),
                            ({"id": "0x1", "title": "t"}, page, None))
        self.assertIsNot(found.holds, True)


class Time(unittest.TestCase):
    def read(self, step, **kw):
        clock = SimpleNamespace(t=0.0)

        def tick():
            clock.t += step
            return clock.t
        kids = [node("label", "", f"row {i}") for i in range(20)]
        made = {}

        def factory():
            made["tree"] = tree_of(*kids, clock=tick,
                                   budget_s=window_text.TREE_TEXT_BUDGET_S)
            return made["tree"]
        return window_text.collect(
            {}, window=WIN, tree=factory, cua=lambda _w: "",
            which=lambda _n: None, clock=lambda: clock.t, **kw)

    def test_a_slow_walk_keeps_what_it_read_and_says_partial(self):
        r = self.read(0.25, tree_text=True)
        self.assertEqual(r.source, "atspi")
        self.assertIn("row 0", r.text)
        self.assertNotIn("row 19", r.text)
        self.assertTrue(r.partial)

    def test_a_walk_inside_the_tree_budget_is_complete(self):
        r = self.read(0.04, tree_text=True)
        self.assertGreater(r.elapsed, window_text.TEXT_BUDGET_S)
        self.assertIn("row 19", r.text)
        self.assertFalse(r.partial)

    def test_a_read_that_ends_late_is_partial(self):
        clock = SimpleNamespace(t=0.0)

        def factory():
            clock.t += window_text.TREE_TEXT_BUDGET_S + 0.1
            return tree_of(node("label", "", "Saved"))
        r = window_text.collect(
            {}, window=WIN, tree=factory, cua=lambda _w: "",
            which=lambda _n: None, clock=lambda: clock.t, tree_text=True)
        self.assertEqual(r.text, "Saved")
        self.assertTrue(r.partial)

    def test_the_opted_in_tree_walks_within_the_callers_budget(self):
        with mock.patch.object(et, "default_tree") as made:
            made.return_value = et.UnavailableTree("x")
            window_text.collect({}, window=WIN, tree_text=True,
                                cua=lambda _w: "", which=lambda _n: None)
        made.assert_called_once_with(read_text=True,
                                     budget_s=window_text.TREE_TEXT_BUDGET_S)


class Echo(unittest.TestCase):
    CMD = "echo this is a very long command that wraps"

    def shows(self, needle, *term, before=(), partial=False, fixed=()):
        judge = proof.Proof("run it", "", SimpleNamespace())
        judge.base["0x1"] = proof.Snap(
            "t", proof.Page(True, before, False), None)
        steps = [{"tool": "type_text", "arg": self.CMD + "\n",
                  "result": "TYPED", "progress": {"changed": True}}]
        page = proof.Page(True, (*fixed, *term), partial, fixed, term, True)
        return judge._shows(needle, proof.history(steps),
                            ({"id": "0x1", "title": "t"}, page, None))

    def test_a_cut_or_redacted_echo_proves_nothing(self):
        for line in ("$ echo this is a very long comm",
                     "$ echo this is a very long command [redacted]"):
            found = self.shows("this is a very", line, partial=True)
            self.assertIsNot(found.holds, True, line)
        found = self.shows("this is a very", "$ echo", partial=True,
                           fixed=("this is a very long answer",))
        self.assertIs(found.holds, True)

    def test_a_redacted_echo_with_its_prompt_proves_nothing(self):
        line = "$ echo this is a very long command [redacted]"
        for spot in ({"term": (line,)}, {"field": (line,)}):
            judge = proof.Proof("run it", "", SimpleNamespace())
            judge.base["0x1"] = proof.Snap("t", proof.Page(True, (), False),
                                           None)
            steps = [{"tool": "type_text", "arg": self.CMD + "\n",
                      "result": "TYPED", "progress": {"changed": True}}]
            page = proof.Page(True, (line,), True, (), spot.get("term", ()),
                              True)
            found = judge._shows("$ echo this", proof.history(steps),
                                 ({"id": "0x1", "title": "t"}, page, None))
            self.assertIsNot(found.holds, True, spot)

    def test_a_prompt_with_part_of_the_command_is_not_output(self):
        for lines in (("$ " + self.CMD,), ("$ ls", "$ ls", "$ echo this is a",
                                          "very long command that wraps")):
            self.assertIsNot(self.shows("$ echo this", *lines).holds, True)
        found = self.shows("$ all done", "$ " + self.CMD, "$ all done")
        self.assertIs(found.holds, True)
        found = self.shows("big echo", "$ " + self.CMD,
                           fixed=("big " + self.CMD,))
        self.assertIs(found.holds, True)

    def test_a_command_typed_in_pieces_is_not_output(self):
        def typing(*acts):
            return [{"tool": t, "arg": a, "result": "OK",
                     "progress": {"changed": True}} for t, a in acts]
        term = ("$ true done",)
        for acts in (
                [("type_text", "true do"), ("type_text", "ne\n")],
                [("type_text", "true do"), ("key", "n"), ("key", "e"),
                 ("key", "enter")],
                [("type_text", "true dox"), ("key", "BackSpace"),
                 ("type_text", "ne\n")],
                [("type_text", "ls\ntrue do"), ("type_text", "ne\n")],
                [("type_el", "#2 true do"), ("type_el", "#2 ne"),
                 ("key", "enter")],
                [("type_el", "#2 true "), ("type_text", "do"),
                 ("type_el", "#2 ne"), ("key", "enter")],
                [("type_text", "true donex"), ("key", "BackSpace"),
                 ("key", "enter")],
                [("type_text", "true do"), ("key", "tab"),
                 ("type_text", "ne\n")]):
            judge = proof.Proof("run it", "", SimpleNamespace())
            judge.base["0x1"] = proof.Snap("t", proof.Page(True, ("$",),
                                                           False), None)
            page = proof.Page(True, term, False, (), term, True)
            found = judge._shows("done", proof.history(typing(*acts)),
                                 ({"id": "0x1", "title": "t"}, page, None))
            self.assertIsNot(found.holds, True, acts)
        apart = proof.history(typing(("type_text", "ab"), ("click", "5,5"),
                                     ("type_text", "cd")))
        self.assertEqual(apart.typed, ("ab", "cd"))
        apart = proof.history(typing(("type_el", "#1 ab"),
                                     ("type_el", "#2 cd")))
        self.assertEqual(apart.typed, ("ab", "cd"))

    def test_spaces_tell_output_from_the_command(self):
        judge = proof.Proof("list files", "", SimpleNamespace())
        judge.base["0x1"] = proof.Snap("t", proof.Page(True, ("$",), False),
                                       None)
        steps = [{"tool": "type_text", "arg": "ls\n", "result": "TYPED",
                  "progress": {"changed": True}}]
        term = ("$ ls", "l s")
        page = proof.Page(True, term, False, (), term, True)
        now = ({"id": "0x1", "title": "t"}, page, None)
        self.assertIs(judge._shows("l s", proof.history(steps), now).holds,
                      True)

    def test_a_wrapped_command_is_not_new_text(self):
        for lines in (("$ echo this is a very", "long command that wraps"),
                      ("$ echo this is a very lo", "ng command tha",
                       "t wraps")):
            for needle in ("that wraps", "very", "command"):
                found = self.shows(needle, *lines)
                self.assertIsNot(found.holds, True, (needle, lines))

    def test_the_tail_of_a_command_scrolled_half_off_is_not_new(self):
        found = self.shows("that wraps", "long command that wraps", "$")
        self.assertIsNot(found.holds, True)

    def test_output_after_a_wrapped_command_still_counts(self):
        found = self.shows("this is a very long", "$ echo this is a very",
                           "long command that wraps", "this is a very long")
        self.assertIs(found.holds, True)

    def test_repeated_terminal_lines_are_kept(self):
        tree = tree_of(node("terminal", "", "aa\nbb\naa\nbb"))
        r = window_text.collect({}, window=WIN, tree=lambda: tree,
                                cua=lambda _w: "", which=lambda _n: None,
                                tree_text=True)
        self.assertEqual(r.terminal, "aa\nbb\naa\nbb")


class Gauntlet(unittest.TestCase):
    def setUp(self):
        self.frame, self.n = make()
        self.env = Env(self.frame)
        self.cfg = {"pointer": {"mode": "drive"},
                    "dev": {"gauntlet": "true", "sandbox_windows": "0xa"}}

    def acts(self):
        return (self.n["save"].done, self.n["name"].inserted,
                self.n["name"].focused)

    def run_all(self, cfg, focused="0xa", clients=None):
        name = n_of(self.env, "Name")
        calls = ((ea.press_el, n_of(self.env, "Save")),
                 (ea.type_el, f"{name} hi"), (ea.focus_el, name))
        with mock.patch.object(gauntlet, "focused_address",
                               return_value=focused),\
                mock.patch("wisp.hypr.query",
                           return_value=clients or []):
            return [self.env.call(fn, arg, cfg) for fn, arg in calls]

    def refused(self, out):
        self.assertTrue(all(x.startswith("REFUSED (gauntlet") for x in out),
                        out)
        self.assertEqual(self.acts(), ([], [], 0))

    def test_a_sandbox_window_is_acted_on(self):
        out = self.run_all(self.cfg)
        self.assertEqual([x.split()[0] for x in out],
                         ["PRESSED", "TYPED", "FOCUSED"], out)

    def test_focus_that_left_the_sandbox_refuses(self):
        self.refused(self.run_all(self.cfg, focused="0xb"))

    def test_a_tree_bound_to_another_window_refuses(self):
        self.env.focus["address"] = "0xb"
        self.refused(self.run_all(self.cfg))

    def test_a_tree_bound_to_a_window_with_another_title_refuses(self):
        self.env.focus["title"] = "another"
        self.refused(self.run_all(self.cfg))

    def test_an_app_known_only_by_name_refuses(self):
        self.env.focus["class"] = "Fixture App"
        self.assertTrue(self.run_all(self.cfg)[0].startswith("PRESSED"))
        for part in ("save", "name"):
            self.n[part].done.clear()
            self.n[part].inserted.clear()
            self.n[part].focused = 0
        self.env.focus["pid"] = 9999
        self.refused(self.run_all(self.cfg))

    def test_a_twin_window_outside_the_sandbox_refuses(self):
        self.refused(self.run_all(self.cfg, clients=[
            {"address": "0xb", "pid": 4242, "title": "main"}]))

    def test_the_check_is_made_right_before_the_act(self):
        with mock.patch.object(send, "send") as sent,\
                mock.patch.object(gauntlet, "keystroke_guard",
                                  return_value="REFUSED (gauntlet: moved)"):
            self.refused(self.run_all(self.cfg))
        sent.assert_not_called()


if __name__ == "__main__":
    unittest.main()
