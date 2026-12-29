#!/usr/bin/env python3
import json
import os
import pathlib
import socket
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import shorttmp
import test_gauntlet_driver as tgd
import test_gauntlet_mode as tgm
from wisp import cua_safety, devrun, gauntlet, ipc, policy, policy_core
from wisp.tools import system
from wisp import tools


class PolicyBase(tgm.GauntletBase):
    def setUp(self):
        super().setUp()
        t = shorttmp.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.sb = pathlib.Path(t.name) / "workspace"
        self.sb.mkdir()
        (self.sb / "a.txt").write_text("one\ntwo\n")
        self.log = pathlib.Path(t.name) / "rsh.log"
        self.g2 = dict(self.grant, sandbox_root=str(self.sb),
                       sandbox_log=str(self.log))
        self.scfg = devrun.run_config(self.cfg, "r1", grant=self.g2)


class TestShellThroughRsh(PolicyBase):
    def test_gauntlet_with_a_sandbox_root_allows_shell(self):
        self.assertNotIn("shell", self.scfg["dev"]["deny_tools"])
        self.assertEqual(self.scfg["agent"]["allow_shell"], "false")
        self.assertIsNone(policy.gate("shell", "ls", self.scfg, None))

    def test_shell_runs_through_rsh_in_the_sandbox_only(self):
        out = tools.run("shell", "cat a.txt", self.scfg)
        self.assertEqual(out, "SHELL rc=0 one\ntwo")
        self.assertIn("ok\tcat a.txt", self.log.read_text())
        out = tools.run("shell", "cat /etc/hostname", self.scfg)
        self.assertIn("outside the sandbox", out)
        out = tools.run("shell", "rm a.txt", self.scfg)
        self.assertIn("not allowed", out)
        self.assertTrue((self.sb / "a.txt").exists())
        out = tools.run("shell", "ls; id", self.scfg)
        self.assertIn("refused", out)

    def test_grep_reads_inside_the_sandbox_only(self):

        out = tools.run("shell", "grep needle a.txt", self.scfg)
        self.assertTrue(out.startswith("SHELL rc="), out)
        self.assertIn("\tgrep needle a.txt", self.log.read_text())
        out = tools.run("shell", "grep -n one a.txt", self.scfg)
        self.assertIn("1:one", out)
        out = tools.run("shell", "grep root /etc/passwd", self.scfg)
        self.assertIn("outside the sandbox", out)
        out = tools.run("shell", "grep -r one ..", self.scfg)
        self.assertIn("not allowed", out)

    def test_mkdir_and_touch_work_inside_the_sandbox_only(self):


        out = tools.run("shell", "mkdir logs", self.scfg)
        self.assertTrue(out.startswith("SHELL rc=0"), out)
        self.assertTrue((self.sb / "logs").is_dir())
        out = tools.run("shell", "mkdir -p logs/day/one", self.scfg)
        self.assertTrue((self.sb / "logs" / "day" / "one").is_dir(), out)
        out = tools.run("shell", "touch logs/note.txt", self.scfg)
        self.assertTrue((self.sb / "logs" / "note.txt").is_file(), out)
        out = tools.run("shell", "mkdir ../escaped", self.scfg)
        self.assertIn("outside the sandbox", out)
        self.assertFalse((self.sb.parent / "escaped").exists())
        out = tools.run("shell", "mkdir -m 777 open", self.scfg)
        self.assertIn("not allowed", out)

    def test_the_owners_shell_is_never_reached_in_a_gauntlet_run(self):
        with mock.patch.object(system, "shell") as sh:
            tools.run("shell", "ls", self.scfg)
        sh.assert_not_called()

    def test_denylist_still_applies(self):
        out = policy.gate("shell", "rm -rf /", self.scfg, None)
        self.assertEqual(out, "REFUSED (denylisted command)")

    def test_a_grant_without_a_sandbox_root_keeps_shell_denied(self):
        self.assertIn("shell", self.rcfg["dev"]["deny_tools"])
        self.assertIn("REFUSED", policy.gate("shell", "ls", self.rcfg, None))
        self.assertTrue(tools.run("shell", "ls", self.rcfg)
                        .startswith("REFUSED (gauntlet"))

    def test_element_acts_in_a_sandbox_still_meet_the_policy(self):
        rows = [{"n": 3, "name": "Delete account",
                 "rect": (600, 460, 80, 40)}]
        ctx = policy.gate_ctx()
        ctx["element"] = rows
        for name, arg in (("press_el", "3"), ("focus_el", "3"),
                          ("type_el", '3 "x"')):
            with self.subTest(name=name):
                self.assertFalse(
                    gauntlet.pre_approved(name, arg, self.rcfg, None))
                out = policy.gate(name, arg, self.rcfg, None, ctx=ctx)
                self.assertEqual(out,
                                 f"SKIPPED ({name} needs user confirmation)")

    def test_typing_in_a_sandbox_still_meets_the_policy(self):
        for name, arg in (("type_text", "hello"), ("key", "enter")):
            with self.subTest(name=name):
                self.assertFalse(
                    gauntlet.pre_approved(name, arg, self.rcfg, None))

    def test_owner_defaults_are_unchanged(self):
        owner = {"agent": {"allow_shell": "false"}}
        self.assertEqual(policy.gate("shell", "xdg-open x", owner, None),
                         "SKIPPED (shell disabled — set allow_shell=true)")

        self.assertIsNone(policy.gate("shell", "ls", owner, None))
        plain = devrun.run_config(self.cfg, "r1")
        self.assertIn("shell", plain["dev"]["deny_tools"])
        self.assertEqual(plain["dev"].get("sandbox_root"), None)
        self.assertFalse(gauntlet.shell_sandboxed("shell", owner))

        fake = {"dev": {"sandbox_root": str(self.sb)},
                "agent": {"allow_shell": "false"}}
        self.assertFalse(gauntlet.shell_sandboxed("shell", fake))
        self.assertTrue(gauntlet.rsh_run("ls", fake).startswith("REFUSED"))

    def test_a_profile_cannot_set_the_sandbox_root(self):
        prof = {"dev": {"sandbox_root": "/"}}
        c = devrun.run_config(self.cfg, "r1", profile=prof, grant=self.grant)
        self.assertEqual(c["dev"]["sandbox_root"], "")
        for k in ("dev.sandbox_root", "dev.sandbox_log"):
            self.assertTrue(ipc.is_safety_config_key(k), k)


