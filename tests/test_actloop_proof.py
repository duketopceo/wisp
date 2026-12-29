import json
import pathlib
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from wisp import (act, actloop, commands, devrun, elements, gauntlet, learn,
                  session, shell_proof, stage_speak, state, telemetry, tools,
                  trace, trajectories, window_text, copy as wcopy)
from wisp.actloop import progress, proof
import shorttmp
import test_actloop as base


def setUpModule():
    global _P
    _P = mock.patch.object(act, "_write_pack")
    _P.start()


def tearDownModule():
    _P.stop()


WINDOW = (0, 0, 80, 60)


def row(n, role, name, *, value="", state="", path=None):
    return elements.ElementRow(
        n=n, role=role, name=name, value=value, rect=(10, 10, 20, 10),
        path=(n,) if path is None else path, enabled=True, editable=False,
        showing=True, actions=(), pid=1, start_time=1, state=state)


class Desk:

    def __init__(self, lines=("Start",), rows=()):
        self.lines = list(lines)
        self.fields = []
        self.term = []
        self.has_field = False
        self.others = {}
        self.rows = list(rows)
        self.win = "0x1"
        self.title = "Ordinary page"
        self.app = "editor"
        self.open = {"0x1"}
        self.partial = False
        self.source = window_text.ATSPI
        self.on = {}
        self.dispatched = []
        self.paint = 0

    def windows(self):
        return {w: {"title": self.title, "app": self.app} if w == self.win
                else self.others.get(w, {"title": "", "app": ""})
                for w in self.open}

    def active(self):
        return {"id": self.win, "title": self.title, "app": self.app}

    def text(self, win):
        read = self.source != window_text.NONE
        if not read:
            return window_text.Result("", self.source, 0.0, self.partial)
        return window_text.Result(
            window_text.tidy(self.lines + self.fields + self.term),
            self.source, 0.0, self.partial, "\n".join(self.lines),
            "\n".join(self.term),
            self.has_field or bool(self.fields or self.term),
            "\n".join(self.fields))

    def elements(self):
        return elements.ElementTable(frame_seq=1, rows=list(self.rows))

    def shown(self):
        return self.elements()

    def grab(self, region, scale):
        rx, ry, rw, rh = region or WINDOW
        w, h = int(rw * scale), int(rh * scale)
        return w, h, bytes([self.paint]) * (w * h * 3), (rx, ry, rw, rh)

    def state(self):
        return (self.win, "editor", self.title), WINDOW


class Rig(base.Rig):

    def __init__(self, test, replies, desk=None, **kw):
        kw.setdefault("react", True)
        kw.setdefault("cfg", {"agent": {},
                              "cua": {"max_clicks_per_min": "1000"}})
        super().__init__(test, replies, **kw)
        self.desk = desk or Desk()

    def run_tool(self, name, arg, cfg, harness=None):
        out = super().run_tool(name, arg, cfg, harness)
        if name in ("press_el", "type_el"):
            self.screen.touch()
        if name != "screenshot":
            self.desk.dispatched.append((name, arg))
            react = self.desk.on.get((name, arg)) or self.desk.on.get(name)
            if react:
                react(self.desk)
        return out

    def go(self, task="do it", **kw):
        self.steps = []
        with mock.patch.object(tools, "run", side_effect=self.run_tool),\
             base.ordinary_window(),\
             mock.patch.object(base.send, "release_all"):
            return actloop.run(
                task, self.cfg, initial_image="aGk=", steps_out=self.steps,
                _stream=self.stream, _frame=self.screen.frame,
                _sleep=self.clock.sleep, _clock=self.clock.now,
                _table=lambda: "", _proof=self.desk,
                _probe=progress.Probe(grab=self.desk.grab,
                                      state=self.desk.state), **kw)


def adds(*lines):
    def react(desk):
        desk.lines.extend(lines)
        desk.paint = (desk.paint + 120) % 251
    return react


def becomes(*rows):
    def react(desk):
        desk.rows = list(rows)
        desk.paint = (desk.paint + 120) % 251
    return react


