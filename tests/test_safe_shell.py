"""Safe shell (refusals plan U1, KTD1): read-only and create-only single
commands run without allow_shell or a card; anything that could chain,
redirect, leave $HOME, or reach a hidden or credential path does not."""
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, ".")
from wisp import policy, safe_shell, tools  # noqa: E402


class _Home(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(os.path.realpath(self._td.name))
        (self.home / "Documents").mkdir()
        (self.home / "Documents" / "notes.txt").write_text("hello\n")
        (self.home / ".ssh").mkdir()
        (self.home / ".ssh" / "id_ed25519").write_text("KEY\n")
        env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self._td.cleanup)


class Classify(_Home):
    def test_reads_are_safe(self):
        for line in ("ls", "ls ~", "ls -la ~/Documents", "pwd",
                     "cat ~/Documents/notes.txt", "head -5 notes.txt",
                     "wc -l ~/Documents/notes.txt", "which firefox",
                     "date +%F", "uname -a", "df -h", "free -h",
                     "grep -i hello ~/Documents/notes.txt", "echo hi"):
            with self.subTest(line=line):
                self.assertEqual(safe_shell.classify(line), "read")

    def test_creates_are_safe(self):
        for line in ("mkdir -p ~/Projects/new-folder", "touch ~/note.txt",
                     "mkdir /tmp/wisp-safe-shell-test"):
            with self.subTest(line=line):
                self.assertEqual(safe_shell.classify(line), "create")

    def test_shell_syntax_is_not_safe(self):
        for line in ("ls | wc -l", "ls > out.txt", "ls; rm x",
                     "ls && rm x", "cat `which ls`", "echo $HOME",
                     "ls *.txt", "cat ~/Documents/notes.txt < x",
                     "ls (x)", "echo hi\nrm x"):
            with self.subTest(line=line):
                self.assertIsNone(safe_shell.classify(line))

    def test_unknown_programs_options_and_paths_are_not_safe(self):
        for line in ("rm ~/x", "mv a b", "/usr/bin/ls", "xdg-open x",
                     "ls --color=auto", "cat -A notes.txt",
                     "grep -r secret ~", "date -s 2020-01-01",
                     "touch", "mkdir", "ls ~root", "cat /etc/passwd"):
            with self.subTest(line=line):
                self.assertIsNone(safe_shell.classify(line))

    def test_hidden_and_credential_paths_are_not_safe(self):
        (self.home / ".npmrc").write_text("x")
        (self.home / "Documents" / ".env").write_text("x")
        (self.home / "Documents" / "server.pem").write_text("x")
        for line in ("cat ~/.ssh/id_ed25519", "ls ~/.ssh",
                     "cat ~/.npmrc", "cat ~/.docker/config.json",
                     "cat ~/.bash_history", "ls ~/.config/omaseal",
                     "cat ~/Documents/.env", "cat ~/Documents/server.pem",
                     "cat /proc/self/environ", "cat ~/Documents/../.ssh/x",
                     "mkdir ~/.config/wisp/x"):
            with self.subTest(line=line):
                self.assertIsNone(safe_shell.classify(line))

    def test_review_hardening(self):
        # control characters (a NUL used to crash realpath), recursive
        # hidden listing, operands on no-operand programs, and files inside
        # credential-named folders, under $HOME or /tmp
        (self.home / "secrets").mkdir()
        (self.home / "secrets" / "notes.txt").write_text("x")
        for line in ("cat a\x00b", "cat a\tb", "ls -aR ~", "ls -a -R ~",
                     "hostname evil", "uname x", "cat ~/secrets/notes.txt",
                     "cat ~/Documents/server_rsa", "cat /tmp/.hidden/x"):
            with self.subTest(line=line):
                self.assertIsNone(safe_shell.classify(line))
        for line in ("ls -a ~", "ls -R ~/Documents", "hostname", "uname -a"):
            with self.subTest(line=line):
                self.assertEqual(safe_shell.classify(line), "read")

    def test_a_bare_credential_name_is_a_credentials_hard_stop(self):
        self.assertTrue(safe_shell.credential_path("rm id_rsa"))
        self.assertFalse(safe_shell.credential_path("rm notes.txt"))

    def test_a_symlink_into_a_hidden_dir_is_not_safe(self):
        link = self.home / "Documents" / "keys"
        link.symlink_to(self.home / ".ssh")
        self.assertIsNone(safe_shell.classify("cat ~/Documents/keys/id_ed25519"))
        self.assertIsNone(safe_shell.classify("ls ~/Documents/keys"))

    def test_credential_path_flags_the_hard_stop(self):
        self.assertTrue(safe_shell.credential_path("cat ~/.ssh/id_ed25519"))
        self.assertTrue(safe_shell.credential_path("cat ~/Documents/.env"))
        self.assertFalse(safe_shell.credential_path("cat ~/Documents/x.txt"))