class TestHitTest(PolicyBase):
    def click(self, cfg):
        mons = [{"x": 0, "y": 0, "width": 1920, "height": 1080}]
        inside = mock.patch.object(gauntlet, "click_refusal",
                                   return_value=None)
        inside.start()
        self.addCleanup(inside.stop)
        tgt = mock.Mock(x=100, y=200, element_backed=False)
        with mock.patch.object(system, "_resolve_target", return_value=tgt),\
                mock.patch("wisp.points.monitors", return_value=mons),\
                mock.patch("wisp.points.on_screen", return_value=True),\
                mock.patch.object(system, "_human_coordinates",
                                  return_value=False),\
                mock.patch("wisp.delivery.resolve_backend",
                           return_value="cua"),\
                mock.patch("wisp.grounding.target_at_point",
                           return_value=None) as hit,\
                mock.patch("wisp.pointer.Registry") as reg:
            reg.return_value.click.return_value = mock.Mock(
                ok=True, delivery="", backend="cua")
            out = system.click("100,200", cfg)
        return out, hit

    def recorded_click(self, table, **probe):
        cfg = dict(self.rcfg, pointer={"mode": "drive"})
        with mock.patch("wisp.trace.emit") as emit,\
                mock.patch("wisp.elements.read_table", **table),\
                mock.patch("wisp.grounding.pixel_grounded_ok",
                           **(probe or {"return_value": False})):
            out, hit = self.click(cfg)
        hit.assert_called_once()
        noted = [c.args[3] for c in emit.call_args_list
                 if c.args[1] == "click_contract"]
        return out, noted

    def test_gauntlet_run_clicks_but_records_a_live_refusal(self):
        table = mock.Mock(rows=[], reason="a11y_unavailable")
        out, noted = self.recorded_click({"return_value": table})
        self.assertEqual(out, "CLICKED(100,200)")
        self.assertEqual(noted, [{"would_refuse": True, "table_rows": 0,
                                  "table_reason": "a11y_unavailable"}])

    def test_gauntlet_run_records_a_click_live_use_would_allow(self):
        out, noted = self.recorded_click(
            {"side_effect": AssertionError("not read")}, return_value=True)
        self.assertEqual(out, "CLICKED(100,200)")
        self.assertEqual(noted, [{"would_refuse": False}])

    def test_a_failed_table_read_keeps_the_known_refusal(self):
        out, noted = self.recorded_click({"side_effect": OSError("bus")})
        self.assertEqual(out, "CLICKED(100,200)")
        self.assertEqual(noted, [{"would_refuse": True, "table_rows": 0,
                                  "table_reason": "OSError"}])

    def test_the_window_guard_runs_after_the_probe(self):
        order = []
        cfg = dict(self.rcfg, pointer={"mode": "drive"})
        with mock.patch.object(
                gauntlet, "note_click_contract",
                side_effect=lambda *a: order.append("probe")),\
                mock.patch.object(
                    gauntlet, "click_guard",
                    side_effect=lambda *a: order.append("guard")):
            self.click(cfg)
        self.assertEqual(order, ["probe", "guard"])

    def test_an_isolated_run_outside_the_gauntlet_clicks_and_notes_nothing(
            self):
        with mock.patch("wisp.trace.emit") as emit:
            out, hit = self.click({"pointer": {"mode": "drive"},
                                   "dev": {"isolated_session": "true"}})
        self.assertEqual(out, "CLICKED(100,200)")
        hit.assert_not_called()
        self.assertNotIn("click_contract",
                         [c.args[1] for c in emit.call_args_list])

    def test_a_failed_probe_is_unknown_and_never_blocks_the_click(self):
        out, noted = self.recorded_click({"return_value": None},
                                         side_effect=OSError("bus"))
        self.assertEqual(out, "CLICKED(100,200)")
        self.assertEqual(noted, [{"would_refuse": None,
                                  "error": "OSError"}])

    def test_a_cancel_during_the_probe_stops_the_click(self):
        from wisp import cancel
        with self.assertRaises(cancel.Cancelled):
            self.recorded_click({"return_value": None},
                                side_effect=cancel.Cancelled())

    def test_owner_use_keeps_the_hit_test(self):
        out, hit = self.click({"pointer": {"mode": "drive"}})
        self.assertTrue(out.startswith("REFUSED (no element at model"), out)
        hit.assert_called_once()