class Base(unittest.TestCase):

    def rig(self, replies, desk=None, **kw):
        return Rig(self, replies, desk, **kw)

    def unproven(self, out):
        self.assertTrue(out.startswith("UNPROVEN ("), out)

    def acted(self, out):
        self.assertTrue(out.startswith("ACTED ("), out)

    def fed(self, rig):
        return "\n".join(rig.fed_back(i) for i in range(len(rig.streams)))


class AE1(Base):

    def test_a_check_true_at_the_start_is_refused_and_named(self):
        desk = Desk(["Start", "Ada"])
        desk.on["key"] = adds("Saved")
        rig = self.rig(['press tab\ndone shows "Ada" "Added."',
                        'done shows "Ada" "Added."'], desk)
        out = rig.go("add Ada to the list")
        self.unproven(out)
        self.assertIn('shows "Ada"', rig.fed_back(1))
        self.assertIn("already true", rig.fed_back(1))

    def test_one_new_check_among_old_ones_is_enough(self):
        desk = Desk(["Start", "Ada"])
        desk.on["key"] = adds("Added the order.")
        out = self.rig(['press tab\ndone shows "Ada", shows "Added the order." '
                        '"Added."'], desk).go()
        self.assertEqual(out, "ACTED (1 steps): Added.")


class AE2(Base):

    def test_the_same_unprovable_ending_twice_is_unproven(self):
        desk = Desk()
        desk.on["key"] = adds()
        rig = self.rig(['press enter', 'done shows "Saved" "Saved."',
                        'done shows "Saved" "Saved."'], desk)
        out = rig.go("save it")
        self.unproven(out)
        self.assertIn("could not confirm", out)
        self.assertNotIn("Saved.", out)

    def test_done_without_a_check_asks_once_then_unproven(self):
        desk = Desk()
        desk.on["key"] = adds("x")
        rig = self.rig(['press tab\ndone "All good."', 'done "All good."'], desk)
        out = rig.go()
        self.unproven(out)
        self.assertIn("done shows", rig.fed_back(1))
        self.assertEqual(len(rig.streams), 2)


class AE7(Base):

    def typing(self, check, lines, task="run pwd", more=()):
        desk = Desk(["$"])
        desk.on["type_text"] = adds(*lines)
        rig = self.rig([f'type "pwd"\ndone {check} "Ran."',
                        *more, f'done {check} "Ran."'], desk)
        return rig, rig.go(task)

    def test_typed_and_never_entered_proves_nothing(self):
        rig, out = self.typing('shows "pwd"', ["$ pwd"])
        self.unproven(out)
        self.assertIn("typed", rig.fed_back(1))

    def test_a_needle_inside_or_around_the_typed_text_is_tainted(self):
        for check in ('shows "pw"', 'shows "$ pwd"'):
            with self.subTest(check=check):
                self.unproven(self.typing(check, ["$ pwd"])[1])

    def test_enter_that_changes_the_screen_still_rejects_echo_only(self):
        desk = Desk(["$"])
        desk.on["type_text"] = adds("$ pwd")
        desk.on[("key", "enter")] = adds("/tmp/work")
        out = self.rig(['type "pwd"\npress enter', 'done shows "pwd" "Ran."',
                        'done shows "pwd" "Ran."'], desk).go("run pwd")
        self.unproven(out)
        desk = Desk(["$"])
        desk.on["type_text"] = adds("$ pwd")
        desk.on[("key", "enter")] = adds("/tmp/work")
        out = self.rig(['type "pwd"\npress enter',
                        'done shows "/tmp/work" "Ran."'], desk).go("run pwd")
        self.acted(out)

    def test_enter_that_changes_nothing_releases_nothing(self):
        desk = Desk(["$"])
        desk.on["type_text"] = adds("$ pwd")
        out = self.rig(['type "pwd"\npress enter', 'done shows "pwd"',
                        'done shows "pwd"', 'done shows "pwd"'], desk).go()
        self.unproven(out)

    def test_text_typed_into_an_element_is_tainted(self):
        desk = Desk(rows=[row(4, "entry", "Name")])
        desk.on["type_el"] = adds("Ada")
        out = self.rig(['type #4 "Ada"\ndone shows "Ada"', 'done shows "Ada"'],
                       desk).go()
        self.unproven(out)

    def test_typing_also_blocks_changed(self):
        desk = Desk(["$"])
        desk.on["type_text"] = adds("$ pwd")
        self.unproven(self.rig(['type "pwd"\ndone changed', 'done changed'],
                               desk).go())


