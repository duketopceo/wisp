#!/usr/bin/env python3
"""Contracts for the Quickshell GUI app and its pure JS model."""
from __future__ import annotations

import configparser
import os
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = ROOT / "apps" / "wisp-gui"
MODEL = APP / "lib" / "model.js"
NODE = shutil.which("node")

HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def _node(script: str) -> None:
    assert NODE is not None
    p = subprocess.run([NODE, "-e", script, str(MODEL)],
                       capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        raise AssertionError(p.stdout + p.stderr)


class TestGuiFiles(unittest.TestCase):
    def test_shell_and_pages_exist(self):
        for rel in ("shell.qml", "CoreService.qml", "pages/Command.qml",
                    "pages/Run.qml", "pages/Receipts.qml", "pages/Keys.qml",
                    "pages/Settings.qml", "components/WControlBar.qml",
                    "lib/model.js", "wisp-gui", "wisp-gui.desktop",
                    "wisp-gui.service"):
            self.assertTrue((APP / rel).is_file(), rel)

    def test_pages_and_shell_use_only_theme_tokens(self):
        for path in [APP / "shell.qml", APP / "CoreService.qml",
                     *sorted((APP / "pages").glob("*.qml")),
                     *sorted((APP / "components").glob("*.qml"))]:
            self.assertIsNone(HEX.search(path.read_text()),
                              f"{path}: use Theme tokens")

    def test_pages_do_not_talk_to_core_directly(self):
        paths = [*sorted((APP / "pages").glob("*.qml")),
                 *sorted((APP / "components").glob("*.qml"))]
        for path in paths:
            src = path.read_text()
            for forbidden in ("Quickshell", "Socket", "SplitParser",
                              "wispd.sock", "FileView", "Process"):
                self.assertNotIn(forbidden, src, f"{path}: {forbidden}")

    def test_only_core_service_owns_the_socket(self):
        src = (APP / "CoreService.qml").read_text()
        self.assertIn("Socket {", src)
        self.assertIn("SplitParser", src)
        self.assertIn("wispd.sock", src)
        self.assertIn("WISP_SOCKET", src)
        self.assertIn("Model.flattenConfig", src)
        shell = (APP / "shell.qml").read_text()
        self.assertNotIn("Socket {", shell)
        self.assertNotIn("wispd.sock", shell)

    def test_shell_wires_tabs_banner_and_theme(self):
        src = (APP / "shell.qml").read_text()
        for text in ('["Command", "Run", "Receipts", "Keys", "Settings"]',
                     "CoreService", "WControlBar", "Keys {",
                     "Theme.canvas", "Theme.mode", "ui.theme",
                     "win.openTab", "settingsPage.activate()",
                     "receiptsPage.activate()", "keysPage.activate()",
                     "win.visible", "WISP_GUI_PAGE", "core.loadBinds()",
                     "Ctrl+Q", "onCloseRequested", "IpcHandler"):
            self.assertIn(text, src)

    def test_pages_call_the_core_service_contract(self):
        command = (APP / "pages" / "Command.qml").read_text()
        self.assertIn("service.submitTask", command)
        self.assertIn("WField", command)
        run = (APP / "pages" / "Run.qml").read_text()
        self.assertIn("service.cancelTask", run)
        self.assertIn("Model.taskLine", run)
        self.assertIn("Model.badgeState", run)
        settings = (APP / "pages" / "Settings.qml").read_text()
        self.assertIn("service.loadConfig", settings)
        self.assertIn("service.setConfig", settings)
        self.assertIn("service.setConfigs", settings)
        self.assertIn("Model.filterConfig", settings)
        self.assertIn("Model.spendSummary", settings)
        self.assertIn("Model.validUsd", settings)
        self.assertIn('budget.gate_primary', settings)
        self.assertIn('budget.daily_usd', settings)
        self.assertIn("ui.budget.title", settings)
        self.assertIn('root.configMap["brain.daily_cap_usd"]', settings)
        self.assertIn('root.spend.dailyCap', settings)
        self.assertIn('if (root.edited("budget.daily_usd"))', settings)
        self.assertIn("setConfigs(patch", settings)
        keys = (APP / "pages" / "Keys.qml").read_text()
        self.assertIn("service.loadBinds", keys)
        self.assertIn("service.binds", keys)
        self.assertIn("ui.keys.refresh", keys)
        self.assertIn("ui.keys.state.in_turn", keys)
        self.assertIn("ui.keys.instructions", keys)
        bar = (APP / "components" / "WControlBar.qml").read_text()
        for text in ("service.startListening", "service.finishListening",
                     "service.cancelListening", "service.stopWisp",
                     "service.actionBusy", "root.openBudget()",
                     "Model.hotkeyInfo", "Model.spendSummary",
                     "ui.controls.cancel"):
            self.assertIn(text, bar)
        receipts = (APP / "pages" / "Receipts.qml").read_text()
        self.assertIn("service.loadReceipts", receipts)
        self.assertIn("service.openReceipt", receipts)
        self.assertIn("Model.receiptBadgeState", receipts)
        self.assertIn("Model.receiptStatusKey", receipts)
        self.assertIn("root.service.ui", receipts)
        self.assertIn("Model.receiptDetail", receipts)
        self.assertIn("ui.receipts.evidence", receipts)
        self.assertIn('if (status === "failed" || status === "limit") return Theme.fail', receipts)
        self.assertIn('if (status === "unproven" || status === "blocked") return Theme.warn', receipts)

    def test_launcher_is_executable_and_starts_quickshell(self):
        launcher = APP / "wisp-gui"
        self.assertTrue(os.access(launcher, os.X_OK))
        src = launcher.read_text()
        self.assertIn("readlink -f", src)
        self.assertIn('exec "$qs" -n -p "$dir"', src)
        self.assertIn('ipc -p "$dir" call wisp page "$page"', src)
        self.assertIn("quickshell", src)
        self.assertIn("WISP_GUI_PAGE", src)
        self.assertIn("--keys", src)
        self.assertIn("--settings", src)

    def _fake_quickshell(self, tmp: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
        probe = subprocess.run(["readlink", "-f", "/"], capture_output=True)
        if probe.returncode != 0:
            self.skipTest("readlink -f is required by the launcher")
        log = tmp / "qs.log"
        qs = tmp / "fake-qs"
        qs.write_text(r"""#!/bin/sh
printf '%s\n' "$*" >>"$WISP_TEST_LOG"
if [ "$1" = ipc ]; then exit "${WISP_TEST_IPC_RC:-1}"; fi
if [ "$1" = -n ]; then printf 'page:%s\n' "${WISP_GUI_PAGE:-}" >>"$WISP_TEST_LOG"; exit 0; fi
exit 2
""")
        qs.chmod(0o755)
        return qs, log

    def test_launcher_uses_running_app_ipc(self):
        import tempfile
        with tempfile.TemporaryDirectory() as raw:
            tmp = pathlib.Path(raw)
            qs, log = self._fake_quickshell(tmp)
            env = dict(os.environ, WISP_QUICKSHELL=str(qs),
                       WISP_TEST_LOG=str(log), WISP_TEST_IPC_RC="0")
            env.pop("WISP_GUI_PAGE", None)
            p = subprocess.run([str(APP / "wisp-gui"), "--keys"],
                               env=env, capture_output=True, text=True,
                               timeout=10)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(log.read_text().splitlines(),
                             [f"ipc -p {APP} call wisp page keys"])

    def test_launcher_falls_back_to_new_window_with_page(self):
        import tempfile
        with tempfile.TemporaryDirectory() as raw:
            tmp = pathlib.Path(raw)
            qs, log = self._fake_quickshell(tmp)
            env = dict(os.environ, WISP_QUICKSHELL=str(qs),
                       WISP_TEST_LOG=str(log), WISP_TEST_IPC_RC="1")
            env.pop("WISP_GUI_PAGE", None)
            p = subprocess.run([str(APP / "wisp-gui"), "--settings"],
                               env=env, capture_output=True, text=True,
                               timeout=10)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(log.read_text().splitlines(), [
                f"ipc -p {APP} call wisp page settings",
                f"-n -p {APP}",
                "page:settings",
            ])

    def test_desktop_entry(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(APP / "wisp-gui.desktop")
        self.assertIn("Desktop Entry", parser)
        entry = parser["Desktop Entry"]
        self.assertEqual(entry["Type"], "Application")
        self.assertEqual(entry["Exec"], "wisp-gui")
        self.assertEqual(entry["Icon"], "wisp")
        self.assertEqual(entry["Terminal"], "false")
        self.assertIn("Utility", entry["Categories"])

    def test_user_service(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(APP / "wisp-gui.service")
        self.assertIn("Unit", parser)
        self.assertIn("Service", parser)
        self.assertIn("Install", parser)
        self.assertEqual(parser["Service"]["ExecStart"], "%h/.local/bin/wisp-gui")
        self.assertEqual(parser["Service"]["Type"], "simple")
        self.assertIn("graphical-session", parser["Unit"]["After"])
        self.assertEqual(parser["Install"]["WantedBy"], "graphical-session.target")


class TestGuiPageStates(unittest.TestCase):
    """Locks the visible state branches each desktop page must keep."""

    def _src(self, rel: str) -> str:
        path = APP / rel
        self.assertTrue(path.is_file(), rel)
        return path.read_text()

    def test_command_page_states(self):
        src = self._src("pages/Command.qml")
        for marker in (
            "readonly property bool canSubmit", "service.submitTask",
            "root.clearDraft()", "root.commandError", "root.submit()",
            "Starting…", "No tasks yet. Start one above.",
            "No recent tasks. A finished or running task will appear here.",
            "slice(0, 6)", "WField", "Model.badgeState",
        ):
            self.assertIn(marker, src, marker)

    def test_run_page_states_and_no_fixed_progress(self):
        src = self._src("pages/Run.qml")
        for marker in (
            "No task selected", "Waiting for input", "Current step",
            "Latest output", "Stop task", "Refresh", "service.cancelTask",
            "service.refreshStatus", "root.runError", "info.waiting === true",
            "Tasks appear here after they start.", "Model.taskLine",
            "Model.badgeState",
        ):
            self.assertIn(marker, src, marker)
        lower = src.lower()
        for forbidden in ("progressbar", "progress", "0.38", "38%"):
            self.assertNotIn(forbidden, lower, forbidden)
        self.assertIsNone(
            re.search(r"(?:width|height)\s*:[^\n]*\*\s*0\.\d+", src),
            "Run must not draw a determinate fill from a fixed fraction")

    def test_receipts_page_states(self):
        src = self._src("pages/Receipts.qml")
        for marker in (
            "listLoading", "receiptLoading", "listError", "detailError",
            "ui.receipts.loading.list", "ui.receipts.loading",
            "ui.receipts.no_receipts", "ui.receipts.unavailable",
            "ui.receipts.select", "ui.receipts.no_steps",
            "ui.receipts.evidence", "ui.receipts.failing_check",
            "Model.receiptBadgeState", "Model.proofBadgeState",
            "Model.receiptDetail", "slice(0, 100)", "id: stepsList",
            "root.receipts.length > 0",
        ):
            self.assertIn(marker, src, marker)

    def test_settings_page_states(self):
        src = self._src("pages/Settings.qml")
        for marker in (
            "configLoaded", "showLoading", "showOffline", "showEmpty",
            "showNoMatch", "configSaving", "configSaved", "configError",
            "syncDrafts", "reload()", "editDraft", "save(modelData)",
            "Unsaved change", "Saving…", "ui.set.loading", "ui.set.empty",
            "ui.set.saving", "ui.set.saved", "ui.gui.set.offline",
            "ui.gui.set.error", "WField", "WButton", "Model.filterConfig",
            "budgetError", "budgetNotice", "budgetDirty", "saveBudget()",
            "Model.spendSummary", "Model.validUsd",
            "budget.gate_primary", "ui.budget.gate.on", "ui.budget.save",
            "ui.budget.state.within", "ui.budget.state.near",
            "ui.budget.state.paused",
        ):
            self.assertIn(marker, src, marker)

    def test_keys_page_states(self):
        src = self._src("pages/Keys.qml")
        for marker in (
            "service.loadBinds", "service.binds", "bindsLoaded",
            "bindsLoading", "bindsError", "info.actions", "ui.keys.refresh",
            "ui.keys.state.not_installed", "ui.keys.state.partial",
            "ui.keys.state.unavailable", "ui.keys.state.in_turn",
            "ui.keys.change", "ui.keys.instructions",
        ):
            self.assertIn(marker, src, marker)

    def test_control_bar_states(self):
        src = self._src("components/WControlBar.qml")
        for marker in (
            "ui.controls.send_run", "ui.controls.stop_wisp",
            "ui.controls.talk", "ui.controls.cancel", "ui.controls.close",
            "service.startListening", "service.finishListening",
            "service.cancelListening", "service.stopWisp",
            "service.actionBusy", "actionError", "ui.controls.paused",
            "root.hotkeys.talk", "root.hotkeys.cancel", "openBudget()",
            "closeRequested()",
        ):
            self.assertIn(marker, src, marker)

    def test_shell_masthead_and_banner_states(self):
        src = self._src("shell.qml")
        for marker in (
            "WTabBar", "WISP", "coreStatusWord", "coreStatusTone",
            "height: 56", "height: visible ? 48 : 0",
            "Connecting to the Wisp core…",
            "Core offline. Start wispd, then retry.",
            "win.wakeCore()", "Retry", "win.openTab",
        ):
            self.assertIn(marker, src, marker)


class TestGuiModelQml(unittest.TestCase):
    def test_qml_test_exists_and_targets_model(self):
        p = ROOT / "tests" / "qml" / "lib" / "tst_gui_model.qml"
        self.assertTrue(p.is_file())
        self.assertIn('"../../../apps/wisp-gui/lib/model.js"',
                      p.read_text())


@unittest.skipUnless(NODE, "node not installed")
class TestGuiModelJs(unittest.TestCase):
    def test_spawn_reply_parsing(self):
        _node(r"""
const assert = require("assert");
const m = require(process.argv[1]);
assert.strictEqual(m.parseSpawn("SPAWNED task-1 (pid 42)"), "task-1");
assert.strictEqual(m.parseSpawn("  SPAWNED solo  "), "solo");
assert.strictEqual(m.parseSpawn("SKIP (agent limit reached)"), "");
assert.strictEqual(m.parseSpawn(""), "");
assert.strictEqual(m.parseSpawn(null), "");
""")

    def test_badge_mapping_and_ordering(self):
        _node(r"""
const assert = require("assert");
const m = require(process.argv[1]);
assert.strictEqual(m.badgeState({status: "done"}), "done");
assert.strictEqual(m.badgeState({status: "running"}), "running");
assert.strictEqual(m.badgeState({status: "awaiting"}), "confirm");
assert.strictEqual(m.badgeState({status: "cancelled"}), "cancelled");
assert.strictEqual(m.badgeState({status: "timed_out"}), "failed");
assert.strictEqual(m.badgeState({status: "exited"}), "notDone");
assert.strictEqual(m.badgeState(null), "notDone");
const tasks = {
  old: {status: "done", ts: "2026-01-01T00:00:00Z"},
  now: {status: "running", ts: "2025-01-01T00:00:00Z"},
  failed: {status: "failed", ts: "2026-02-01T00:00:00Z"}
};
assert.deepStrictEqual(m.orderedTaskNames(tasks), ["now", "failed", "old"]);
assert.strictEqual(m.hasRunning(tasks), true);
assert.strictEqual(m.hasRunning({old: tasks.old}), false);
""")

    def test_task_line_prefers_live_line_then_tail_then_task(self):
        _node(r"""
const assert = require("assert");
const m = require(process.argv[1]);
assert.strictEqual(m.taskLine({line: "Clicking save\nnow", tail: "tail"}), "Clicking save now");
assert.strictEqual(m.taskLine({tail: "last output"}), "last output");
assert.strictEqual(m.taskLine({learned: "saved rule", task: "task"}), "saved rule");
assert.strictEqual(m.taskLine({task: "plain task"}), "plain task");
assert.strictEqual(m.taskLine({task: "a\nb"}), "a b");
assert.strictEqual(m.taskLine(null), "");
""")

    def test_config_flatten_filter_and_requests(self):
        _node(r"""
const assert = require("assert");
const m = require(process.argv[1]);
const flat = m.flattenConfig({ui: {theme: "dark"}, agent: {max_concurrent: 3, ok: true}});
assert.deepStrictEqual(flat, {"ui.theme": "dark", "agent.max_concurrent": "3", "agent.ok": "true"});
assert.deepStrictEqual(m.flattenConfig({"ui.theme": "light"}), {"ui.theme": "light"});
assert.deepStrictEqual(m.filterConfig(flat, "theme"), ["ui.theme"]);
assert.deepStrictEqual(m.filterConfig(flat, "TRUE"), ["agent.ok"]);
assert.deepStrictEqual(m.filterConfig(flat, ""), ["agent.max_concurrent", "agent.ok", "ui.theme"]);
assert.deepStrictEqual(m.requestStatus(), {cmd: "status"});
assert.deepStrictEqual(m.requestConfig(), {cmd: "config"});
assert.deepStrictEqual(m.requestAgent(" do\nthing "), {cmd: "agent", task: "do thing"});
assert.strictEqual(m.requestAgent("   "), null);
assert.deepStrictEqual(m.requestCancel(" task-1 "), {cmd: "task_cancel", name: "task-1"});
assert.strictEqual(m.requestCancel(""), null);
assert.deepStrictEqual(m.requestConfigSet("ui.theme", "light"), {cmd: "config", set: {"ui.theme": "light"}});
assert.strictEqual(m.requestConfigSet("", "x"), null);
assert.deepStrictEqual(m.requestReceipts(), {cmd: "receipts"});
assert.deepStrictEqual(m.requestReceipt(" t42 "), {cmd: "receipt", turn: "t42"});
assert.strictEqual(m.requestReceipt("   "), null);
assert.strictEqual(m.requestReceipt(null), null);
""")

    def test_receipt_badge_and_detail_mapping(self):
        _node(r"""
const assert = require("assert");
const m = require(process.argv[1]);
assert.strictEqual(m.receiptBadgeState("done"), "done");
assert.strictEqual(m.receiptBadgeState("failed"), "failed");
assert.strictEqual(m.receiptBadgeState("blocked"), "blocked");
assert.strictEqual(m.receiptBadgeState("limit"), "limit");
assert.strictEqual(m.receiptBadgeState("unproven"), "unproven");
assert.strictEqual(m.receiptBadgeState("cancelled"), "cancelled");
assert.strictEqual(m.receiptBadgeState("interrupted"), "cancelled");
assert.strictEqual(m.receiptBadgeState("other"), "notDone");
assert.strictEqual(m.badgeLabelKey("done"), "ui.badge.done");
assert.strictEqual(m.receiptStatusKey("unproven"), "ui.badge.unproven");
assert.strictEqual(m.receiptStatusKey("limit"), "ui.badge.limit");
assert.strictEqual(m.proofBadgeState("proven"), "done");
assert.strictEqual(m.proofBadgeState("unproven"), "unproven");
assert.strictEqual(m.proofBadgeState("none"), "notDone");
assert.strictEqual(m.proofKey("proven"), "ui.proof.proven");
assert.strictEqual(m.proofKey("unproven"), "ui.proof.unproven");
assert.strictEqual(m.proofKey("none"), "ui.proof.none");
assert.strictEqual(m.receiptDetail({failing_check: "Window title did not match", evidence_excerpt: "ignored"}), "ui.receipts.detail.failing: Window title did not match");
assert.strictEqual(m.receiptDetail({evidence_excerpt: "Saved dialog closed"}), "ui.receipts.detail.evidence: Saved dialog closed");
assert.strictEqual(m.receiptDetail({summary: "Nothing recorded"}), "Nothing recorded");
assert.strictEqual(m.receiptDetail(null), "");
""")

    def test_control_hotkey_and_cost_model(self):
        _node(r"""
const assert = require("assert");
const m = require(process.argv[1]);
assert.deepStrictEqual(m.requestBinds(), {cmd: "binds"});
assert.strictEqual(m.requestListen("start").cmd, "listen");
assert.strictEqual(m.requestListen("start").phase, "start");
assert.strictEqual(m.requestListen("CANCEL").phase, "cancel");
assert.strictEqual(m.requestListen("stop").phase, "stop");
assert.strictEqual(m.requestListen("wat"), null);
assert.deepStrictEqual(m.requestInterrupt(), {cmd: "interrupt"});
assert.deepStrictEqual(m.requestConfigSetMany({"budget.daily_usd": "2", "budget.monthly_usd": "20"}), {cmd: "config", set: {"budget.daily_usd": "2", "budget.monthly_usd": "20"}});
assert.strictEqual(m.requestConfigSetMany({}), null);
assert.strictEqual(m.requestConfigSetMany(null), null);
assert.strictEqual(m.requestConfigSetMany([]), null);
for (const ok of ["", "0", "1", "1.25", "100000", "100000.00"]) assert.strictEqual(m.validUsd(ok), true, ok);
for (const bad of ["-1", "abc", "1,2", "1.2.3", ".5", "1.", "100000.01"]) assert.strictEqual(m.validUsd(bad), false, bad);
assert.strictEqual(m.money(0), "$0.00");
assert.strictEqual(m.money(1), "$1.00");
assert.strictEqual(m.money(0.0208), "$0.0208");
assert.strictEqual(m.money(2.5), "$2.50");
const s = m.spendSummary({spend: {today_usd: 0.2, month_usd: 0.9, cap_usd: 1, monthly_cap_usd: 10, blocked: false}});
assert.strictEqual(s.todayText, "$0.2000 of $1.00 today");
assert.strictEqual(s.monthText, "$0.9000 of $10.00 this month");
assert.strictEqual(s.todayPercent, 20);
assert.strictEqual(s.nearCap, false);
assert.strictEqual(m.spendSummary({spend: {today_usd: 1, cap_usd: 1, blocked: true}}).blocked, true);
assert.strictEqual(m.spendSummary({spend: {today_usd: 0.8, cap_usd: 1}}).nearCap, true);
assert.strictEqual(m.spendSummary({}).todayText, "$0.00 today · no daily cap");
const h = m.hotkeyInfo({});
assert.strictEqual(h.talk, "SUPER + D");
assert.strictEqual(h.cancel, "SUPER + ALT + C");
assert.strictEqual(h.rate, "SUPER + ALT + D");
assert.strictEqual(h.fallback, "SUPER + ALT + X");
const alt = m.hotkeyInfo({"hotkey.mod": "alt", "hotkey.key": "c", "hotkey.cancel_key": "c"});
assert.strictEqual(alt.talk, "ALT + C");
assert.strictEqual(alt.cancel, "ALT + CTRL + X");
const ckey = m.hotkeyInfo({"hotkey.mod": "SUPER", "hotkey.key": "C", "hotkey.cancel_key": "C"});
assert.strictEqual(ckey.cancel, "SUPER + ALT + V");
const cfallback = m.hotkeyInfo({"hotkey.mod": "SUPER", "hotkey.key": "D", "hotkey.cancel_key": "X"});
assert.strictEqual(cfallback.cancel, "SUPER + ALT + C");
const nofallback = m.hotkeyInfo({"composer.fallback_chord": ""});
assert.strictEqual(nofallback.fallback, "");
const alias = m.hotkeyInfo({"hotkey.mod": "ALT + SUPER", "hotkey.key": "D", "hotkey.cancel_key": "X"});
assert.strictEqual(alias.rate, "ALT + SUPER + CTRL + D");
assert.strictEqual(alias.cancel, "ALT + SUPER + CTRL + X");
const sideAlt = m.hotkeyInfo({"hotkey.mod": "ALT_R", "hotkey.key": "D",
    "hotkey.cancel_key": "C", "composer.fallback_chord": "CTRL + C"});
assert.strictEqual(sideAlt.talk, "ALT_R + D");
assert.strictEqual(sideAlt.rate, "ALT_R + CTRL + D");
assert.strictEqual(sideAlt.cancel, "ALT_R + CTRL + C");
for (const chord of ["CTRL + C", "ALT + CTRL + C", "ALT_L + CTRL + C"]) {
  const side = m.hotkeyInfo({"hotkey.mod": "ALT_R", "hotkey.key": "D",
      "hotkey.cancel_key": "C", "composer.fallback_chord": chord});
  assert.strictEqual(side.cancel, "ALT_R + CTRL + C", chord);
}
const sideFb = m.hotkeyInfo({"hotkey.mod": "ALT_R", "hotkey.key": "D",
    "hotkey.cancel_key": "C",
    "composer.fallback_chord": "CTRL + ALT_R + C"});
assert.strictEqual(sideFb.cancel, "ALT_R + CTRL + X");
const modOne = m.hotkeyInfo({"hotkey.mod": "MOD1", "hotkey.key": "D",
    "hotkey.cancel_key": "C"});
assert.strictEqual(modOne.rate, "MOD1 + CTRL + D");
assert.strictEqual(modOne.cancel, "MOD1 + CTRL + C");
const genericFb = m.hotkeyInfo({"hotkey.mod": "ALT", "hotkey.key": "D",
    "hotkey.cancel_key": "C",
    "composer.fallback_chord": "ALT + CTRL + C"});
assert.strictEqual(genericFb.cancel, "ALT + CTRL + X");
assert.strictEqual(m.statusAction("listening"), "finish");
assert.strictEqual(m.statusAction("acting"), "stop");
assert.strictEqual(m.statusAction("idle"), "talk");
""")

    def test_core_service_reports_unconfirmed_timeout_state(self):
        src = (APP / "CoreService.qml").read_text()
        for text in ("lastFailureTimedOut", "ui.core.error.control_timeout",
                     "ui.core.error.budget_timeout", "root.refreshStatus()"):
            self.assertIn(text, src)
    def test_requests_match_core_protocol_shapes(self):
        src = (APP / "CoreService.qml").read_text()
        for text in ("Model.requestStatus", "Model.requestConfig",
                     "Model.requestAgent", "Model.requestCancel",
                     "Model.requestConfigSet", "Model.requestConfigSetMany",
                     "Model.requestBinds", "Model.requestListen",
                     "Model.requestInterrupt", "Model.requestReceipts",
                     "Model.requestReceipt", "Model.parseSpawn"):
            self.assertIn(text, src)


if __name__ == "__main__":
    unittest.main()