def _client(addr, at, size, ws=91, **kw):
    return dict({"address": addr, "at": list(at), "size": list(size),
                 "mapped": True, "hidden": False,
                 "workspace": {"id": ws}}, **kw)


MONS = [{"x": 0, "y": 0, "width": 3456, "height": 2160, "scale": 2,
         "activeWorkspace": {"id": 91}, "specialWorkspace": {"id": 0}}]
LAYERS = {"eDP-1": {"levels": {
    "0": [{"namespace": "omarchy-background", "x": 0, "y": 0,
           "w": 1728, "h": 1080}],
    "2": [{"namespace": "omarchy-bar", "x": 0, "y": 1054,
           "w": 1728, "h": 26}],
    "3": [{"namespace": "omarchy-notifications", "x": 0, "y": 0,
           "w": 1728, "h": 1080}]}}}


class TestClickGuard(PolicyBase):

    def compositor(self, clients=None, layers=None, mons=None):
        data = {"clients": [_client(tgm.WIN, (100, 100), (400, 300))]
                if clients is None else clients,
                "monitors": MONS if mons is None else mons,
                "layers": LAYERS if layers is None else layers}
        p = mock.patch("wisp.hypr.query", side_effect=lambda n, *a: data[n])
        p.start()
        self.addCleanup(p.stop)

    def click(self, cfg, x=150, y=150):
        tgt = mock.Mock(x=x, y=y, element_backed=False)
        cfg = dict(cfg, pointer={"mode": "drive"})
        with mock.patch.object(system, "_resolve_target", return_value=tgt),\
                mock.patch("wisp.points.monitors", return_value=MONS),\
                mock.patch("wisp.points.on_screen", return_value=True),\
                mock.patch.object(system, "_human_coordinates",
                                  return_value=False),\
                mock.patch("wisp.delivery.resolve_backend",
                           return_value="cua"),\
                mock.patch("wisp.pointer.Registry") as reg:
            reg.return_value.click.return_value = mock.Mock(
                ok=True, delivery="", backend="cua")
            out = system.click(f"{x},{y}", cfg)
        return out, reg.return_value.click

    def test_click_inside_a_sandbox_window_runs(self):
        self.compositor()
        out, clk = self.click(self.rcfg)
        self.assertEqual(out, "CLICKED(150,150)")
        clk.assert_called_once()

    def test_click_outside_every_sandbox_window_is_refused(self):
        self.compositor()
        out, clk = self.click(self.rcfg, 1049, 992)
        self.assertTrue(out.startswith("REFUSED (gauntlet:"), out)
        clk.assert_not_called()

    def test_click_on_another_window_is_refused(self):
        self.compositor([_client(tgm.OTHER, (100, 100), (400, 300))])
        out, clk = self.click(self.rcfg)
        self.assertTrue(out.startswith("REFUSED (gauntlet:"), out)
        clk.assert_not_called()

    def test_a_non_sandbox_window_over_the_sandbox_is_refused(self):
        self.compositor([_client(tgm.WIN, (100, 100), (400, 300)),
                         _client(tgm.OTHER, (120, 120), (50, 50))])
        out, clk = self.click(self.rcfg)
        self.assertTrue(out.startswith("REFUSED (gauntlet:"), out)
        clk.assert_not_called()

    def test_a_window_on_a_hidden_workspace_does_not_count(self):
        self.compositor([_client(tgm.WIN, (100, 100), (400, 300), ws=92)])
        out, clk = self.click(self.rcfg)
        self.assertTrue(out.startswith("REFUSED (gauntlet:"), out)
        clk.assert_not_called()

    def test_a_layer_surface_over_the_point_refuses(self):
        layers = {"eDP-1": {"levels": {"3": [
            {"namespace": "omarchy-menu", "x": 0, "y": 0,
             "w": 1728, "h": 1080}]}}}
        self.compositor(layers=layers)
        out, clk = self.click(self.rcfg)
        self.assertTrue(out.startswith("REFUSED (gauntlet:"), out)
        clk.assert_not_called()

    def test_wisp_overlay_over_the_point_does_not_refuse(self):

        layers = {"eDP-1": {"levels": dict(LAYERS["eDP-1"]["levels"], **{
            "3": LAYERS["eDP-1"]["levels"]["3"] + [
                {"namespace": "wisp-points", "x": 0, "y": 0,
                 "w": 1728, "h": 1080}]})}}
        self.compositor(layers=layers)
        out, clk = self.click(self.rcfg)
        self.assertFalse(out.startswith("REFUSED"), out)
        clk.assert_called_once()

    def test_layer_refusal_names_the_layer(self):
        layers = {"eDP-1": {"levels": {"3": [
            {"namespace": "omarchy-menu", "x": 0, "y": 0,
             "w": 1728, "h": 1080}]}}}
        self.compositor(layers=layers)
        out, _ = self.click(self.rcfg)
        self.assertIn("(omarchy-menu)", out)

    def test_no_registered_windows_refuses(self):
        self.compositor()
        cfg = devrun.run_config(self.cfg, "r1", grant=grant_none(self.dir))
        out, clk = self.click(cfg)
        self.assertEqual(
            out, "REFUSED (gauntlet: no sandbox window is registered)")
        clk.assert_not_called()

    def test_an_unreadable_compositor_refuses(self):
        with mock.patch("wisp.hypr.query", side_effect=OSError("down")):
            out, clk = self.click(self.rcfg)
        self.assertTrue(out.startswith("REFUSED (gauntlet:"), out)
        clk.assert_not_called()

    def test_a_refusal_is_traced_as_a_gate_stop(self):
        self.compositor()
        with mock.patch("wisp.trace.emit") as emit:
            self.click(self.rcfg, 1049, 992)
        self.assertEqual(emit.call_args.args[1], "gate_stop")
        self.assertEqual(emit.call_args.args[3]["tool"], "click")

    def test_the_menu_case_gets_no_allowance(self):

        self.compositor()
        cfg = devrun.run_config(self.cfg, "r1", grant=grant_none(self.dir))
        for x, y in ((1049, 992), (920, 500)):
            out, clk = self.click(cfg, x, y)
            self.assertTrue(out.startswith("REFUSED (gauntlet:"), out)
            clk.assert_not_called()

    def test_owner_clicks_are_unaffected(self):
        with mock.patch("wisp.hypr.query",
                        side_effect=AssertionError("queried")),\
                mock.patch("wisp.grounding.target_at_point",
                           return_value=object()):
            out, clk = self.click({}, 5, 5)
        self.assertEqual(out, "CLICKED(5,5)")
        clk.assert_called_once()
        self.assertIsNone(gauntlet.click_guard({}, 5, 5))
        self.assertIsNone(gauntlet.click_guard(
            devrun.run_config(self.cfg, "r1"), 5, 5))