class Shows(Base):

    def run_one(self, desk, check='shows "Order added"', task="do it",
                action="press tab"):
        rig = self.rig([f'{action}\ndone {check} "ok"', f'done {check} "ok"'],
                       desk)
        return rig, rig.go(task)

    def test_a_status_label_that_is_no_element_satisfies_shows(self):
        desk = Desk()
        desk.on["key"] = adds("Order added")
        self.acted(self.run_one(desk)[1])

    def test_a_window_opened_during_the_task_counts_as_new(self):
        desk = Desk(["Start", "Order added"])

        def opened(d):
            d.open.add("0x2")
            d.win, d.lines = "0x2", ["Order added"]
        desk.on["launch"] = opened
        self.acted(self.run_one(desk, action='open "orders"')[1])

    def test_a_window_open_but_unread_at_the_start_is_not_new(self):
        desk = Desk()
        desk.open.add("0x2")

        def switched(d):
            d.win, d.lines = "0x2", ["Order added"]
        desk.on["key"] = switched
        self.unproven(self.run_one(desk)[1])

    def test_a_partial_or_unreadable_baseline_is_not_new(self):
        for attr, val in (("partial", True), ("source", window_text.NONE),
                          ("source", window_text.OCR)):
            with self.subTest(attr=attr, val=val):
                desk = Desk()
                setattr(desk, attr, val)

                def react(d):
                    d.partial, d.source = False, window_text.ATSPI
                    d.lines.append("Order added")
                desk.on["key"] = react
                self.unproven(self.run_one(desk)[1])

    def test_wisps_own_window_proves_nothing(self):
        desk = Desk()

        def react(d):
            d.app = "observer.wisp.Panel"
            d.lines.append("Order added")
        desk.on["key"] = react
        self.unproven(self.run_one(desk)[1])

    def test_text_scrolled_into_view_is_not_new(self):
        desk = Desk()
        desk.on["scroll"] = adds("Order added")
        self.unproven(self.run_one(desk, action="scroll 5 5 0 3")[1])

    def test_a_word_inside_a_longer_word_does_not_match(self):
        desk = Desk()
        desk.on["key"] = adds("Adapter")
        self.unproven(self.run_one(desk, 'shows "Ada"')[1])

    def test_unicode_and_case(self):
        desk = Desk()
        desk.on["key"] = adds("CAF\u00c9   \u201cno. 3\u201d \u5b8c\u4e86")
        self.acted(self.run_one(
            desk, 'shows "caf\u00e9 \u201cno. 3\u201d", shows "\u5b8c"')[1])


class Gone(Base):

    def run_one(self, desk, action="press delete"):
        check = 'gone "Draft"'
        return self.rig([f'{action}\ndone {check} "Deleted."',
                         f'done {check} "Deleted."'], desk).go("delete it")

    def desk(self, react=None):
        desk = Desk(["Inbox", "Draft"])

        def default(d):
            d.lines = ["Inbox"]
            d.paint = 200
        desk.on["key"] = react or default
        return desk

    def test_text_that_left_the_same_window_is_proven(self):
        self.acted(self.run_one(self.desk()))

    def test_a_partial_read_is_refused(self):
        def react(d):
            d.lines, d.partial = ["Inbox"], True
        self.unproven(self.run_one(self.desk(react)))

    def test_an_unavailable_read_is_refused(self):
        def react(d):
            d.source = window_text.NONE
        self.unproven(self.run_one(self.desk(react)))

    def test_another_window_or_title_is_refused(self):
        def moved(d):
            d.open.add("0x2")
            d.win, d.lines = "0x2", ["Inbox"]

        def retitled(d):
            d.title, d.lines = "Another page", ["Inbox"]
        for react in (moved, retitled):
            with self.subTest(react=react.__name__):
                self.unproven(self.run_one(self.desk(react)))


