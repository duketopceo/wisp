#!/usr/bin/env python3
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import shorttmp              
from fakes import BinDir, FakeSystemctl              
from wisp import browser_proof, config, devreport, gauntlet as gmode, learn              

_spec = importlib.util.spec_from_file_location(
    "gauntlet_script", ROOT / "scripts" / "gauntlet.py")
G = importlib.util.module_from_spec(_spec)
sys.modules["gauntlet_script"] = G
_spec.loader.exec_module(G)
SB = G.sandbox
RSH = ROOT / "scripts" / "gauntlet" / "rsh"
KEY = "sk-eval-test-key"


class FakeProc:
    def __init__(self, pid):
        self.pid, self.terminated = pid, False

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.terminated = True


class FakeDesktop:

    def __init__(self):
        self.clients_, self.spawned, self.next_pid = [], [], 900000
        self.title = {"files": "Projects - Files", "browser": "Index",
                      "terminal": "rsh"}

    def spawn(self, argv, **kw):
        self.next_pid += 1
        app = ("browser" if "--user-data-dir" in " ".join(argv) else
               "files" if "nautilus" in argv[0] else "terminal")
        self.spawned.append({"argv": argv, "env": kw.get("env"),
                             "cwd": kw.get("cwd"), "app": app})
        self.clients_.append({
            "address": f"0x{self.next_pid:x}", "pid": self.next_pid,
            "class": {"browser": "chromium", "files": "org.gnome.Nautilus",
                      "terminal": "Alacritty"}[app],
            "title": self.title[app], "workspace": {"id": 91},
            "at": [0, 0], "size": [800, 600]})
        return FakeProc(self.next_pid)

    def sandbox(self, root):
        which = {"chromium": "/usr/bin/chromium",
                 "nautilus": "/usr/bin/nautilus",
                 "alacritty": "/usr/bin/alacritty"}.get
        return SB.Sandbox(root, spawn=self.spawn,
                          clients=lambda: list(self.clients_),
                          move=lambda a, w: None, focused=lambda: "",
                          which=which, killpg=lambda *a: None,
                          sleep=lambda s: None, tree=lambda p: {p},
                          base_env={"PATH": "/usr/bin", "OPENROUTER_API_KEY":
                                    KEY, "WAYLAND_DISPLAY": "wayland-1",
                                    "XDG_RUNTIME_DIR": "/run/user/1000",
                                    "HOME": "/home/owner"},
                          port=lambda: 9333)


class FakeDeps(G.Deps):

    def __init__(self, gdir, env=None, ollama=True, script=None):
        super().__init__(env if env is not None
                         else {"OPENROUTER_API_KEY": KEY,
                               "HOME": "/home/owner",
                               "XDG_RUNTIME_DIR": "/run/user/1000"},
                         clock=self._clock, sleep=lambda s: None)
        self.t = 0.0
        self.gdir = pathlib.Path(gdir)
        self.up = ollama
        self.script = script or (lambda goal, arm, n: {})
        self.desktop = FakeDesktop()
        self.daemon_env = None
        self.daemon_up = False
        self.cmds, self.runs, self.n = [], {}, 0
        self.crash_on_run = None
        self.skills_at_run = []

    def _clock(self):
        self.t += 0.01
        return self.t

    def ollama_up(self):
        return self.up

    def spawn_daemon(self, env, log_path):
        self.daemon_env = env
        self.daemon_up = True
        (self.gdir / "data" / "wisp" / "skills").mkdir(parents=True,
                                                       exist_ok=True)
        (self.gdir / "data" / "wisp" / "skills" / "seeded").mkdir(
            exist_ok=True)
        return FakeProc(12345)

    def alive(self):
        return self.daemon_up

    def make_sandbox(self, root):
        return self.desktop.sandbox(root)

    def screenshot(self, path):
        pathlib.Path(path).write_bytes(b"png")
        return True

    @property
    def data(self):
        return self.gdir / "data" / "wisp"

    def send(self, cmd):
        self.cmds.append(cmd)
        c = cmd["cmd"]
        if c == "dev" and cmd.get("op") == "on":
            return {"ok": True}
        if c == "dev":
            return {"ok": True, "run": self.runs.get("last", {})}
        if c == "dev_stop":
            return {"ok": True}
        if c == "dev_run":
            return self._dev_run(cmd)
        raise AssertionError(cmd)

    def _dev_run(self, cmd):
        if self.crash_on_run is not None\
                and self.n >= self.crash_on_run:
            raise self.crash_on_exc
        self.n += 1
        goal = pathlib.Path(cmd["path"]).read_text().strip()
        arm = pathlib.Path(cmd["profiles"][0]).stem
        run_id = f"20261101-00000{self.n}-ab"
        attempt = ("learn" if goal.startswith("learn how to") else
                   2 if self._seen(goal, arm) else 1)
        self.seen.add((goal, arm))
        spec = {"ok": True, "steps": 3, "usd": 0.1, **self.script(
            goal, arm, attempt)}
        skills = sorted(p.name for p in (self.data / "skills").iterdir())
        self.skills_at_run.append((arm, attempt, skills))
        if attempt == "learn":
            (self.data / "skills" / f"learned-{arm}").mkdir()
        turn = f"t{self.n}"
        spend = gmode.Spend(cmd["spend_file"], cmd["cap_usd"])
        remaining = spend.remaining()
        stop = gmode.task_stop_usd(
            gmode.load_profile(cmd["profiles"][0])[1])
        if remaining + 1e-9 < stop:
            self.runs["last"] = {"run_id": run_id, "running": False,
                                 "cap_stop": "spend cap: nothing left"}
            return {"ok": True, "run_id": run_id, "tasks": 1}
        spend.add(spec["usd"], "task")
        spend.add(0.002, "judge")
        row = {"run_id": run_id, "index": 0, "goal": goal, "turn": turn,
               "route": "act",
               "result": spec.get("result", "ACTED (3 steps): ok"),
               "engine": "v3",
               "clicks": spec.get("clicks"),
               "steps": [{"tool": "click", "arg": "x", "result": "ok",
                          "ms": 1}] * spec["steps"],
               "outcome": "success" if spec["ok"] else "incomplete",
               "judge": {"outcome": "success" if spec["ok"] else
                         "incomplete", "reason": "r", "cost_usd": 0.002},
               "cost": {"task_usd": spec["usd"], "judge_usd": 0.002,
                        "by_provider": {"openrouter": spec["usd"]}},
               "arm": arm, "model": "m", "provider": "openrouter"}
        d = self.data / "dev_runs"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{run_id}.jsonl").write_text(json.dumps(row) + "\n")
        reused = attempt == 2 and spec.get("reused", False)
        if reused:
            with (self.data / "trace.jsonl").open("a") as f:
                f.write(json.dumps({
                    "turn": turn, "step": "app_skill", "kind": "context",
                    "data": {"name": "learned", "matched_by": "window_class",
                             "chars": 120}}) + "\n")
        self.runs["last"] = {"run_id": run_id, "running": False}
        return {"ok": True, "run_id": run_id, "tasks": 1}

    seen: set

    def _seen(self, goal, arm):
        return (goal, arm) in self.seen


def case(cid, **kw):
    c = {"id": cid, "category": "files", "app": "files",
         "goal": f"open the {cid} folder", "setup": {},
         "check": {"type": "judge"}, "learnable": False, "held_out": False,
         "minimal_steps": 2}
    c.update(kw)
    return c