def grant_none(td_dir):
    return tgm.grant(td_dir, windows=())


class TestClickConfirm(PolicyBase):
    def test_click_in_a_sandbox_window_needs_no_confirmation(self):
        with mock.patch.object(cua_safety, "sensitive_surface",
                               lambda *a, **k: "unknown"):
            self.assertIsNone(policy.gate("click", "50,60", self.rcfg, None))

    def test_a_non_sandbox_window_still_asks(self):
        self.focused = tgm.OTHER
        with mock.patch.object(cua_safety, "sensitive_surface",
                               lambda *a, **k: "unknown"):
            out = policy.gate("click", "50,60", self.rcfg, None)
        self.assertEqual(out, "SKIPPED (click needs user confirmation)")

    def test_a_sensitive_surface_still_asks(self):
        with mock.patch.object(cua_safety, "sensitive_surface",
                               lambda *a, **k: "stripe"):
            out = policy.gate("click", "50,60", self.rcfg, None)
        self.assertEqual(out, "SKIPPED (click needs user confirmation)")

    def test_owner_defaults_are_unchanged(self):
        self.assertFalse(gauntlet.pre_approved("click", "1,1", {}, None))
        self.assertFalse(gauntlet.pre_approved(
            "click", "1,1", devrun.run_config(self.cfg, "r1"), None))
        self.assertFalse(gauntlet.pre_approved("shell", "ls", {}, None))