class Elements(Base):

    def test_a_row_that_changed_number_is_still_matched(self):
        desk = Desk(rows=[row(13, "check box", "Added", state="off",
                              path=(0, 2))])

        desk.on["press_el"] = becomes(
            row(21, "check box", "Added", state="on", path=(0, 2)))
        self.acted(self.rig(['press #13\ndone #13 selected "Ticked."'],
                            desk).go())

    def test_unknown_state_and_duplicates_are_not_proof(self):
        unknown = [row(1, "check box", "Added", state="")]
        twice = [row(1, "check box", "Added", state="on"),
                 row(2, "check box", "Added", state="on")]
        for rows in (unknown, twice):
            with self.subTest(rows=len(rows)):
                desk = Desk(rows=[row(1, "check box", "Added", state="off")])
                desk.on["press_el"] = becomes(*rows)
                self.unproven(self.rig(['press #1\ndone #1 selected',
                                        'done #1 selected'], desk).go())

    def test_selected_alone_cannot_prove_that_something_opened(self):
        desk = Desk(rows=[row(1, "list item", "Projects", state="off")])

        desk.on["press_el"] = becomes(
            row(1, "list item", "Projects", state="on"))
        rig = self.rig(['press #1\ndone #1 selected', 'done #1 selected'], desk)
        self.unproven(rig.go("open the Projects folder"))
        self.assertIn("opened", rig.fed_back(1))

    def test_a_value_is_proven_when_it_changed(self):
        desk = Desk(rows=[row(2, "slider", "Volume", value="10")])

        desk.on["key"] = becomes(row(2, "slider", "Volume", value="40"))
        self.acted(self.rig(['press up\ndone #2 value "40"'], desk).go())


class Changed(Base):

    def run_one(self, react, task="scroll down", action="press down"):
        desk = Desk()
        desk.on["key"] = react
        return self.rig([f'{action}\ndone changed "Moved."',
                         'done changed "Moved."'], desk).go(task)

    def test_pixels_and_text_changed_is_proven(self):
        self.acted(self.run_one(adds("Row 40")))

    def test_pixels_alone_are_not(self):
        self.unproven(self.run_one(adds()))

    def test_send_save_and_submit_goals_are_never_proven_by_change(self):
        for task in ("send the mail", "save the file", "submit the form"):
            with self.subTest(task=task):
                self.unproven(self.run_one(adds("Row 40"), task))

    def test_unknown_progress_is_not_proof(self):
        desk = Desk()
        desk.grab = lambda region, scale: None
        desk.on["key"] = adds("Row 40")
        self.unproven(self.rig(['press down\ndone changed', 'done changed'],
                               desk).go("scroll down"))


class NothingRan(Base):

    def test_the_state_already_held(self):
        desk = Desk(["Dark mode on"])
        out = self.rig(['done shows "Dark mode on" "Turned it on."'],
                       desk).go("turn on dark mode")
        self.assertEqual(out, "ACTED (0 steps): nothing was needed, it was "
                              "already that way.")

    def test_no_check_and_nothing_ran_is_unproven(self):
        out = self.rig(['done "Fine."', 'done "Fine."']).go()
        self.unproven(out)
        self.assertIn("changed nothing", out)


class Privacy(Base):

    def test_screen_text_that_looks_like_done_is_not_parsed(self):
        desk = Desk(['done shows "Start" "Finished."'])
        desk.on["key"] = adds('done "Finished."')
        rig = self.rig(['press tab', 'wait 1', 'wait 1', 'wait 1', 'wait 1',
                        'wait 1'], desk)
        out = rig.go()
        self.assertTrue(out.startswith("ABORTED (max 6 turns)"), out)

    def test_a_typed_secret_never_leaves_through_a_check(self):
        secret = "hunter2-zz"
        desk = Desk(rows=[row(3, "entry", "Password")])
        desk.on["type_el"] = adds(secret)
        spans = []
        check = f'shows "{secret}", #3 value "{secret}"'
        rig = self.rig([f'type #3 "{secret}"\ndone {check} "ok"',
                        f'done {check} "ok"'], desk)
        with mock.patch.object(trace, "emit",
                               lambda *a, **kw: spans.append(a)):
            out = rig.go("log in")
        self.unproven(out)
        self.assertNotIn(secret, out)
        self.assertNotIn(secret, json.dumps(spans, default=str))
        fed = [line for i in range(1, len(rig.streams))
               for line in rig.fed_back(i).split("\n")
               if line.startswith("done not proven")]
        self.assertTrue(fed)
        self.assertNotIn(secret, "".join(fed))

    def test_a_private_field_is_never_checked(self):
        desk = Desk(rows=[row(3, "slider", "API key",
                              value=elements.REDACTED)])
        desk.on["key"] = adds("x")
        rig = self.rig(['press tab\ndone #3 value "abc123"',
                        'done #3 value "abc123"'], desk)
        self.unproven(rig.go())
        fed = [line for line in rig.fed_back(1).split("\n")
               if line.startswith("done not proven")]
        self.assertIn("[redacted]", fed[0])
        self.assertNotIn("abc123", fed[0])