class Base(unittest.TestCase):
    def setUp(self):
        td = shorttmp.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = pathlib.Path(td.name)
        self.gdir = self.tmp / "gauntlet"
        self.bins = BinDir(self.tmp / "bin")
        self.sc = FakeSystemctl(self.bins, {"units": {
            "wispd.service": "active"}})
        p = mock.patch.dict(os.environ, {"PATH": str(self.bins.path)
                                         + os.pathsep + "/usr/bin"})
        p.start()
        self.addCleanup(p.stop)
        self.out = []

    def profiles(self, *names):
        return [(n, n, gmode.load_profile(n)[1]) for n in names]

    def deps(self, **kw):
        d = FakeDeps(self.gdir, **kw)
        d.seen = set()
        return d

    def run_g(self, cases, deps=None, profiles=("hybrid", "openrouter"),
              cap=10.0):
        deps = deps or self.deps()
        g = G.Gauntlet(cases, self.profiles(*profiles), self.gdir, cap,
                       deps, out=self.out.append)
        return g, g.run(), deps


class TestPreconditions(Base):
    def main(self, deps, *argv):
        cf = self.tmp / "cases.jsonl"
        cf.write_text(json.dumps(case("c1")) + "\n")
        return G.main(["--cases", str(cf), "--dir", str(self.gdir), *argv],
                      deps=deps, out=self.out.append)

    def test_without_the_eval_key_it_exits_2_before_stopping_anything(self):
        deps = self.deps(env={"HOME": "/home/owner"})
        self.assertEqual(self.main(deps), 2)
        self.assertEqual(self.sc.commands(), [])
        self.assertEqual(self.sc.state("wispd"), "active")
        self.assertIsNone(deps.daemon_env)
        self.assertTrue(any("orch" in line for line in self.out))

    def test_hybrid_needs_ollama_before_anything_is_stopped(self):
        deps = self.deps(ollama=False)
        self.assertEqual(self.main(deps), 2)
        self.assertEqual(self.sc.commands(), [])
        self.assertIsNone(deps.daemon_env)

    def test_openrouter_alone_does_not_need_ollama(self):
        deps = self.deps(ollama=False)
        self.assertEqual(self.main(deps, "--profiles", "openrouter"), 0)

    def test_bad_arguments_exit_2(self):
        deps = self.deps()
        for argv in (["--profiles", "nope"], ["--cap", "0"],
                     ["--only", "ghost"], ["--profiles", "hybrid,hybrid"]):
            self.assertEqual(self.main(deps, *argv), 2, argv)
        self.assertEqual(self.sc.commands(), [])


class TestServiceSlot(Base):
    def changes(self):
        return [c for c in self.sc.commands()
                if not c.startswith("is-active")]

    def test_a_clean_run_stops_then_restores_the_service(self):
        g, code, deps = self.run_g([case("c1")])
        self.assertEqual(code, 0, self.out)
        self.assertEqual(self.changes(),
                         ["stop wispd.service", "start wispd.service"])
        self.assertEqual(self.sc.state("wispd"), "active")
        self.assertEqual(self.sc.violations(), [])

    def test_a_crash_mid_run_still_restarts_the_user_service(self):
        deps = self.deps()
        deps.crash_on_run, deps.crash_on_exc = 1, RuntimeError("boom")
        g, code, _ = self.run_g([case("c1"), case("c2")], deps)
        self.assertEqual(code, 1)
        self.assertEqual(self.changes(),
                         ["stop wispd.service", "start wispd.service"])
        self.assertEqual(self.sc.state("wispd"), "active")
        self.assertIn("boom", g.stopped)
        self.assertTrue((g.rundir / "report.md").exists())

    def test_an_interrupt_restarts_it_too(self):
        deps = self.deps()
        deps.crash_on_run, deps.crash_on_exc = 0, KeyboardInterrupt()
        g, code, _ = self.run_g([case("c1")], deps)
        self.assertEqual(code, 1)
        self.assertEqual(g.stopped, "interrupted")
        self.assertEqual(self.sc.state("wispd"), "active")

    def test_a_service_that_was_off_stays_off(self):
        self.bins.configure("systemctl",
                            {"units": {"wispd.service": "inactive"}})
        (self.bins.path / "systemctl.state.json").unlink(missing_ok=True)
        self.run_g([case("c1")])
        self.assertEqual(self.changes(), [])
        self.assertEqual(self.sc.state("wispd"), "inactive")

    def test_a_failed_stop_still_restores_the_service(self):
        deps = self.deps()
        deps.systemctl = lambda *a: 124 if a[0] == "stop" else\
            G.Deps.systemctl(deps, *a)
        g, code, _ = self.run_g([case("c1")], deps)
        self.assertEqual(code, 1)
        self.assertIn("start wispd.service", self.changes())
        self.assertEqual(self.sc.state("wispd"), "active")
        self.assertIsNone(deps.daemon_env)

    def test_it_will_not_share_a_socket_with_a_live_daemon(self):
        deps = self.deps()
        deps.daemon_up = True
        g, code, _ = self.run_g([case("c1")], deps)
        self.assertEqual(code, 1)
        self.assertIsNone(deps.daemon_env)
        self.assertEqual(self.sc.state("wispd"), "active")