class TestPolicyCoreBridge(unittest.TestCase):
    vectors_path = ROOT / "rs" / "wisp-policy" / "tests" / "vectors.json"

    def _vectors(self):
        return json.loads(self.vectors_path.read_text(encoding="utf-8"))["vectors"]

    def test_vectors_match_through_the_running_daemon(self):
        vectors = self._vectors()
        self.assertGreaterEqual(len(vectors), 150)
        for vector in vectors:
            with self.subTest(name=vector["name"]):
                got = policy_core.request(vector["action"], **vector["params"])
                self.assertEqual(got, vector["expect"])

    def test_local_execute_matches_safety_vectors(self):
        wanted = {"mode_default", "tier_mcp_oauth", "floor_close_delete_dialog",
                  "click_layer_menu", "element_twin", "preapproved_click"}
        for vector in self._vectors():
            if vector["name"] not in wanted:
                continue
            with self.subTest(name=vector["name"]):
                resp = policy_core.local_execute(
                    {"action": vector["action"], **vector["params"]})
                self.assertIs(resp.get("ok"), True, resp)
                self.assertEqual(resp.get("value"), vector["expect"])

    def test_request_raises_when_core_is_unreachable(self):
        with mock.patch.object(policy_core.ipc, "send",
                               side_effect=OSError("connection refused")), \
             mock.patch.object(policy_core, "_core_binary",
                               return_value=None):
            with self.assertRaises(policy_core.PolicyCoreUnavailable):
                policy_core.request("mode")

    def test_request_uses_local_core_when_daemon_is_absent(self):
        with mock.patch.object(policy_core.ipc, "send",
                               side_effect=OSError("connection refused")):
            self.assertEqual(policy_core.request("mode", cfg={}),
                             "autonomous")

    def test_request_raises_on_policy_error_envelope(self):
        with mock.patch.object(policy_core.ipc, "send",
                               return_value={"ok": False, "error": "boom"}):
            with self.assertRaisesRegex(policy_core.PolicyCoreError, "boom"):
                policy_core.request("mode")

    def test_request_raises_on_missing_value(self):
        with mock.patch.object(policy_core.ipc, "send",
                               return_value={"ok": True}):
            with self.assertRaises(policy_core.PolicyCoreError):
                policy_core.request("mode")

    def test_local_execute_fails_closed_without_binary(self):
        with mock.patch.object(policy_core, "_core_binary", return_value=None):
            resp = policy_core.local_execute({"action": "mode"})
        self.assertIs(resp.get("ok"), False)

    @unittest.skipUnless(hasattr(socket, "SO_PEERCRED"),
                         "python daemon needs unix peer credentials")
    def test_python_daemon_routes_policy_requests_through_core(self):
        from daemonbox import DaemonBox
        box = DaemonBox()
        self.addCleanup(box.close)
        proc = box.start()
        if proc.poll() is not None:
            self.fail(proc.stderr.read())
        resp = ipc.send({"cmd": "policy", "action": "mode"},
                        sock_file=box.sock)
        self.assertEqual(resp, {"ok": True, "value": "autonomous"})
        resp = ipc.send({"cmd": "policy", "action": "floor_risky",
                         "arg": "Delete all"}, sock_file=box.sock)
        self.assertEqual(resp, {"ok": True, "value": True})