_ASK, _READ = shell_proof.ask, shell_proof.read


class FakeShell:
    """A hooked shell that runs what the desk is told to submit."""

    def __init__(self, test, desk, folder):
        self.desk, self.env = desk, {"XDG_RUNTIME_DIR": folder}
        self.status, self.ran, self.flag = 0, None, "-"
        self.running = False
        self.asked = []
        ours = shell_proof.Proc("bash", 1, 7, 5, 7, "9")

        def ask(shell, line, env=None):
            req = _ASK(shell, line, self.env)
            self.asked.append(req)
            return req

        for p in (mock.patch.object(shell_proof, "find",
                                    lambda pid: shell_proof.Shell(7, "9")),
                  mock.patch.object(shell_proof, "ask", ask),
                  mock.patch.object(shell_proof, "proc_stat",
                                    lambda pid, proc="/proc": ours),
                  mock.patch.object(shell_proof, "read",
                                    lambda req: _READ(req, wait=0))):
            p.start()
            test.addCleanup(p.stop)
        (pathlib.Path(folder) / "wisp-proof").mkdir(mode=0o700)

    def enter(self, desk):
        desk.lines.append("reports")
        desk.paint = (desk.paint + 120) % 251
        if not self.asked:
            return
        req = self.asked[-1]
        if self.running:
            req.path("run").write_text(req.id + "\n")
            return
        ran = req.line if self.ran is None else self.ran
        req.path("ans").write_text(
            f"id {req.id}\nstatus {self.status} {self.status}\n"
            f"hash {shell_proof.digest(ran)}\nflag {self.flag}\n")