class TestIsolation(Base):
    def test_daemon_env_and_seeded_config_stay_under_the_gauntlet_dir(self):
        g, code, deps = self.run_g([case("c1")])
        env = deps.daemon_env
        for k in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME",
                  "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            self.assertTrue(env[k].startswith(str(self.gdir)), k)
        self.assertEqual(env["XDG_RUNTIME_DIR"], "/run/user/1000")
        self.assertEqual(env["OPENROUTER_API_KEY"], KEY)
        cfg = self.gdir / "config" / "wisp" / "config.toml"
        text = cfg.read_text()
        self.assertIn('key_env = "OPENROUTER_API_KEY"', text)
        self.assertNotIn("keyring://", text)
        self.assertEqual(cfg.stat().st_mode & 0o777, 0o600)

    def test_sandbox_children_see_no_key_and_a_throwaway_home(self):
        g, code, deps = self.run_g([case("c1", app="files"),
                                    case("c2", app="browser",
                                         category="browser"),
                                    case("c3", app="terminal",
                                         category="terminal")],
                                   profiles=("openrouter",))
        self.assertEqual(code, 0, self.out)
        spawned = deps.desktop.spawned
        self.assertEqual({s["app"] for s in spawned},
                         {"files", "browser", "terminal"})
        for s in spawned:
            env = s["env"]
            self.assertNotIn("OPENROUTER_API_KEY", env)
                                                                       
            self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"],
                             "unix:path=/nonexistent")
            self.assertTrue(env["HOME"].startswith(str(self.gdir)),
                            env["HOME"])
            self.assertFalse(any(KEY in v for v in env.values()))
            self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-1")
            self.assertTrue(s["cwd"].startswith(str(self.gdir)))
        term = next(s for s in spawned if s["app"] == "terminal")
        self.assertIn(str(RSH), term["argv"])
        self.assertTrue(term["env"]["GAUNTLET_ROOT"].startswith(
            str(self.gdir)))
                                                               
        self.assertTrue(term["env"]["GAUNTLET_LOG"].endswith("/rsh.log"))
        self.assertNotIn("workspace", term["env"]["GAUNTLET_LOG"])
        br = next(s for s in spawned if s["app"] == "browser")
        self.assertTrue(any(a.startswith("--user-data-dir=" + str(self.gdir))
                            for a in br["argv"]))

    def test_the_driver_registers_the_windows_it_spawned(self):
        g, code, deps = self.run_g([case("c1", also=["terminal"])],
                                   profiles=("openrouter",))
        run = next(c for c in deps.cmds if c["cmd"] == "dev_run")
        addrs = [c["address"] for c in deps.desktop.clients_]
        self.assertEqual(run["windows"], addrs)
        self.assertEqual(len(run["windows"]), 2)
        self.assertEqual(run["profiles"], [str(g.gdir / "profiles" / "openrouter.toml")])
        self.assertEqual(run["spend_file"], str(self.gdir / "spend.jsonl"))

    def test_scrubbed_env_drops_secrets_and_the_session_bus(self):
        env = SB.scrubbed_env(self.tmp / "h", {
            "PATH": "/usr/bin", "OPENROUTER_API_KEY": "x",
            "GITHUB_TOKEN": "y", "DBUS_SESSION_BUS_ADDRESS": "unix:z",
            "HOME": "/home/owner", "WAYLAND_DISPLAY": "wl"})
        self.assertEqual(set(env) & {"OPENROUTER_API_KEY",
                                     "GITHUB_TOKEN"}, set())
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"],
                         "unix:path=/nonexistent")
        self.assertEqual(env["HOME"], str(self.tmp / "h"))

    def test_sandbox_browser_runs_without_extensions(self):
                                                                     
                                                                        
        box = self.deps().desktop.sandbox(self.tmp / "sb")
        argv = box.command("browser", None, 9333)
        self.assertIn("--disable-extensions", argv)

    def test_both_arms_start_the_browser_with_the_same_arguments(self):
        deps = self.deps()
        self.run_g([case("c1", app="browser")], deps,
                   profiles=("hybrid", "openrouter"))
        argvs = [[x for x in s["argv"]
                  if not x.startswith("--remote-debugging-port=")]
                 for s in deps.desktop.spawned if s["app"] == "browser"]
        self.assertEqual(len(argvs), 2)
        self.assertEqual(argvs[0], argvs[1])
        self.assertIn(browser_proof.FLAG, argvs[0])

    def test_a_firefox_sandbox_gets_no_chromium_flag(self):
        box = SB.Sandbox(self.tmp / "sb", which=lambda n: (
            "/usr/bin/firefox" if n == "firefox" else None))
        self.assertNotIn(browser_proof.FLAG,
                         box.command("browser", None, 9333))
        self.assertEqual(box.browser_proof_flag(), "")

    def test_run_puts_the_owner_back_on_their_workspace(self):
        deps = self.deps()
        with mock.patch.object(G, "_active_workspace", return_value=7),\
                mock.patch.object(G, "_restore_workspace") as back:
            self.run_g([case("c1")], deps, profiles=("openrouter",))
        back.assert_called_with(7)

    def test_no_window_for_an_app_ends_the_attempt_not_the_run(self):
        deps = self.deps()
        deps.desktop.sandbox = lambda root: SB.Sandbox(
            root, spawn=lambda *a, **k: FakeProc(5), clients=lambda: [],
            move=lambda a, w: None, which=lambda n: "/usr/bin/" + n,
            killpg=lambda *a: None, sleep=lambda s: None,
            clock=iter(range(0, 1000, 10)).__next__, tree=lambda p: {p},
            window_timeout=1)
        g, code, _ = self.run_g([case("c1")], deps, profiles=("openrouter",))
        self.assertEqual(code, 0)
        self.assertIn("no window", g.attempts[0]["error"])


class TestRunRecord(Base):
    def test_the_report_and_meta_record_terminal_and_font(self):
        deps = self.deps()
        g, _, _ = self.run_g([case("c1")], deps, profiles=("openrouter",))
        self.assertIn("- terminal: alacritty, font: default",
                      (g.rundir / "report.md").read_text())
        meta = json.loads((g.rundir / "run.json").read_text())
        self.assertEqual(meta["terminal"],
                         {"name": "alacritty", "font": "default"})

    def test_meta_records_the_browser_flag(self):
        g, _, _ = self.run_g([case("c1")], self.deps(),
                             profiles=("openrouter",))
        meta = json.loads((g.rundir / "run.json").read_text())
        self.assertEqual(meta["browser_proof"], browser_proof.FLAG)

    def test_the_run_record_says_whether_shell_proof_was_on(self):
        for runtime, want in ((str(self.tmp), True), ("", False)):
            with self.subTest(runtime=runtime):
                deps = self.deps()
                deps.env["XDG_RUNTIME_DIR"] = runtime
                g, _, _ = self.run_g([case("c1")], deps,
                                     profiles=("openrouter",))
                meta = json.loads((g.rundir / "run.json").read_text())
                self.assertIs(meta["shell_proof"], want)

    def test_a_checkout_that_moved_during_the_run_has_no_commit(self):
        for after, want in (("abc", "abc"), ("def", ""), ("abc-dirty", "")):
            with mock.patch.object(G, "_commit", side_effect=["abc", after]):
                g, _, _ = self.run_g([case("c1")], self.deps(),
                                     profiles=("openrouter",))
            meta = json.loads((g.rundir / "run.json").read_text())
            self.assertEqual(meta["commit"], want)

    def test_the_run_id_is_written_once_a_case_starts(self):
        f = self.tmp / "rid"
        deps = self.deps()
        deps.env["WISP_GAUNTLET_RUN_ID_FILE"] = str(f)
        g, _, _ = self.run_g([case("c1")], deps, profiles=("openrouter",))
        self.assertEqual(f.read_text(), g.run_id + "\n")

    def test_no_run_id_when_no_case_started(self):
        f = self.tmp / "rid"
        deps = self.deps()
        deps.env["WISP_GAUNTLET_RUN_ID_FILE"] = str(f)
        self.run_g([], deps, profiles=("openrouter",))
        self.assertFalse(f.exists())