class TestDriver(tgd.Base):
    def test_the_driver_registers_the_sandbox_workspace_and_log(self):
        g, code, deps = self.run_g([tgd.case("c1", also=["terminal"])],
                                   profiles=("openrouter",))
        run = next(c for c in deps.cmds if c["cmd"] == "dev_run")
        self.assertEqual(run["sandbox_root"],
                         str(self.gdir / "sandbox" / "workspace"))
        self.assertEqual(run["sandbox_log"],
                         str(self.gdir / "sandbox" / "rsh.log"))

    def test_driver_error_is_written_even_when_the_rundir_is_missing(self):
        def boom(self_):
            raise RuntimeError("early")
        with mock.patch.object(tgd.G.Gauntlet, "_prepare_dirs", boom):
            g, code, _ = self.run_g([tgd.case("c1")])
        self.assertEqual(code, 1)
        self.assertIn("early", (g.rundir / "driver-error.txt").read_text())

    def test_an_unwritable_driver_error_file_does_not_mask_the_exit(self):
        real = pathlib.Path.write_text

        def picky(p, *a, **k):
            if p.name == "driver-error.txt":
                raise OSError("disk full")
            return real(p, *a, **k)
        deps = self.deps()
        deps.crash_on_run, deps.crash_on_exc = 0, RuntimeError("boom")
        with mock.patch.object(pathlib.Path, "write_text", picky):
            g, code, _ = self.run_g([tgd.case("c1")], deps)
        self.assertEqual(code, 1)
        self.assertIn("boom", g.stopped)
        self.assertFalse((g.rundir / "driver-error.txt").exists())
        self.assertEqual(self.sc.state("wispd"), "active")


if __name__ == "__main__":
    unittest.main()
