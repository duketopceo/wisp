#!/usr/bin/env python3
"""Proof from the shell: the hook, the reader, the setup line and the fit
table. The real-bash classes need bash 5.1 and /proc, so macOS skips them."""
import os
import pathlib
import select
import shutil
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import shorttmp
from wisp import shell_proof
from wisp.actloop import goal_words, history

PROMPT = b"@@P@@ "


def _modern_bash():
    exe = shutil.which("bash")
    if not exe or not os.path.isdir("/proc/self"):
        return None
    r = subprocess.run(
        [exe, "-c", "(( BASH_VERSINFO[0]*100+BASH_VERSINFO[1] >= 501 ))"])
    return exe if r.returncode == 0 else None


BASH = _modern_bash()


def proven(state, answer, line):
    return state == "ok" and answer.digest == shell_proof.digest(line)\
        and answer.flag == "-" and not any(answer.statuses)


class Folders(unittest.TestCase):
    def setUp(self):
        td = shorttmp.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = pathlib.Path(td.name)
        for name in ("run", "home", "work"):
            (self.tmp / name).mkdir(mode=0o700)
        self.env = {"XDG_RUNTIME_DIR": str(self.tmp / "run")}
        self.folder = self.tmp / "run" / "wisp-proof"


class Pty:
    def __init__(self, argv, env, cwd):
        import pty
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                os.chdir(cwd)
                os.execve(argv[0], argv, env)
            finally:
                os._exit(127)
        self.seen = b""

    def read(self, until=None, wait=10.0):
        end = time.monotonic() + wait
        got = b""
        while time.monotonic() < end:
            if not select.select([self.fd], [], [], 0.05)[0]:
                continue
            try:
                chunk = os.read(self.fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            got += chunk
            if until and until in got:
                time.sleep(0.05)
                return got
        if until:
            raise AssertionError(f"no {until!r} in {got!r}")
        return got

    def send(self, text):
        os.write(self.fd, text.encode())

    def close(self):
        try:
            os.kill(self.pid, signal.SIGKILL)
            os.waitpid(self.pid, 0)
        except (OSError, ChildProcessError):
            pass
        try:
            os.close(self.fd)
        except OSError:
            pass


@unittest.skipUnless(BASH, "needs bash 5.1 or later and /proc")
class RealBash(Folders):
    def shell(self, before="", after="", hook=True):
        rc = self.tmp / "home" / f"rc{time.monotonic_ns()}"
        rc.write_text(
            f"PS1='@@P@@ '\nHISTFILE=/dev/null\n{before}\n"
            + (f". '{shell_proof.HOOK}'\n" if hook else "") + after + "\n")
        env = {"HOME": str(self.tmp / "home"), "PATH": "/usr/bin:/bin",
               "TERM": "dumb", **self.env}
        sh = Pty([BASH, "--noprofile", "--rcfile", str(rc), "-i"], env,
                 str(self.tmp / "work"))
        self.addCleanup(sh.close)
        sh.read(PROMPT)
        return sh

    def find(self):
        return shell_proof.find(os.getpid(), self.env)

    def run_line(self, sh, line):
        sh.send(line + "\n")
        return sh.read(PROMPT)

    def submit(self, sh, line, wait=1.0):
        shell = self.find()
        self.assertIsNotNone(shell, "no shell found")
        req = shell_proof.ask(shell, line, self.env)
        self.assertIsNotNone(req)
        self.run_line(sh, line)
        return shell_proof.read(req, wait=wait)

    def proves(self, sh, line):
        return proven(*self.submit(sh, line), line)

    def test_only_a_command_that_succeeded_is_proven(self):
        sh = self.shell()
        self.assertTrue(self.proves(sh, "mkdir a"))
        for line in ("false", "false | true", "true | false",
                     "no-such-program-here", "mkdir a", "! false"):
            with self.subTest(line):
                self.assertFalse(self.proves(sh, line))
        self.assertTrue(self.proves(sh, "mkdir b"))

    def test_an_empty_enter_answers_nothing(self):
        sh = self.shell()
        self.assertIsNone(shell_proof.ask(self.find(), "  ", self.env))
        req = shell_proof.ask(self.find(), "mkdir e", self.env)
        self.run_line(sh, "")
        self.assertEqual(shell_proof.read(req, wait=0.3), ("missing", None))
        self.assertFalse(req.path("req").exists())

    def test_the_same_command_again_failing_is_not_proven(self):
        sh = self.shell()
        self.assertTrue(self.proves(sh, "mkdir twice"))
        self.assertFalse(self.proves(sh, "mkdir twice"))

    def test_a_running_replaced_or_killed_command_is_not_proven(self):
        for line, state in (("sleep 30", "running"),
                            ("exec sleep 30", "running"),
                            ("kill -9 $$", "gone")):
            with self.subTest(line):
                sh = self.shell()
                req = shell_proof.ask(self.find(), line, self.env)
                sh.send(line + "\n")
                time.sleep(0.5)
                if state == "gone":
                    os.waitpid(sh.pid, 0)
                self.assertEqual(shell_proof.read(req, wait=0.3),
                                 (state, None))
                sh.close()

    def test_half_a_command_already_on_the_line_changes_the_hash(self):
        sh = self.shell()
        sh.send("true ")
        time.sleep(0.2)
        state, answer = self.submit(sh, "mkdir half")
        self.assertFalse(proven(state, answer, "mkdir half"))

    def test_an_older_history_entry_is_never_the_answer(self):
        for name, setup, first, second in (
                ("ignorespace", "HISTCONTROL=ignorespace", "mkdir h",
                 " mkdir h"),
                ("off", "", "set +o history", "mkdir h"),
                ("ignoredups", "HISTCONTROL=ignoredups", "mkdir h",
                 "mkdir h"),
                ("erasedups", "HISTCONTROL=erasedups", "mkdir h",
                 "mkdir h")):
            with self.subTest(name):
                shutil.rmtree(self.tmp / "work" / "h", ignore_errors=True)
                sh = self.shell(setup)
                self.run_line(sh, "mkdir h")
                if first != "mkdir h":
                    self.run_line(sh, first)
                state, answer = self.submit(sh, second)
                self.assertEqual(answer.digest, "-")
                sh.close()

    def test_a_comment_line_is_not_proven(self):
        sh = self.shell()
        self.run_line(sh, "mkdir c")
        state, answer = self.submit(sh, "# mkdir c", wait=0.3)
        self.assertEqual(state, "missing")

    def test_a_continued_line_is_not_proven(self):
        sh = self.shell("shopt -u cmdhist")
        sh.send("true || \\\n")
        time.sleep(0.3)
        shell = self.find()
        req = shell_proof.ask(shell, "mkdir never", self.env)
        self.run_line(sh, "mkdir never")
        state, answer = shell_proof.read(req, wait=0.5)
        self.assertFalse(proven(state, answer, "mkdir never"))

    def test_a_short_history_and_timestamps_still_work(self):
        sh = self.shell("HISTSIZE=2\nHISTTIMEFORMAT='%F %T '")
        for n in range(5):
            self.assertTrue(self.proves(sh, f"mkdir s{n}"), n)

    def test_functions_and_aliases_that_hide_failure(self):
        sh = self.shell("alias mk='false; true'\nalias ls='ls --color'\n"
                        "alias gone='true'\nalias rm='rm -i'\n"
                        "mkdir() { true; }\nalias md='mkdir'\n"
                        "command_not_found_handle() { return 0; }")
        for line, flag in (("mk", "alias"), ("mkdir x", "function"),
                           ("md x", "function"), ("gone", "alias"),
                           ("no-such-program-here", "missing"),
                           ("true | mkdir x", "function")):
            with self.subTest(line):
                self.assertEqual(self.submit(sh, line)[1].flag, flag)
        self.assertTrue(self.proves(sh, "ls"))
        (self.tmp / "work" / "f").write_text("x")
        self.assertEqual(self.submit(sh, "rm --help")[1].flag, "alias")

    def test_the_hook_works_under_strict_options_and_aliases(self):
        sh = self.shell("alias rm='rm -i' mv='mv -i' read=false "
                        "printf=false history=false command=false\n"
                        "set -u\nset -o noclobber\nset -o pipefail")
        self.assertTrue(self.proves(sh, "true"))
        self.assertTrue(self.proves(sh, "pwd"))
        self.assertFalse(self.proves(sh, "false | cat"))

    def test_errexit_does_not_end_the_shell(self):
        sh = self.shell("shopt -s inherit_errexit\nCOLUMNS=80\nset -eu")
        self.assertTrue(self.proves(sh, "true"))
        self.assertTrue(self.proves(sh, "pwd"))

    def test_another_tab_or_another_front_program_means_no_request(self):
        sh = self.shell()
        self.assertIsNotNone(self.find())
        other = Pty(["/bin/sleep", "30"], {}, str(self.tmp))
        self.addCleanup(other.close)
        time.sleep(0.2)
        self.assertIsNone(self.find())
        other.close()
        sh.send("sleep 30\n")
        time.sleep(0.4)
        self.assertIsNone(self.find())

    def test_a_shell_without_the_hook_or_exec_to_another_is_left_alone(self):
        sh = self.shell(hook=False)
        self.assertIsNone(self.find())
        sh.close()
        sh = self.shell()
        sh.send("exec sleep 30\n")
        time.sleep(0.4)
        self.assertIsNone(self.find())

    def test_the_users_next_command_removes_the_answer(self):
        sh = self.shell()
        shell = self.find()
        req = shell_proof.ask(shell, "mkdir mine", self.env)
        self.run_line(sh, "mkdir mine")
        self.assertEqual(shell_proof.read(req)[0], "ok")
        self.run_line(sh, "true")
        self.assertEqual(shell_proof.read(req, wait=0.2), ("missing", None))

    def test_an_old_request_is_not_answered(self):
        sh = self.shell()
        req = shell_proof.ask(self.find(), "true", self.env)
        req.path("req").write_text(f"{req.id}\n{int(time.time()) - 120}\n")
        self.run_line(sh, "true")
        self.assertEqual(shell_proof.read(req, wait=0.3), ("missing", None))

    def test_without_a_request_nothing_is_written(self):
        sh = self.shell()
        self.run_line(sh, "true secret-words-here")
        self.assertEqual([p.suffix for p in self.folder.iterdir()], [".hook"])
        shell = self.find()
        req = shell_proof.ask(shell, "true other-secret-words", self.env)
        self.run_line(sh, "true other-secret-words")
        files = [p for p in (self.tmp / "run").rglob("*") if p.is_file()]
        for p in files:
            self.assertNotIn("secret-words", p.read_text())
        self.assertEqual(oct(self.folder.stat().st_mode)[-3:], "700")
        shell_proof.close(req)
        self.assertEqual([p.suffix for p in self.folder.iterdir()], [".hook"])

    def test_a_prompt_tool_that_takes_over_means_no_answer(self):
        sh = self.shell(after='PROMPT_COMMAND="x=1;${PROMPT_COMMAND[0]}"')
        self.assertEqual(self.submit(sh, "true", wait=0.3)[0], "missing")

    def test_loading_twice_still_works(self):
        sh = self.shell(after=f"PROMPT_COMMAND=\"x=1;$PROMPT_COMMAND\"\n"
                              f". '{shell_proof.HOOK}'\n"
                              f". '{shell_proof.HOOK}'")
        self.assertTrue(self.proves(sh, "true"))
        out = self.run_line(sh, "declare -p PROMPT_COMMAND PS0")
        self.assertEqual(out.count(b'"__wisp_proof_prompt"'), 1, out)
        self.assertEqual(out.count(b"__wisp_proof_start"), 1, out)

    def unchanged(self, before):
        script = ["false | true", 'echo "A $? ${PIPESTATUS[*]}"',
                  "false | true", 'echo "B $seen"', "(exit 7)",
                  'echo "C $? $seen"']
        got = []
        for hook in (False, True):
            sh = self.shell(before, hook=hook)
            out = []
            for line in script:
                text = self.run_line(sh, line).decode(errors="replace")
                out += [x for x in text.splitlines()
                        if x[:2] in ("A ", "B ", "C ")]
            got.append(out)
            sh.close()
        self.assertEqual(len(got[0]), 3, got)
        self.assertEqual(got[0], got[1])

    def test_status_and_a_string_prompt_command_behave_as_before(self):
        self.unchanged("PROMPT_COMMAND='seen=\"$? ${PIPESTATUS[*]}\"'")

    def test_status_and_an_array_prompt_command_behave_as_before(self):
        self.unchanged("PROMPT_COMMAND=('seen=\"$? ${PIPESTATUS[*]}\"' "
                       "'other=$?')")


@unittest.skipUnless(BASH and os.environ.get("STARSHIP_INIT"),
                     "needs bash 5.1 and STARSHIP_INIT, starship's bash init")
class Starship(RealBash):
    def shell(self, before="", after="", hook=True):
        init = os.environ["STARSHIP_INIT"]
        return super().shell(f". '{init}'\n{before}", after, hook)

    def test_the_hook_loaded_after_starship(self):
        sh = self.shell()
        self.assertTrue(self.proves(sh, "mkdir star"))
        self.assertFalse(self.proves(sh, "mkdir star"))
        self.assertFalse(self.proves(sh, "true | false"))
        self.assertTrue(self.proves(sh, "true"))
        out = self.run_line(sh, "false | true")
        out = self.run_line(sh, 'echo "S $? ${PIPESTATUS[*]}"')
        self.assertIn(b"S 0 1 0", out)


@unittest.skipUnless(os.path.isdir("/proc/self"), "needs /proc")
class ScriptedShell(Folders):
    """The gauntlet's rsh answers through the same reader."""

    def test_rsh_answers_like_bash(self):
        env = {"PATH": "/usr/bin:/bin", "TERM": "dumb",
               "GAUNTLET_ROOT": str(self.tmp / "work"), **self.env}
        sh = Pty([sys.executable, str(ROOT / "scripts" / "gauntlet" / "rsh")],
                 env, str(self.tmp / "work"))
        self.addCleanup(sh.close)
        sh.read(b"$ ")
        for line, ok in (("mkdir logs", True), ("mkdir logs", False),
                         ("rm logs", False), ("ls", True)):
            with self.subTest(line=line, ok=ok):
                shell = shell_proof.find(os.getpid(), self.env)
                req = shell_proof.ask(shell, line, self.env)
                sh.send(line + "\n")
                sh.read(b"$ ")
                self.assertEqual(proven(*shell_proof.read(req), line), ok)


class Finder(Folders):
    def proc(self, rows):
        root = self.tmp / "proc"
        shutil.rmtree(root, ignore_errors=True)
        for pid, comm, ppid, pgrp, tty, tpgid in rows:
            d = root / str(pid)
            d.mkdir(parents=True)
            fields = ["S", ppid, pgrp, pgrp, tty, tpgid, *[0] * 13, 555]
            (d / "stat").write_text(
                f"{pid} ({comm}) " + " ".join(map(str, fields)))
        return str(root)

    def hooked(self, pid, kind="bash", start=555):
        self.folder.mkdir(mode=0o700, exist_ok=True)
        (self.folder / f"{pid}.hook").write_text(f"{kind} {start}\n")

    def find(self, rows):
        return shell_proof.find(10, self.env, self.proc(rows))

    def test_one_bash_at_its_prompt(self):
        foot = (10, "foot", 1, 10, 0, -1)
        bash = (11, "bash", 10, 11, 5, 11)
        self.hooked(11)
        self.assertEqual(self.find([foot, bash]).pid, 11)
        for name, rows in {
                "another tab": [foot, bash, (12, "zsh", 10, 12, 6, 12)],
                "ssh in front": [foot, (11, "bash", 10, 11, 5, 12),
                                 (12, "ssh", 11, 12, 5, 12)],
                "no tab": [foot]}.items():
            with self.subTest(name):
                self.assertIsNone(self.find(rows))
        self.hooked(11, start=554)
        self.assertIsNone(self.find([foot, bash]))
        self.hooked(11)
        self.assertIsNone(self.find([foot, (11, "zsh", 10, 11, 5, 11)]))

    def test_a_folder_others_can_read_is_refused(self):
        rows = [(10, "foot", 1, 10, 0, -1), (11, "bash", 10, 11, 5, 11)]
        self.hooked(11)
        self.folder.chmod(0o755)
        self.assertIsNone(self.find(rows))

    def test_terminals_by_class_or_by_device(self):
        proc = self.proc([(10, "code", 1, 10, 0, -1),
                          (11, "bash", 10, 11, 5, 11),
                          (20, "editor", 1, 20, 0, -1)])
        for app, pid, want in (("foot", None, True), ("Alacritty", 20, True),
                               ("code", 10, True), ("editor", 20, False)):
            with self.subTest(app):
                self.assertEqual(shell_proof.is_terminal(app, pid, proc),
                                 want)


class Setup(Folders):
    def setUp(self):
        super().setUp()
        self.rc = self.tmp / "home" / ".bashrc"
        for p in (mock.patch.dict(os.environ,
                                  {"HOME": str(self.tmp / "home")}),
                  mock.patch.object(shell_proof, "_check_shell")):
            p.start()
            self.addCleanup(p.stop)

    def test_on_adds_one_line_and_off_restores_the_bytes(self):
        for before in (None, b"", b"a=1\n", b"a=1", b"x\n\n# caf\xc3\xa9\n",
                       b"\xff\r\n"):
            with self.subTest(before=before):
                self.rc.unlink(missing_ok=True)
                if before is not None:
                    self.rc.write_bytes(before)
                shell_proof.enable()
                once = self.rc.read_bytes()
                shell_proof.enable()
                self.assertEqual(self.rc.read_bytes(), once)
                self.assertEqual(once.count(b"# wisp-proof"), 1)
                self.assertIn("is on", shell_proof.status())
                shell_proof.disable()
                got = self.rc.read_bytes() if self.rc.exists() else None
                self.assertEqual(got, before)
                self.assertIn("is off", shell_proof.status())

    def test_a_line_for_a_moved_install_is_replaced(self):
        self.rc.write_text("a=1\n[ -f /old/wisp-proof.bash ] && . "
                           "/old/wisp-proof.bash # wisp-proof\n")
        shell_proof.enable()
        text = self.rc.read_text()
        self.assertNotIn("/old/", text)
        self.assertEqual(text.count("# wisp-proof"), 1)

    def test_lines_added_later_are_kept(self):
        self.rc.write_text("a=1")
        shell_proof.enable()
        with self.rc.open("a") as f:
            f.write("b=2\n# my own # wisp-proof note\n")
        shell_proof.disable()
        self.assertEqual(self.rc.read_text(),
                         "a=1\nb=2\n# my own # wisp-proof note\n")

    def test_a_link_is_edited_at_its_target(self):
        real = self.tmp / "dotfiles"
        real.write_text("a=1\n")
        real.chmod(0o600)
        self.rc.symlink_to(real)
        shell_proof.enable()
        self.assertTrue(self.rc.is_symlink())
        self.assertIn("# wisp-proof", real.read_text())
        self.assertEqual(real.stat().st_mode & 0o777, 0o600)
        shell_proof.disable()
        self.assertEqual(real.read_text(), "a=1\n")

    def test_a_failed_write_leaves_the_old_file_whole(self):
        self.rc.write_text("a=1\n")
        with mock.patch.object(os, "replace", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                shell_proof.enable()
        self.assertEqual(self.rc.read_text(), "a=1\n")
        self.assertEqual(os.listdir(self.tmp / "home"), [".bashrc"])


class OtherShells(unittest.TestCase):
    def test_another_login_shell_is_refused(self):
        with mock.patch.dict(os.environ, {"SHELL": "/usr/bin/zsh"}):
            with self.assertRaisesRegex(ValueError, "needs bash.*zsh"):
                shell_proof._check_shell()


class Fits(unittest.TestCase):
    def test_commands_that_do_what_was_asked(self):
        for line, goal in (
                ("mkdir reports", "make a folder called reports"),
                ("ls", "list the files in the current folder"),
                ("cat a.txt", "read a.txt"),
                ("wc -l a.txt", "count the lines in a.txt"),
                ("cat a.txt | wc -l", "count the lines in a.txt"),
                ("head -n 3 a.txt", "show the first 3 lines of a.txt"),
                ("grep needle a.txt", "search a.txt for the word needle"),
                ("pwd", "show the current directory"),
                ("rm draft.txt", "delete the draft"),
                ("rm a.txt b.txt", "delete a.txt and b.txt"),
                ("ls | wc -l", "count the files"),
                ("ls docs", "list the files in the docs folder"),
                ("grep TODO notes.txt", "find TODO in notes.txt"),
                ("date", "what time is it"),
                ("pwd", "where am I"),
                ("git status", "run git status")):
            with self.subTest(line=line, goal=goal):
                self.assertEqual(goal_words.command_misfit(line, goal), "")

    def test_commands_that_do_not(self):
        for line, goal in (
                ("echo done", "delete the draft"),
                ("rm a.txt", "read a.txt"),
                ("rm b.txt", "read a.txt"),
                ("cat a.txt", "count the lines in a.txt"),
                ("head -n 2 a.txt", "show the first 3 lines of a.txt"),
                ("cat a.txt", "show the first line of a.txt"),
                ("mkdir a; true", "make a folder called a"),
                ("mkdir a || true", "make a folder called a"),
                ("mkdir a &", "make a folder called a"),
                ("mkdir a\ntrue", "make a folder called a"),
                ("rm a.txt 2>/dev/null", "delete a.txt"),
                ("rm *.log", "delete the logs"),
                ("rm other.txt", "delete the draft"),
                ("rm a.log", "delete b.log"),
                ("rm -f a.txt", "delete a.txt"),
                ("rm a.txt", "do not delete a.txt"),
                ("rm a.txt", "delete a.txt and b.txt"),
                ("rm a.txt", "delete a.txt and email it"),
                ("cp -n a.txt b.txt", "copy a.txt to b.txt"),
                ("touch reports", "make a folder called reports"),
                ("mkdir Reports", "make a folder called reports"),
                ("grep -v needle a.txt", "search a.txt for needle"),
                ("wc -c a.txt", "count the lines in a.txt"),
                ("ls", "show the current directory"),
                ("git push", "run git status"),
                ("make x", "make a folder called x"),
                ("make -n", "run make"),
                ("true", "run true"),
                (":", "delete a.txt"),
                ("test -f a.txt", "read a.txt"),
                ("cp --help", "copy a.txt"),
                ("sudo rm a.txt", "delete a.txt"),
                ("frobnicate a.txt", "delete a.txt"),
                ("ls", "list the files in the docs folder"),
                ("ls", "list the running processes"),
                ("rm a.txt", "delete the first line of a.txt"),
                ("rm a.log", "delete all the logs in a.log"),
                ("pwd", "where is my report"),
                ("pwd", "what is in the current folder"),
                ("date", "what is the due date"),
                ("mkdir a", "make folders called a and b"),
                ("rm draft", "delete the draft and the notes"),
                ("cat a.txt", "show the third line of a.txt"),
                ("grep word a.txt", "search a.txt for the word needle"),
                ("wc -l a.txt", "count the errors in a.txt"),
                ("sort -u a.txt | wc -l", "count the lines in a.txt"),
                ("ls -a | wc -l", "count the files"),
                ("rm a.txt", "how do I delete a.txt"),
                ("rm a.txt", "restore a.txt, do delete it"),
                ("rm the", "delete the draft")):
            with self.subTest(line=line, goal=goal):
                self.assertNotEqual(goal_words.command_misfit(line, goal), "")


def step(tool, arg, result="KEY", **more):
    return {"tool": tool, "arg": arg, "result": result, **more}


class TypedLine(unittest.TestCase):
    def test_the_line_an_action_submits(self):
        typed = step("type_text", "mkdir ", "TYPED")
        for tool, arg, before, want in (
                ("key", "enter", [typed, step("type_text", "a")], "mkdir a"),
                ("type_text", "a\n", [typed], "mkdir a"),
                ("type_text", "a\nb", [typed], None),
                ("type_text", "a\n\n", [typed], None),
                ("key", "enter", [], None),
                ("key", "enter", [typed, step("key", "enter")], None),
                ("key", "enter", [typed, step("key", "ctrl+c")], None),
                ("key", "ctrl+m", [typed], "mkdir "),
                ("key", "ctrl+shift+v", [typed], None),
                ("type_text", "a", [typed], None),
                ("type_el", "#1 ls\n", [], "ls")):
            with self.subTest(tool=tool, arg=arg):
                self.assertEqual(
                    history.submitted_line(tool, arg, before), want)


class Cli(Folders):
    def wispd(self, *argv):
        env = dict(os.environ, HOME=str(self.tmp / "home"),
                   SHELL="/usr/bin/zsh")
        return subprocess.run([sys.executable, str(ROOT / "wispd"), *argv],
                              env=env, capture_output=True, text=True,
                              timeout=60)

    def test_status_off_and_a_refused_on(self):
        r = self.wispd("proof", "status", "shell")
        self.assertEqual((r.returncode, r.stdout.strip()),
                         (0, "shell proof is off."), r.stderr)
        r = self.wispd("proof", "on", "shell")
        self.assertEqual(r.returncode, 1)
        self.assertIn("needs bash", r.stderr)
        self.assertFalse((self.tmp / "home" / ".bashrc").exists())
        self.assertEqual(self.wispd("proof", "off", "shell").returncode, 0)


if __name__ == "__main__":
    unittest.main()