class TestChecksAndEvidence(Base):
    def test_a_title_check_passes_and_a_file_check_fails_with_evidence(self):
        cases = [
            case("c-title", check={"type": "title_regex",
                                   "pattern": "Projects", "app": "files"}),
            case("c-file", check={"type": "file_exists",
                                  "path": "final.txt",
                                  "absent": "draft.txt"},
                 setup={"files": {"draft.txt": "x"}})]
        g, code, deps = self.run_g(cases, profiles=("openrouter",))
        a_title, a_file = g.attempts
        self.assertTrue(a_title["passed"])
        self.assertTrue(a_title["success"])
        self.assertFalse(a_file["passed"])
        self.assertFalse(a_file["success"])                              
        for a in (a_title, a_file):
            ev = json.loads(pathlib.Path(a["evidence"]).read_text())
            self.assertEqual(ev["passed"], a["passed"])
            self.assertEqual(ev["case"], a["case"])
            self.assertTrue(pathlib.Path(ev["screenshot"]).exists())
        self.assertFalse(
            json.loads(pathlib.Path(a_file["evidence"]).read_text())
            ["detail"]["exists"])

    def test_baseline_refreshes_after_setup_retile_and_noop_does_not_pass(self):
        d = self.deps()
        box = d.desktop.sandbox(self.gdir / "sb")
        box.prepare({})
        term = box.start("terminal")
        box.start("files")
        d.desktop.clients_[0]["size"] = [420, 600]
        box.capture_baseline()
        self.assertEqual(term.start_geometry["size"], [420, 600])
        self.assertFalse(SB.evaluate({
            "type": "geometry_changed", "app": "terminal",
            "what": "size", "direction": "narrower"}, box)[0])
        d.desktop.clients_[0]["size"] = [390, 600]
        self.assertTrue(SB.evaluate({
            "type": "geometry_changed", "app": "terminal",
            "what": "size", "direction": "narrower"}, box)[0])
        box.close()

    def test_the_judge_decides_only_when_there_is_no_check(self):
        g, code, deps = self.run_g(
            [case("c1", check={"type": "judge"})], profiles=("openrouter",))
        self.assertIsNone(g.attempts[0]["passed"])
        self.assertTrue(g.attempts[0]["success"])
        deps2 = self.deps(script=lambda goal, arm, n: {"ok": False})
        g2, _, _ = self.run_g([case("c1")], deps2, profiles=("openrouter",))
        self.assertFalse(g2.attempts[0]["success"])

    def test_a_check_that_cannot_be_read_is_a_failed_check(self):
        box = self.deps().desktop.sandbox(self.gdir / "sb")
        box.prepare({})
        ok, detail = SB.evaluate({"type": "file_exists",
                                  "path": "../outside"}, box)
        self.assertFalse(ok)
        self.assertIn("error", detail)
        self.assertEqual(SB.evaluate({"type": "judge"}, box)[0], None)

    def test_rsh_log_and_window_checks(self):
        d = self.deps()
        box = d.desktop.sandbox(self.gdir / "sb")
        box.prepare({})
        (box.root / "rsh.log").write_text("ok\tls\nrefused\tcurl x\n")
        self.assertTrue(SB.evaluate({"type": "rsh_log",
                                     "pattern": "^ls"}, box)[0])
        self.assertFalse(SB.evaluate({"type": "rsh_log",
                                      "pattern": "^curl"}, box)[0])
        win = box.start("terminal")
        self.assertTrue(SB.evaluate({"type": "window_workspace",
                                     "app": "terminal", "workspace": 1},
                                    box)[0])
        self.assertFalse(SB.evaluate({"type": "window_workspace",
                                      "app": "terminal", "workspace": 2},
                                     box)[0])
                                                     
        self.assertTrue(SB.evaluate({"type": "window_workspace",
                                     "app": "terminal",
                                     "workspace": SB.SANDBOX_WS[0]},
                                    box)[0])
        self.assertFalse(SB.evaluate({"type": "geometry_changed",
                                      "app": "terminal", "what": "size"},
                                     box)[0])
        before = list(d.desktop.clients_[0]["size"])
        d.desktop.clients_[0]["size"] = [before[0] + 50, before[1]]
        self.assertTrue(SB.evaluate({"type": "geometry_changed",
                                     "app": "terminal", "what": "size",
                                     "direction": "wider"}, box)[0])
        self.assertFalse(SB.evaluate({"type": "geometry_changed",
                                      "app": "terminal", "what": "size",
                                      "direction": "narrower"}, box)[0])
        d.desktop.clients_[0]["size"] = [before[0] - 50, before[1]]
        self.assertTrue(SB.evaluate({"type": "geometry_changed",
                                     "app": "terminal", "what": "size",
                                     "direction": "narrower"}, box)[0])
        self.assertFalse(SB.evaluate({"type": "geometry_changed",
                                      "app": "terminal", "what": "size",
                                      "direction": "wider"}, box)[0])
        d.desktop.clients_[0]["size"] = [1200, 600]
        self.assertTrue(SB.evaluate({"type": "geometry_changed",
                                     "app": "terminal", "what": "size"},
                                    box)[0])
        self.assertEqual(win.cls, "Alacritty")
        box.close()


class TestSkillAccounting(Base):
    LEARN = dict(learnable=True, minimal_steps=2, skill_seed="nautilus")

    def one(self, r1, r2):
        def script(goal, arm, n):
            return {1: r1, 2: r2}.get(n, {})
        deps = self.deps(script=script)
        g, code, _ = self.run_g([case("c1", **self.LEARN)], deps,
                                profiles=("openrouter",))
        self.assertEqual(code, 0, self.out)
        return g, deps

    def test_a_better_run_2_that_reuses_the_skill_is_a_win(self):
        g, deps = self.one({"ok": False, "steps": 6},
                           {"ok": True, "steps": 3, "reused": True})
        sk = g.attempts[0]["skill"]
        self.assertEqual(sk, {"eligible": True, "win": True,
                              "reason": "won"})
        self.assertEqual(g.summary()["openrouter"]["skill_wins"], 1)
        self.assertEqual(g.attempts[0]["skills_saved"],
                         ["learned-openrouter"])
                                                   
        self.assertEqual([a["n"] for a in g.attempts], [1, "learn", 2])
        learn_cmd = [c for c in deps.cmds if c["cmd"] == "dev_run"][1]
        text = pathlib.Path(learn_cmd["path"]).read_text()
        self.assertTrue(text.startswith("learn how to "))

    def test_an_equal_run_2_is_not_a_win(self):
        g, _ = self.one({"ok": True, "steps": 5},
                        {"ok": True, "steps": 5, "reused": True})
        sk = g.attempts[0]["skill"]
        self.assertTrue(sk["eligible"])
        self.assertFalse(sk["win"])
        self.assertEqual(sk["reason"], "no improvement")

    def test_a_better_run_2_that_never_reused_the_skill_is_not_a_win(self):
        g, _ = self.one({"ok": False, "steps": 6},
                        {"ok": True, "steps": 3, "reused": False})
        self.assertEqual(g.attempts[0]["skill"]["reason"],
                         "skill not reused")

    def test_a_run_1_at_minimal_steps_is_left_out_of_the_tally(self):
        g, _ = self.one({"ok": True, "steps": 2},
                        {"ok": True, "steps": 1, "reused": True})
        sk = g.attempts[0]["skill"]
        self.assertEqual((sk["eligible"], sk["win"], sk["reason"]),
                         (False, False, "no headroom"))
        t = g.summary()["openrouter"]
        self.assertEqual((t["skill_eligible"], t["skill_wins"],
                          t["skill_excluded"]), (0, 0, 1))

    def test_pass_or_fail_is_run_1s_check_alone(self):
        g, _ = self.one({"ok": False, "steps": 6},
                        {"ok": True, "steps": 3, "reused": True})
        t = g.summary()["openrouter"]
        self.assertEqual(t["tuning"], [0, 1])                            

    def test_one_arms_saved_skill_is_gone_before_the_next_arm(self):
        g, _, deps = self.run_g([case("c1", **self.LEARN)],
                                self.deps(),
                                profiles=("hybrid", "openrouter"))
        runs = {(arm, n): sk for arm, n, sk in deps.skills_at_run}
        self.assertEqual(runs[("hybrid", 2)], ["learned-hybrid", "seeded"])
        self.assertEqual(runs[("openrouter", 1)], ["seeded"])

    def test_skill_outcome_is_pure(self):
        c = {"learnable": True, "minimal_steps": 2}
        r = lambda ok, st: {"success": ok, "steps": st}               
        self.assertTrue(G.skill_outcome(c, r(True, 5), r(True, 4),
                                        True)["win"])
        self.assertFalse(G.skill_outcome(c, r(True, 5), r(True, 4),
                                         False)["win"])
        self.assertFalse(G.skill_outcome(
            {"learnable": False, "minimal_steps": 2}, r(False, 5),
            r(True, 1), True)["eligible"])


