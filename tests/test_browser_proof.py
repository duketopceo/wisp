#!/usr/bin/env python3
import os
import pathlib
import stat
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import browser_proof as B

FLAG_LINE = B.FLAG.encode() + b"\n"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = pathlib.Path(tmp.name)
        self.env = {"HOME": str(self.home)}
        self.conf = self.home / ".config" / "chromium-flags.conf"

    def put(self, data, mode=0o644):
        self.conf.parent.mkdir(parents=True, exist_ok=True)
        self.conf.write_bytes(data)
        self.conf.chmod(mode)


class TestRoundTrip(Base):
    CASES = (b"", b"--a\n", b"--a", b"# note\n\n--a\n--b", b"--a\r\n",
             b"\n\n", b"# --force-renderer-accessibility\n",
             b"--a # --force-renderer-accessibility\n", b"--x=\xff\n")

    def test_on_then_off_restores_the_file_byte_for_byte(self):
        for data in self.CASES:
            with self.subTest(data=data):
                self.put(data, 0o640)
                on = B.enable(self.env)
                self.assertEqual((on.ok, on.on, on.changed), (True,) * 3)
                after = self.conf.read_bytes()
                self.assertTrue(after.startswith(data))
                self.assertEqual(after.count(b"\n" + FLAG_LINE), 1)
                off = B.disable(self.env)
                self.assertEqual((off.ok, off.on, off.changed),
                                 (True, False, True))
                self.assertEqual(self.conf.read_bytes(), data)
                self.assertEqual(stat.S_IMODE(self.conf.stat().st_mode),
                                 0o640)

    def test_no_file_is_created_and_removed_again(self):
        self.assertTrue(B.enable(self.env).changed)
        self.assertTrue(self.conf.read_bytes().endswith(FLAG_LINE))
        self.assertEqual(stat.S_IMODE(self.conf.stat().st_mode), 0o644)
        self.assertTrue(B.disable(self.env).changed)
        self.assertFalse(self.conf.exists())
        self.assertEqual(list(self.conf.parent.iterdir()), [])

    def test_on_twice_adds_the_flag_once(self):
        self.put(b"--a\n")
        B.enable(self.env)
        once = self.conf.read_bytes()
        again = B.enable(self.env)
        self.assertEqual((again.ok, again.on, again.changed),
                         (True, True, False))
        self.assertEqual(self.conf.read_bytes(), once)

    def test_lines_added_afterwards_stay_on_their_own_lines(self):
        self.put(b"--a")
        B.enable(self.env)
        with open(self.conf, "ab") as f:
            f.write(b"--later\n")
        B.disable(self.env)
        self.assertEqual(self.conf.read_bytes(), b"--a\n--later\n")

    def test_a_new_file_the_user_added_to_is_kept(self):
        B.enable(self.env)
        with open(self.conf, "ab") as f:
            f.write(b"--later\n")
        B.disable(self.env)
        self.assertEqual(self.conf.read_bytes(), b"--later\n")