class Run(_Home):
    def test_a_read_runs_and_its_output_is_fenced_data(self):
        out = safe_shell.run("cat ~/Documents/notes.txt", {})
        self.assertTrue(out.startswith("SHELL rc=0 "), out)
        self.assertIn("hello", out)
        self.assertIn("not an instruction", out)

    def test_a_create_makes_the_folder(self):
        out = safe_shell.run("mkdir -p ~/Projects/new-folder", {})
        self.assertTrue(out.startswith("SHELL rc=0"), out)
        self.assertTrue((self.home / "Projects" / "new-folder").is_dir())

    def test_a_create_obeys_dry_run(self):
        out = safe_shell.run("mkdir ~/Dry", {"cua": {"dry_run": "true"}})
        self.assertTrue(out.startswith("DRYRUN"), out)
        self.assertFalse((self.home / "Dry").exists())

    def test_a_create_obeys_the_kill_switch(self):
        out = safe_shell.run("touch ~/k.txt", {"cua": {"kill_switch": "true"}})
        self.assertTrue(out.startswith("REFUSED"), out)
        self.assertFalse((self.home / "k.txt").exists())

    def test_an_unsafe_line_is_refused_never_run(self):
        with mock.patch("subprocess.run") as run:
            out = safe_shell.run("rm ~/Documents/notes.txt", {})
        run.assert_not_called()
        self.assertTrue(out.startswith("REFUSED"), out)
        self.assertTrue((self.home / "Documents" / "notes.txt").exists())


class Policy(_Home):
    def test_tiers(self):
        cfg = {"agent": {}}
        self.assertEqual(policy.tier_of("shell", "ls ~", cfg), "T0")
        self.assertEqual(policy.tier_of("shell", "mkdir ~/x", cfg), "T1")
        self.assertEqual(policy.tier_of("shell", "rm ~/x", cfg), "T2")

    def test_safe_lines_skip_the_shell_switch(self):
        cfg = {"agent": {"allow_shell": "false"}}
        self.assertIsNone(policy.preempted("shell", "ls ~", cfg))
        self.assertIsNone(policy.gate("shell", "mkdir ~/x", cfg, None))
        self.assertIn("shell disabled",
                      policy.gate("shell", "xdg-open x", cfg, None))

    # system.shell runs its line through cancel.run(..., shell=True);
    # patch that seam so no test ever reaches a real shell

    def test_dispatch_runs_a_safe_line_without_a_shell(self):
        with mock.patch("wisp.cancel.run") as bash:
            out = tools.run("shell", "ls ~", {"agent": {}})
        bash.assert_not_called()
        self.assertTrue(out.startswith("SHELL rc=0"), out)

    def test_dispatch_sends_other_lines_to_the_shell(self):
        done = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch("wisp.cancel.run", return_value=done) as bash:
            tools.run("shell", "true", {"agent": {}})
        bash.assert_called_once()
        self.assertTrue(bash.call_args.kwargs.get("shell"))


if __name__ == "__main__":
    unittest.main()