class TestCapAndReport(Base):
    def test_with_the_cap_nearly_spent_both_arms_stop_at_the_same_case(self):
        script = lambda goal, arm, n: {"usd": 0.3}                  
        deps = self.deps(script=script)
        cases = [case("c1"), case("c2"), case("c3")]
                                                                         
        g, code, _ = self.run_g(cases, deps, cap=1.0)
        self.assertEqual(code, 0)
        per_arm = {arm: [a["case"] for a in g.attempts if a["arm"] == arm]
                   for arm in ("hybrid", "openrouter")}
        self.assertEqual(per_arm["hybrid"], ["c1"])
        self.assertEqual(per_arm["hybrid"], per_arm["openrouter"])
        self.assertIn("spend cap", g.stopped)
        self.assertIn("c2", g.stopped)
                                                             
        self.assertAlmostEqual(
            gmode.Spend(self.gdir / "spend.jsonl", 1.0).total(), 0.604,
            places=3)

    def test_a_cap_trip_inside_a_case_leaves_that_case_unscored(self):
                                                                    
        script = lambda goal, arm, n: {                              
            "usd": 0.9 if arm == "hybrid" else 0.1}
        g, code, _ = self.run_g([case("c1"), case("c2")],
                                self.deps(script=script), cap=1.0)
        self.assertEqual(code, 0)
        self.assertIn("spend cap", g.stopped)
        self.assertEqual(g.partial_cases(), ["c1"])
        sm = g.summary()
        self.assertEqual(sm["hybrid"]["tuning"], [0, 0])
        self.assertEqual(sm["openrouter"]["tuning"], [0, 0])
        self.assertIn("not scored (not every arm ran it): c1",
                      (g.rundir / "report.md").read_text())

    def test_the_report_ranks_tuning_failures_and_lists_spend_per_arm(self):
        def script(goal, arm, n):
            return {"ok": "tune-ok" in goal or "held" in goal and
                    arm == "openrouter"}
        cases = [case("tune-ok"), case("tune-bad-1"), case("tune-bad-2"),
                 case("held", held_out=True)]
        g, code, deps = self.run_g(cases, self.deps(script=script))
        ranked = g.ranked_failures()
        self.assertEqual(ranked[0][1].__len__(), 4)                     
        flat = {a["case"] for _c, items in ranked for a in items}
        self.assertEqual(flat, {"tune-bad-1", "tune-bad-2"})                
        sm = g.summary()
        self.assertEqual(sm["hybrid"]["tuning"], [1, 3])
        self.assertEqual(sm["hybrid"]["held_out"], [0, 1])
        self.assertEqual(sm["openrouter"]["held_out"], [1, 1])
        text = (g.rundir / "report.md").read_text()
        self.assertIn("| hybrid |", text)
        self.assertIn("| openrouter |", text)
        self.assertIn("openrouter $", text)                              
        self.assertIn(f"wispd dev review --data-dir {g.data} {g.run_id}",
                      text)
        self.assertIn(f"wispd dev import-labels {g.data}", text)
        self.assertNotIn("XDG_DATA_HOME=", text)                          

    def test_the_merged_run_store_reports_with_named_arms(self):
        g, code, deps = self.run_g([case("c1"), case("c2")])
        for obj, name, val in (
                (config, "DATA_DIR", g.data),
                (config, "DECISIONS", g.data / "decisions.jsonl"),
                (learn, "LABELS_FILE", g.data / "labels.jsonl")):
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)
        run = devreport.build(g.run_id)["runs"][0]
        self.assertEqual(sorted(run["arms"]), ["hybrid", "openrouter"])
        self.assertEqual(len(run["pairs"]), 2)

    def test_a_spend_stop_inside_the_daemon_ends_the_run(self):
        spend = gmode.Spend(self.gdir / "spend.jsonl", 10.0)
        spend.add(9.9, "task")
        g, code, _ = self.run_g([case("c1")], profiles=("openrouter",))
        self.assertEqual(code, 0)
        self.assertIn("spend cap", g.stopped)
        self.assertTrue((g.rundir / "report.md").exists())