class TestNotOurs(Base):
    def test_a_flag_that_was_already_there_is_left_alone(self):
        for data in (FLAG_LINE, b"--a " + FLAG_LINE,
                     b"'" + B.FLAG.encode() + b"'", B.FLAG.encode() + b"=complete\n"):
            with self.subTest(data=data):
                self.put(data)
                self.assertFalse(B.enable(self.env).changed)
                off = B.disable(self.env)
                self.assertEqual((off.ok, off.on, off.changed),
                                 (True, True, False))
                self.assertEqual(self.conf.read_bytes(), data)

    def test_a_second_copy_of_the_flag_survives_off(self):
        B.enable(self.env)
        with open(self.conf, "ab") as f:
            f.write(FLAG_LINE)
        off = B.disable(self.env)
        self.assertEqual((off.on, off.changed), (True, True))
        self.assertEqual(self.conf.read_bytes(), FLAG_LINE)

    def test_off_works_after_the_line_endings_changed(self):
        for data in (b"", b"--a\n", b"--a"):
            with self.subTest(data=data):
                self.put(data)
                B.enable(self.env)
                self.put(self.conf.read_bytes().replace(b"\n", b"\r\n"))
                off = B.disable(self.env)
                self.assertEqual((off.changed, off.on), (True, False))
                self.assertEqual(self.conf.read_bytes(),
                                 data.replace(b"\n", b"\r\n"))

    def test_off_says_so_when_its_lines_were_edited(self):
        self.put(b"--a\n")
        B.enable(self.env)
        self.put(self.conf.read_bytes().replace(FLAG_LINE, b"\n" + FLAG_LINE))
        off = B.disable(self.env)
        self.assertEqual((off.ok, off.on, off.changed), (False, True, False))
        self.assertIn("were edited", off.message)

    def test_off_works_beside_a_line_that_cannot_be_parsed(self):
        B.enable(self.env)
        with open(self.conf, "ab") as f:
            f.write(b"--b='x\n")
        off = B.disable(self.env)
        self.assertEqual((off.ok, off.on, off.changed), (True, False, True))
        self.assertEqual(self.conf.read_bytes(), b"--b='x\n")

    def test_off_never_deletes_the_target_of_a_link(self):
        B.enable(self.env)
        real = self.home / "dot"
        self.conf.rename(real)
        self.conf.symlink_to(real)
        self.assertTrue(B.disable(self.env).changed)
        self.assertEqual(real.read_bytes(), b"")
        self.assertTrue(self.conf.is_symlink())

    def test_a_hard_linked_file_is_refused(self):
        self.put(b"--a\n")
        other = self.home / "dot"
        os.link(self.conf, other)
        on = B.enable(self.env)
        self.assertEqual((on.ok, on.changed), (False, False))
        self.assertTrue(self.conf.samefile(other))
        self.assertEqual(other.read_bytes(), b"--a\n")

    def test_the_last_mode_on_the_command_line_counts(self):
        flag = B.FLAG.encode()
        for data, want in ((flag + b"=basic\n", False),
                           (flag + b"=complete\n", True),
                           (flag + b"\n" + flag + b"=basic\n", False),
                           (flag + b"=basic\n" + flag + b"\n", True)):
            with self.subTest(data=data):
                self.put(data)
                self.assertIs(B.status(self.env).on, want)
                self.assertIs(B.enable(self.env).changed, not want)

    def test_the_messages_name_browsers_that_ignore_the_file(self):
        for got in (B.enable(self.env), B.status(self.env)):
            self.assertIn("Google Chrome", got.message)

    def test_off_with_no_file_does_nothing(self):
        off = B.disable(self.env)
        self.assertEqual((off.ok, off.on, off.changed), (True, False, False))
        self.assertFalse(self.conf.exists())


class TestFiles(Base):
    def test_xdg_config_home_wins_when_absolute(self):
        other = self.home / "cfg"
        env = dict(self.env, XDG_CONFIG_HOME=str(other))
        self.assertEqual(B.enable(env).path,
                         str(other / "chromium-flags.conf"))
        self.assertFalse(self.conf.exists())
        env["XDG_CONFIG_HOME"] = "relative"
        self.assertEqual(B.flags_path(env), self.conf)

    def test_a_link_is_edited_at_its_target(self):
        real = self.home / "dotfiles" / "flags"
        real.parent.mkdir()
        real.write_bytes(b"--a")
        real.chmod(0o600)
        self.conf.parent.mkdir()
        self.conf.symlink_to(real)
        B.enable(self.env)
        self.assertTrue(self.conf.is_symlink())
        self.assertIn(FLAG_LINE, real.read_bytes())
        B.disable(self.env)
        self.assertTrue(self.conf.is_symlink())
        self.assertEqual(real.read_bytes(), b"--a")
        self.assertEqual(stat.S_IMODE(real.stat().st_mode), 0o600)

    def test_a_failed_write_leaves_the_old_file_whole(self):
        self.put(b"--a\n")
        with mock.patch.object(B.os, "replace", side_effect=OSError("full")):
            r = B.enable(self.env)
        self.assertEqual((r.ok, r.changed), (False, False))
        self.assertIn("full", r.message)
        self.assertEqual(self.conf.read_bytes(), b"--a\n")
        self.assertEqual(os.listdir(self.conf.parent), [self.conf.name])

    def test_files_that_cannot_be_edited_are_refused(self):
        for data, mode in ((b"--a\n", 0o444), (b"--a='open\n", 0o644)):
            with self.subTest(data=data):
                self.conf.unlink(missing_ok=True)
                self.put(data, mode)
                r = B.enable(self.env)
                self.assertEqual((r.ok, r.changed), (False, False))
                self.assertEqual(self.conf.read_bytes(), data)

    def test_a_directory_in_the_way_is_an_error(self):
        self.conf.mkdir(parents=True)
        for call in (B.status, B.enable, B.disable):
            self.assertFalse(call(self.env).ok)