class Terminal(Base):

    TASK = "make a folder called reports"
    TYPE = ['type "mkdir reports"', "press enter"]

    def shell(self):
        td = shorttmp.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        desk = Desk(["$"])
        desk.app = "foot"
        shell = FakeShell(self, desk, td.name)

        def typed(d):
            d.lines.append("$ mkdir reports")
            d.paint = (d.paint + 120) % 251
        desk.on["type_text"], desk.on["key"] = typed, shell.enter
        return shell

    def ends(self, shell, check, task=TASK, actions=TYPE):
        done = f'done {check} "Done."'
        rig = self.rig(["\n".join([*actions, done]), done, done], shell.desk)
        return rig, rig.go(task)

    def test_the_shells_report_proves_the_command(self):
        shell = self.shell()
        _, out = self.ends(shell, 'ran "mkdir reports"')
        self.acted(out)
        self.assertEqual(shell.asked[0].line, "mkdir reports")
        self.assertEqual(list(shell.asked[0].folder.glob("7.*")), [])

    def test_a_typed_newline_is_asked_about_too(self):
        shell = self.shell()
        shell.desk.on["type_text"] = shell.enter
        self.acted(self.ends(shell, 'ran "mkdir reports"',
                             actions=['type "mkdir reports\\n"'])[1])

    def test_screen_words_never_prove_a_submitted_command(self):
        shell = self.shell()
        shell.status = 1
        rig, out = self.ends(shell, 'shows "reports"')
        self.unproven(out)
        self.assertIn("only ran", rig.fed_back(1))

    def test_doubts_about_the_report_are_unproven(self):
        for name, value, why in (("status", 1, "failed in the shell"),
                                 ("ran", "true", "does not match"),
                                 ("flag", "function", "function"),
                                 ("running", True, "still running")):
            with self.subTest(name):
                shell = self.shell()
                setattr(shell, name, value)
                rig, out = self.ends(shell, 'ran "mkdir reports"')
                self.unproven(out)
                self.assertIn(why, self.fed(rig) + out)

    def test_another_command_than_the_one_typed_is_refused(self):
        _, out = self.ends(self.shell(), 'ran "mkdir other"')
        self.unproven(out)

    def test_a_good_command_for_another_task_is_refused(self):
        _, out = self.ends(self.shell(), 'ran "mkdir reports"',
                           task="delete the draft")
        self.unproven(out)

    def test_nothing_counts_after_the_folder_may_have_changed(self):
        for first in ('type "cd other"\npress enter',
                      'type "ls\\ncd other\\n"',
                      'type ".."\npress enter',
                      'type "z docs"\npress enter',
                      'type "ls && cd /tmp"\npress enter'):
            with self.subTest(first):
                shell = self.shell()
                _, out = self.ends(shell, 'ran "mkdir reports"',
                                   actions=[first, *self.TYPE])
                self.unproven(out)
                self.assertNotIn("mkdir reports",
                                 [r.line for r in shell.asked])

    def test_an_earlier_plain_command_does_not_matter(self):
        shell = self.shell()
        _, out = self.ends(shell, 'ran "mkdir reports"',
                           actions=['type "ls"\npress enter', *self.TYPE])
        self.acted(out)

    def test_without_the_hook_it_is_unproven(self):
        shell = self.shell()
        with mock.patch.object(shell_proof, "find", lambda pid: None):
            rig, out = self.ends(shell, 'ran "mkdir reports"')
        self.unproven(out)
        self.assertIn("wispd proof on shell", self.fed(rig))

    def test_enter_in_an_editor_does_not_demand_the_shells_report(self):
        for app, outcome in (("code", self.acted), ("foot", self.unproven)):
            with self.subTest(app):
                desk = Desk()
                desk.app = app
                desk.on["key"] = adds("3 results")
                outcome(self.rig(['press enter\ndone shows "3 results" "Done."',
                                  'done shows "3 results" "Done."'],
                                 desk).go("search for the helper"))

    def test_ran_means_nothing_outside_a_terminal(self):
        desk = Desk()
        desk.on["key"] = adds("x")
        rig = self.rig(['press enter\ndone ran "mkdir reports" "Done."',
                        'done ran "mkdir reports" "Done."'], desk)
        self.unproven(rig.go(self.TASK))


class Grammar(unittest.TestCase):

    def done(self, line):
        out = commands.LineParser().finish(line)
        self.assertEqual(len(out), 1, out)
        return out[0]

    def test_the_plan_examples(self):
        got = self.done('done shows "Ada" , #13 selected "Added the order."')
        self.assertEqual(got.args, {
            "summary": "Added the order.",
            "checks": (("shows", None, "Ada"), ("selected", 13, ""))})
        got = self.done('done gone "Draft" "The draft is deleted."')
        self.assertEqual(got.args["checks"], (("gone", None, "Draft"),))
        got = self.done('done #2 value "40", changed')
        self.assertEqual(got.args, {
            "summary": "", "checks": (("value", 2, "40"),
                                      ("changed", None, ""))})

    def test_escapes_commas_and_unicode_inside_quotes(self):
        got = self.done(r'done shows "say \"hi\", caf' '\u00e9' r'\\x" "ok"')
        self.assertEqual(got.args["checks"],
                         (("shows", None, 'say "hi", caf\u00e9\\x'),))

    def test_plain_summaries_still_parse(self):
        for line, summary in (('done "x"', "x"), ("done finished it", "finished it"),
                              ("done", "")):
            self.assertEqual(self.done(line).args, {"summary": summary})

    def test_malformed_checks_are_rejected_not_read_as_a_summary(self):
        for line in ('done shows Ada', 'done shows ""', 'done shows', 'done #3',
                     'done #3 checked', 'done #3 value', 'done gone "a" gone "b"',
                     'done shows "a",', 'done shows "a" "s" "t"',
                     'done shows "a" shows "b"', 'done shows "a, "ok"',
                     'done shows "a", shows "b", shows "c", shows "d"',
                     'done selected #3', 'done changed the title'):
            with self.subTest(line=line):
                got = self.done(line)
                self.assertIsInstance(got, commands.Rejected)
                self.assertIn("done", got.feedback)

    def test_a_rejected_check_is_not_echoed(self):
        got = self.done('done shows "hunter2" please')
        self.assertNotIn("hunter2", got.feedback)