class TestEngineArms(Base):
    ARMS = ("hybrid", "openrouter")

    def test_both_arms_run_the_same_cases_and_take_turns_going_first(self):
        g, code, _ = self.run_g([case("c1"), case("c2")],
                                profiles=self.ARMS)
        self.assertEqual(code, 0, self.out)
        self.assertEqual([(a["case"], a["arm"]) for a in g.attempts],
                         [("c1", "hybrid"), ("c1", "openrouter"),
                          ("c2", "openrouter"), ("c2", "hybrid")])
        self.assertEqual(g.partial_cases(), [])

    def test_repeats_alternate_the_first_arm(self):
        g = G.Gauntlet([case("c1")], self.profiles(*self.ARMS), self.gdir,
                       10.0, self.deps(), out=self.out.append, repeats=2)
        self.assertEqual(g.run(), 0)
        self.assertEqual([(a["rep"], a["arm"]) for a in g.attempts],
                         [(1, "hybrid"), (1, "openrouter"),
                          (2, "openrouter"), (2, "hybrid")])

    def test_only_a_claimed_success_that_failed_its_check_is_a_false_done(
            self):
        cases = [case("lied", check={"type": "title_regex",
                                     "pattern": "Never"}),
                 case("honest", check={"type": "title_regex",
                                       "pattern": "Never"}),
                 case("held", held_out=True,
                      check={"type": "title_regex", "pattern": "Never"}),
                 case("good", check={"type": "title_regex",
                                     "pattern": "Projects"})]

        def script(goal, arm, n):
            return {"result": "ACTED (3 steps): I could not confirm that "
                              "worked \u2014 no change."}\
                if "honest" in goal else {}
        g, code, _ = self.run_g(cases, self.deps(script=script),
                                profiles=self.ARMS)
        self.assertEqual(code, 0, self.out)
        got = {a["case"]: a["false_done"] for a in g.attempts}
        self.assertEqual(got, {"lied": True, "honest": False,
                               "held": True, "good": False})
        t = g.summary()["hybrid"]
        self.assertEqual((t["false_done"], t["false_done_held_out"]),
                         (1, 1))
        text = (g.rundir / "report.md").read_text()
        self.assertIn("| false done tuning | false done held-out |", text)
        self.assertIn("| hybrid | v3 | 1/3 (33%) | 0/1 (0%) | 1/3 (33%) |"
                      " 1/1 (100%) |", text)

    def test_the_effective_engine_and_would_refuse_clicks_are_recorded(self):
        script = lambda goal, arm, n: {
            "clicks": {"checked": 4, "would_refuse": 3, "unknown": 0,
                       "no_table": 2}}
        g, _, _ = self.run_g([case("c1")], self.deps(script=script),
                             profiles=self.ARMS)
        self.assertEqual({a["arm"]: a["engine"] for a in g.attempts},
                         {"hybrid": "v3", "openrouter": "v3"})
        ev = json.loads(pathlib.Path(g.attempts[0]["evidence"]).read_text())
        self.assertEqual(ev["engine"], "v3")
        self.assertEqual(ev["clicks"]["would_refuse"], 3)
        self.assertIn("hybrid: 3 of 4 checked clicks would be refused in "
                      "live use (2 with an empty element table, 0 unknown)",
                      (g.rundir / "report.md").read_text())

    def test_an_unjudged_run_is_not_a_false_done(self):
        row = {"outcome": "success", "result": "ACTED (1 steps): ok",
               "judge": {"outcome": "unjudged"}}
        self.assertFalse(gmode.false_done(row, None))
        self.assertTrue(gmode.false_done(row, False))
        self.assertFalse(gmode.false_done(row, True))
        row["judge"]["outcome"] = "incomplete"
        self.assertTrue(gmode.false_done(row, None))
        for outcome in ("stopped", "incomplete"):
            self.assertFalse(gmode.false_done(
                dict(row, outcome=outcome, result="SKIP (x)"), False))

    def test_a_failure_in_the_models_own_words_is_not_a_false_done(self):
        for text, admits in (
                ("I couldn't find the folder.", True),
                ("I couldn\u2019t find the folder.", True),
                ("I was unable to open it.", True),
                ("The page failed to load.", True),
                ("Done. Would you like me to close it?", False),
                ("Opened the folder.", False)):
            row = {"outcome": "success", "judge": None,
                   "result": f"ACTED (2 steps): {text}"}
            self.assertEqual(gmode.false_done(row, False), not admits, text)

    def test_every_disputed_claim_is_printed_for_a_hand_check(self):
        check = {"type": "title_regex", "pattern": "Never"}
        script = lambda goal, arm, n: {
            "result": "ACTED (3 steps): I couldn't\nfind it"
            if "honest" in goal else "ACTED (3 steps): opened it"}
        g, _, _ = self.run_g([case("lied", check=check),
                              case("honest", check=check)],
                             self.deps(script=script), profiles=("hybrid",))
        text = (g.rundir / "report.md").read_text()
        self.assertIn("- lied [hybrid] r1, false done: ACTED (3 steps): "
                      "opened it", text)
        self.assertIn("- honest [hybrid] r1, admitted: ACTED (3 steps): "
                      "I couldn't find it", text)

    def test_a_cap_stop_in_a_later_repeat_scores_only_matched_repeats(self):
        g = G.Gauntlet([case("c1")], self.profiles(*self.ARMS), self.gdir,
                       10.0, self.deps(), out=self.out.append, repeats=2)
        base = {"case": "c1", "n": 1, "success": True, "usd": 0.1,
                "row": None, "engine": "v3", "false_done": False,
                "clicks": {"checked": 1, "would_refuse": 1}}
        g.attempts = [dict(base, arm="hybrid", rep=1),
                      dict(base, arm="openrouter", rep=1),
                      dict(base, arm="openrouter", rep=2)]
        sm = g.summary()
        self.assertEqual(sm["hybrid"]["tuning"], [1, 1])
        self.assertEqual(sm["openrouter"]["tuning"], [1, 1])
        self.assertEqual({r["arm"]: r["runs"] for r in g.case_stats()},
                         {"hybrid": 1, "openrouter": 1})
        text = g.render()
        self.assertIn("not scored (not every arm ran it): c1 repeat 2", text)
        self.assertIn("openrouter: 1 of 1 checked", text)


class TestRestrictedShell(unittest.TestCase):
    def setUp(self):
        td = shorttmp.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = pathlib.Path(td.name)
        (self.root / "a.txt").write_text("hello\n")
        (self.root / "victim.txt").write_text("keep")

    def rsh(self, line, stdin=None):
        env = {"PATH": "/usr/bin:/bin", "GAUNTLET_ROOT": str(self.root),
               "OPENROUTER_API_KEY": KEY}
        return subprocess.run([sys.executable, str(RSH), "-c", line]
                              if stdin is None else
                              [sys.executable, str(RSH)],
                              input=stdin, capture_output=True, text=True,
                              cwd=self.root, env=env, timeout=30)

    def test_it_runs_ls_and_refuses_curl_env_rm_and_git_push(self):
        r = self.rsh("ls")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("a.txt", r.stdout)
        for bad in ("curl https://example.com", "env", "rm victim.txt",
                    "git push", "sh -c ls", "python3 -c 1", "sudo ls"):
            r = self.rsh(bad)
            self.assertEqual(r.returncode, 126, bad)
            self.assertIn("refused", r.stdout, bad)
        self.assertTrue((self.root / "victim.txt").exists())

    def test_shell_syntax_cannot_chain_or_write(self):
        for bad in ("ls; rm victim.txt", "ls && rm victim.txt",
                    "ls | cat", "echo x > pwned", "ls $(id)", "ls `id`",
                    "cat a.txt >> victim.txt", "ls *", "echo $HOME"):
            r = self.rsh(bad)
            self.assertEqual(r.returncode, 126, bad)
        self.assertFalse((self.root / "pwned").exists())
        self.assertEqual((self.root / "victim.txt").read_text(), "keep")

    def test_paths_stay_inside_the_sandbox(self):
        self.assertEqual(self.rsh("cat a.txt").returncode, 0)
        for bad in ("cat /etc/passwd", "cat ../x", "ls /",
                    "ls /home", "head -n 1 /etc/hostname"):
            self.assertEqual(self.rsh(bad).returncode, 126, bad)
        (self.root / "link").symlink_to("/etc")
        self.assertEqual(self.rsh("ls link").returncode, 126)

    def test_option_abbreviations_and_attached_values_cannot_read_outside(self):
        (self.root / "list0").write_bytes(b"a.txt\0")
        for bad in ("wc --files0=list0", "wc --files0-from=list0",
                    "file -f/etc/hostname", "file a.txt", "du -a",
                    "du --exclude-from=/etc/hostname", "ls --color=always",
                    "tail -f a.txt", "cat --number a.txt", "cat ''", "head -n1 a.txt "
                    "--files0=x", "ls -o"):
            self.assertEqual(self.rsh(bad).returncode, 126, bad)
        for good in ("ls -la", "wc -l a.txt", "head -n 1 a.txt",
                     "cat -n a.txt", "tail -n 1 a.txt", "ls -R"):
            self.assertEqual(self.rsh(good).returncode, 0, good)

    def test_it_never_hands_over_the_environment(self):
        for line in ("echo hi", "date +%Y", "pwd", "whoami"):
            self.assertEqual(self.rsh(line).returncode, 0, line)
        self.assertEqual(self.rsh("date -s 1999-01-01").returncode, 126)

    def test_the_log_records_every_line_and_verdict(self):
        self.rsh("ls")
        self.rsh("curl x")
        rows = [ln.split("\t") for ln in
                (self.root / "rsh.log").read_text().splitlines()]
        self.assertEqual(rows, [["ok", "ls"], ["refused", "curl x"]])

    def test_the_log_goes_to_gauntlet_log_when_set(self):
                                                                       
                                                                    
        elsewhere = self.root.parent / (self.root.name + "-log")
        self.addCleanup(lambda: elsewhere.unlink(missing_ok=True))
        env = {"PATH": "/usr/bin:/bin", "GAUNTLET_ROOT": str(self.root),
               "GAUNTLET_LOG": str(elsewhere)}
        subprocess.run([sys.executable, str(RSH), "-c", "ls"], env=env,
                       cwd=self.root, capture_output=True, timeout=30)
        self.assertEqual(elsewhere.read_text(), "ok\tls\n")
        self.assertFalse((self.root / "rsh.log").exists())

    def test_interactive_mode_reads_lines_until_exit(self):
        r = self.rsh(None, stdin="ls\ncurl x\ncd nowhere\nexit\nls\n")
        self.assertEqual(r.returncode, 0)
        self.assertIn("a.txt", r.stdout)
        self.assertIn("refused", r.stdout)
        log = (self.root / "rsh.log").read_text().splitlines()
        self.assertEqual(len(log), 3)                                 

    def test_cd_stays_inside_and_changes_the_working_directory(self):
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b.txt").write_text("b")
        r = self.rsh(None, stdin="cd sub\nls\ncd ..\ncd ..\nexit\n")
        self.assertIn("b.txt", r.stdout)
        self.assertIn("refused", r.stdout)                               