class TestStatus(Base):
    def test_status_says_set_or_not_and_to_restart(self):
        off = B.status(self.env)
        self.assertEqual((off.ok, off.on), (True, False))
        self.assertIn("not set", off.message)
        B.enable(self.env)
        on = B.status(self.env)
        self.assertEqual((on.on, on.changed), (True, False))
        self.assertIn("restarted", on.message)

    def test_the_cost_message_states_both_costs(self):
        self.assertIn("extra work", B.COST)
        self.assertIn("read page text", B.COST)

    def test_the_command_reaches_this_module(self):
        from wisp.cli import proof
        from wisp.cli.registry import CliError
        seen = []
        ctx = types.SimpleNamespace(
            emit=lambda data, text: seen.append(text) or 0)
        with mock.patch.dict(
                os.environ, {**self.env, "XDG_CONFIG_HOME": ""}):
            proof._run(ctx, "browser", "enable")
            self.assertTrue(B.status().on)
            self.assertIn(B.COST, seen[0])
            proof._run(ctx, "browser", "disable")
            self.assertFalse(B.status().on)
        bad = B.Result(False, False, False, "", "no")
        with mock.patch.object(B, "enable", return_value=bad):
            with self.assertRaises(CliError):
                proof._run(ctx, "browser", "enable")


if __name__ == "__main__":
    unittest.main()

class TestDomProof(unittest.TestCase):
    def setUp(self):
        from wisp import proof_core
        if proof_core.core_binary() is None:
            self.skipTest("wispd proof core binary is not built")

    def test_dom_proof_passes_and_requires_a_snapshot(self):
        dom = {"ready": True, "url": "https://example.test",
               "title": "Saved", "text": "Order saved"}
        got = B.prove_dom(dom, snapshot_id="obs-1", text="Order saved",
                          url="https://example.test")
        self.assertTrue(got["passed"], got)
        self.assertEqual(got["status"], "proven")
        self.assertEqual(got["snapshot_id"], "obs-1")
        bad = B.prove_dom(dom, snapshot_id="obs-2", text="Not there")
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["status"], "unproven")

    def test_missing_or_unready_dom_cannot_prove_a_browser_task(self):
        from wisp import proof_core
        obs = {"id": "obs-1", "source": "browser"}
        req = {"snapshot_id": "obs-1",
               "check": {"kind": "browser_dom", "text": "Saved"},
               "typed": [], "pending": [], "scrolled": False,
               "require_baseline": False}
        got = proof_core.verify(req, obs, None)
        self.assertFalse(got["passed"])
        self.assertIn("DOM evidence", got["reason"])
        unready = B.prove_dom({"ready": False, "text": "Saved"},
                              snapshot_id="obs-2", text="Saved")
        self.assertFalse(unready["passed"])
        self.assertIn("not ready", unready["reason"])

    def test_baseline_must_be_bound_and_show_a_change(self):
        base = {"ready": True, "url": "https://example.test",
                "title": "Inbox", "text": "Draft"}
        now = {"ready": True, "url": "https://example.test",
               "title": "Inbox", "text": "Draft Sent"}
        stale = B.prove_dom(now, snapshot_id="obs-2", baseline=base,
                            baseline_snapshot_id="obs-1", text="Draft")
        self.assertFalse(stale["passed"])
        self.assertIn("already true", stale["reason"])
        got = B.prove_dom(now, snapshot_id="obs-2", baseline=base,
                          baseline_snapshot_id="obs-1", text="Sent")
        self.assertTrue(got["passed"], got)
        with self.assertRaises(ValueError):
            B.prove_dom(now, snapshot_id="obs-2", baseline=base,
                        text="Sent")