class Readers(unittest.TestCase):

    OUT = "UNPROVEN (2 steps): I could not confirm the result: no sign of it."

    def test_no_reader_counts_it_as_success(self):
        self.assertEqual(state.result_status(self.OUT), "failed")
        self.assertEqual(devrun.classify(self.OUT, []), "incomplete")
        self.assertFalse(gauntlet.claims_success(
            {"outcome": "success", "result": self.OUT}))
        self.assertFalse(gauntlet.false_done(
            {"outcome": "incomplete", "result": self.OUT}, False))
        self.assertEqual(learn.turn_kind(self.OUT), "act")
        self.assertIn("not confirmed", session._spoken_result(self.OUT))
        self.assertIn("could not confirm",
                      stage_speak._spoken_payload(self.OUT))
        seen = wcopy.translate_result(self.OUT)["text"]
        self.assertIn("confirm", seen)
        self.assertEqual(wcopy.word_view("done", self.OUT),
                         ("unconfirmed", "needsYou"))

    def test_a_prior_unproven_run_is_neither_success_nor_a_dead_branch(self):
        text = trajectories.context_for("open notes", records=[
            {"task": "open notes", "outcome": self.OUT,
             "steps": [{"tool": "launch", "arg": "notes"}]}], labels={})
        self.assertIn("unconfirmed run", text)
        self.assertNotIn("prior success", text)
        self.assertNotIn("FAILED", text)


if __name__ == "__main__":
    unittest.main()

class CoreProof(Base):
    def test_proof_trace_records_readable_check_labels(self):
        desk = Desk(["Start"])
        desk.on["key"] = adds("Saved")
        rig = self.rig(['press tab\ndone shows "Saved" "Saved."'], desk)
        emitted = []

        def capture(*args, **kwargs):
            emitted.append((args, kwargs))

        with mock.patch.object(trace, "emit", side_effect=capture):
            out = rig.go()
        self.acted(out)
        proof_events = [args for args, _ in emitted
                        if len(args) >= 4 and args[1] == "proof"]
        self.assertTrue(proof_events)
        data = proof_events[-1][3]
        self.assertEqual(data["checks"], ["shows"])
        self.assertEqual(data["labels"], ['shows "Saved"'])
        self.assertEqual(data["holds"], [True])
        self.assertTrue(data["passed"])

    def test_judge_uses_the_core_and_binds_snapshot_ids(self):
        from wisp import proof_core
        if proof_core.core_binary() is None:
            self.skipTest("wispd proof core binary is not built")
        desk = Desk(["Start"])
        desk.on["key"] = adds("Saved")
        rig = self.rig(['press tab\ndone shows "Saved" "Saved."'], desk)
        with mock.patch.object(proof_core, "verify",
                               wraps=proof_core.verify) as spy:
            out = rig.go()
        self.acted(out)
        self.assertTrue(spy.called)
        request, current, baseline = spy.call_args.args
        self.assertEqual(request["snapshot_id"], current["id"])
        self.assertTrue(current["id"].startswith("obs-"))
        self.assertIsNotNone(baseline)
        self.assertEqual(request["baseline_snapshot_id"], baseline["id"])
        self.assertNotEqual(current["id"], baseline["id"])

    def test_core_rejects_echo_only_typing_after_a_screen_change(self):
        from wisp import proof_core
        if proof_core.core_binary() is None:
            self.skipTest("wispd proof core binary is not built")
        desk = Desk(["$"])
        desk.on["type_text"] = adds("$ pwd")
        desk.on[("key", "enter")] = adds("/tmp/work")
        results = []
        real = proof_core.verify

        def capture(request, current, baseline=None):
            got = real(request, current, baseline)
            results.append((request, got))
            return got

        with mock.patch.object(proof_core, "verify", side_effect=capture):
            out = self.rig(['type "pwd"\npress enter',
                            'done shows "pwd" "Ran."',
                            'done shows "pwd" "Ran."'], desk).go("run pwd")
        self.unproven(out)
        verdicts = [got for req, got in results
                    if req["check"].get("kind") == "shows"
                    and req["check"].get("text") == "pwd"]
        self.assertTrue(verdicts)
        self.assertFalse(verdicts[0]["passed"])
        self.assertIn("typed by the assistant", verdicts[0]["reason"])