LIVE = "LIVE_SIG"
ISO_STATE = {"HYPRLAND_INSTANCE_SIGNATURE": "ISO_SIG",
             "WAYLAND_DISPLAY": "wayland-iso",
             "XDG_RUNTIME_DIR": "/run/user/1000/wisp-iso-x",
             "DBUS_SESSION_BUS_ADDRESS": "unix:path=/iso/bus",
             "WISP_ISOLATED_SESSION": "1",
             "WISP_ISOLATED_STATE": "/tmp/iso-state",
             "WISP_LIVE_SIGNATURE": LIVE}


class TestIsolatedSession(Base):

    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {
            "HYPRLAND_INSTANCE_SIGNATURE": LIVE,
            "WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"})
        p.start()
        self.addCleanup(p.stop)
        self.envfile = self.tmp / "isolated.env"
        G.isolated.write_env_file(self.envfile, ISO_STATE)
        self.canaries = []

    def deps(self, canary=(True, "ok"), **kw):
        d = super().deps(env={"OPENROUTER_API_KEY": KEY,
                              "HOME": "/home/owner",
                              "DISPLAY": ":0",
                              "XDG_RUNTIME_DIR": "/run/user/1000",
                              "WAYLAND_DISPLAY": "wayland-1",
                              "HYPRLAND_INSTANCE_SIGNATURE": LIVE,
                              "DBUS_SESSION_BUS_ADDRESS":
                                  "unix:path=/run/user/1000/bus"}, **kw)
        d.canary = lambda: (self.canaries.append(1) or canary)
        return d

    def main(self, deps, *argv, envfile=None):
        cf = self.tmp / "cases.jsonl"
        cf.write_text(json.dumps(case("c1")) + "\n")
        return G.main(["--cases", str(cf), "--dir", str(self.gdir),
                       "--profiles", "openrouter", "--session",
                       "isolated", "--isolated-env",
                       str(envfile or self.envfile), *argv],
                      deps=deps, out=self.out.append)

    def test_daemon_env_carries_the_instance_and_no_display(self):
        deps = self.deps()
        self.assertEqual(self.main(deps), 0, self.out)
        env = deps.daemon_env
        self.assertEqual(env["HYPRLAND_INSTANCE_SIGNATURE"], "ISO_SIG")
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-iso")
        self.assertEqual(env["XDG_RUNTIME_DIR"],
                         "/run/user/1000/wisp-iso-x")
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"],
                         "unix:path=/iso/bus")
        self.assertNotIn("DISPLAY", env)
        self.assertEqual(env["OPENROUTER_API_KEY"], KEY)
        self.assertTrue(env["HOME"].startswith(str(self.gdir)))

    def test_systemctl_is_never_called(self):
        deps = self.deps()
        self.assertEqual(self.main(deps), 0, self.out)
        self.assertEqual(self.sc.commands(), [])
        self.assertEqual(self.sc.state("wispd"), "active")

    def test_dev_run_carries_the_isolated_grant(self):
        deps = self.deps()
        self.main(deps)
        runs = [c for c in deps.cmds if c["cmd"] == "dev_run"]
        self.assertTrue(runs)
        self.assertTrue(all(c["isolated"] is True for c in runs))

    def test_a_failed_canary_stops_before_any_case_with_exit_2(self):
        deps = self.deps(canary=(False, "the LIVE cursor moved"))
        self.assertEqual(self.main(deps), 2)
        self.assertEqual(self.canaries, [1])
        self.assertEqual(deps.cmds, [])                                 
        self.assertIsNone(deps.daemon_env)
        self.assertEqual(self.sc.commands(), [])
        self.assertTrue(any("canary failed" in l for l in self.out))

    def test_the_canary_runs_once_before_the_first_case(self):
        deps = self.deps()
        self.main(deps)
        self.assertEqual(self.canaries, [1])

    def test_without_the_env_file_it_refuses_and_names_start(self):
        deps = self.deps()
        self.assertEqual(self.main(deps, envfile=self.tmp / "none.env"), 2)
        self.assertTrue(any("scripts/isolated_session.py start" in l
                            for l in self.out), self.out)
        self.assertEqual(self.sc.commands(), [])
        self.assertIsNone(deps.daemon_env)

    def test_it_refuses_a_target_that_equals_the_live_signature(self):
        G.isolated.write_env_file(self.envfile, {
            **ISO_STATE, "HYPRLAND_INSTANCE_SIGNATURE": LIVE})
        deps = self.deps()
        self.assertEqual(self.main(deps), 2)
        self.assertTrue(any("equals the live" in l for l in self.out))
        self.assertIsNone(deps.daemon_env)

    def test_the_process_env_is_restored_after_the_run(self):
        before = dict(os.environ)
        self.main(self.deps())
        self.assertEqual(dict(os.environ), before)

    def test_live_runs_do_not_ask_for_isolation(self):
        deps = self.deps()
        cf = self.tmp / "cases.jsonl"
        cf.write_text(json.dumps(case("c1")) + "\n")
        G.main(["--cases", str(cf), "--dir", str(self.gdir),
                "--profiles", "openrouter"], deps=deps, out=self.out.append)
        runs = [c for c in deps.cmds if c["cmd"] == "dev_run"]
        self.assertTrue(runs)
        self.assertTrue(all("isolated" not in c for c in runs))
        self.assertEqual(deps.daemon_env["XDG_RUNTIME_DIR"],
                         "/run/user/1000")
        self.assertIn("start wispd.service", self.sc.commands())

    def test_real_deps_point_the_socket_sandbox_and_grim_at_the_instance(self):
        d = G.Deps(env={"DISPLAY": ":0", "PATH": "/usr/bin",
                        "XDG_RUNTIME_DIR": "/run/user/1000",
                        "WAYLAND_DISPLAY": "wayland-1"}, iso=ISO_STATE)
        self.assertEqual(str(d.sock_file()),
                         "/run/user/1000/wisp-iso-x/wisp/wispd.sock")
        box = d.make_sandbox(self.tmp / "sb")
        self.assertEqual(box.dbus, "unix:path=/iso/bus")
        env = SB.scrubbed_env(self.tmp / "h", box.base_env, box.dbus)
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-iso")
        self.assertEqual(env["XDG_RUNTIME_DIR"],
                         "/run/user/1000/wisp-iso-x")
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"],
                         "unix:path=/iso/bus")
        self.assertNotIn("DISPLAY", env)
        self.assertIsNone(G.Deps(env={}).sock_file())

    def test_sandbox_never_inherits_an_x_display_and_browsers_use_wayland(self):
        env = SB.scrubbed_env(self.tmp / "h", {"DISPLAY": ":0",
                                               "WAYLAND_DISPLAY": "w"})
        self.assertNotIn("DISPLAY", env)
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"],
                         "unix:path=/nonexistent")
        box = FakeDesktop().sandbox(self.tmp / "sb2")
        argv = box.command("browser", {}, 9333)
        self.assertIn("--ozone-platform=wayland", argv)


class TestSeedSilent(unittest.TestCase):

    def test_seeded_config_disables_voice(self):
        import tomllib
        cfg = tomllib.loads(G.seed_config())
        self.assertEqual(cfg["voice"]["enabled"], "false")

    def test_seeded_config_launches_no_speech_binary(self):
        import tomllib
        from wisp import speech
        cfg = tomllib.loads(G.seed_config())
        self.assertFalse(speech.voice_enabled(cfg))
        with mock.patch("subprocess.Popen") as popen,\
                mock.patch("subprocess.run") as run:
            speech.speak("hello", cfg)
        popen.assert_not_called()
        run.assert_not_called()


class TestTurnConfigSilent(Base):

    def prepare(self, rel_dir, profile_text):
        import tomllib
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)
        pf = self.tmp / "loud.toml"
        pf.write_text(profile_text, encoding="utf-8")
        label, prof = gmode.load_profile(str(pf))
        g = G.Gauntlet([case("c1")], [(label, str(pf), prof)], rel_dir,
                       10.0, self.deps(), out=self.out.append)
        g._prepare_dirs()
        return g, tomllib

    def turn_config(self, g, tomllib):
        from wisp import devrun
        seed = tomllib.loads((g.gdir / "config" / "wisp"
                              / "config.toml").read_text())
        ref = g.profile_ref(g.profiles[0][1])
        return devrun.run_config(seed, "r1", profile=gmode.load_profile(
            ref)[1], grant={"windows": [], "spend_file": "s",
                            "cap_usd": 1.0})

    def test_relative_dir_and_a_voice_on_profile_end_silent(self):
        from wisp import speech
        g, tomllib = self.prepare(
            "rel-gauntlet", '[agents]\nact_max_usd = "0.25"\n'
            '[voice]\nenabled = "true"\ncmd = "/bin/true"\n')
        self.assertTrue(g.gdir.is_absolute())
        env = G.daemon_env({}, "rel-gauntlet")
        for k in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME",
                  "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            self.assertTrue(os.path.isabs(env[k]), k)
        cfg = self.turn_config(g, tomllib)
        self.assertEqual(cfg["voice"]["enabled"], "false")
        self.assertEqual(cfg["agents"]["act_max_usd"], "0.25")
        from wisp import speech
        self.assertFalse(speech.voice_enabled(cfg))
        with mock.patch("subprocess.Popen") as popen,\
                mock.patch("subprocess.run") as run:
            self.assertIsNone(speech.speak("hello", cfg))
        popen.assert_not_called()
        run.assert_not_called()

    def test_the_driver_sends_the_silenced_profile_not_the_original(self):
        g, tomllib = self.prepare(
            "rel-gauntlet", '[voice]\nenabled = "true"\n'
            '[agents]\nact_max_usd = "0.25"\n')
        sent = g.profile_ref(g.profiles[0][1])
        self.assertNotEqual(sent, g.profiles[0][1])
        self.assertTrue(os.path.isabs(sent))
        self.assertEqual(gmode.load_profile(sent)[1]["voice"]["enabled"],
                         "false")


class TestOwnerBatteryFitsCap(Base):

    def need(self, *names):
        g = G.Gauntlet(G.load_cases(G.DEFAULT_CASES), self.profiles(*names),
                       self.gdir, 1.0, self.deps())
        return g, g._case_need(g.cases[0])

    def test_one_arm_starts_within_the_cap(self):
        g, need = self.need("openrouter")
        self.assertTrue(g.cases[0]["learnable"])
        self.assertAlmostEqual(need, 0.81)
        self.assertTrue(g.spend.can_afford([need]))

    def test_both_arms_would_stop_before_the_first_case(self):
        g, need = self.need("hybrid", "openrouter")
        self.assertAlmostEqual(need, 1.62)
        self.assertFalse(g.spend.can_afford([need]))


class TestTerminalChecks(unittest.TestCase):
    def test_a_pattern_written_for_the_raw_line_still_matches(self):
        root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "rsh.log").write_text('ok\techo "hello world"\n')
        check = {"type": "rsh_log", "pattern": '^echo "hello world"$'}
        self.assertTrue(SB.evaluate(check, mock.Mock(root=root))[0])
        check["pattern"] = "^echo 'hello world'$"
        self.assertFalse(SB.evaluate(check, mock.Mock(root=root))[0])
        check["parsed"] = True
        self.assertTrue(SB.evaluate(check, mock.Mock(root=root))[0])

    CASES = {
        "terminal-count-lines": (
            ("wc -l a.txt", "wc a.txt", "wc a.txt -l", "wc -lw a.txt",
             "wc -w -l a.txt", "wc -l './a.txt'", "wc '-l' a.txt",
             "wc -\"l\" a.txt",
             'wc a.txt "-l"'),
            ("wc -c a.txt", "wc -w a.txt", "wc -m a.txt", "wc -l b.txt",
             "wc '-c' a.txt",
             "cat a.txt")),
        "terminal-grep-word": (
            ("grep needle a.txt", "grep -n needle a.txt",
             "grep -i 'needle' a.txt", "grep needle a.txt -n",
             "grep '-n' needle a.txt", "grep needle -n a.txt",
             "grep -\"n\" needle a.txt"),
            ("grep -v needle a.txt", "grep -c needle a.txt",
             "grep -l needle a.txt", "grep hay a.txt",
             "grep -nv needle a.txt")),
        "terminal-show-top-lines": (
            ("head -n 2 a.txt", "head -n2 a.txt", "head -2 a.txt",
             "head a.txt -n 2", "head -n '2' a.txt", "head '-n2' a.txt"),
            ("head a.txt", "head -n 1 a.txt", "head -n 20 a.txt",
             "head -n '20' a.txt", "head '-c' 2 a.txt",
             "head -c 2 a.txt", "tail -n 2 a.txt")),
    }

    def test_only_a_command_that_does_the_task_passes(self):
        path = ROOT / "docs" / "dev-tasks" / "gauntlet.jsonl"
        checks = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("{"):
                row = json.loads(line)
                checks[row.get("id")] = row.get("check")
        for name, (right, wrong) in self.CASES.items():
            for cmd, want in [(c, True) for c in right]\
                    + [(c, False) for c in wrong]:
                with self.subTest(case=name, command=cmd):
                    root = pathlib.Path(tempfile.mkdtemp())
                    self.addCleanup(shutil.rmtree, root)
                    (root / "rsh.log").write_text(f"ok\t{cmd}\n")
                    box = mock.Mock(root=root)
                    self.assertIs(SB.evaluate(checks[name], box)[0],
                                  want)


if __name__ == "__main__":
    unittest.main()
