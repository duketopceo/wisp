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
                    "pages/Run.qml", "pages/Receipts.qml", "pages/Settings.qml",
                    "lib/model.js", "wisp-gui", "wisp-gui.desktop",
                    "wisp-gui.service"):
            self.assertTrue((APP / rel).is_file(), rel)

    def test_pages_and_shell_use_only_theme_tokens(self):
        for path in [APP / "shell.qml", APP / "CoreService.qml",
                     *sorted((APP / "pages").glob("*.qml"))]:
            self.assertIsNone(HEX.search(path.read_text()),
                              f"{path}: use Theme tokens")

    def test_pages_do_not_talk_to_core_directly(self):
        for path in sorted((APP / "pages").glob("*.qml")):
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
        for text in ('["Command", "Run", "Receipts", "Settings"]', "CoreService",
                     "Theme.canvas", "Theme.mode", "ui.theme",
                     "win.openTab", "settingsPage.activate()",
                     "receiptsPage.activate()", "win.visible"):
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
        self.assertIn("Model.filterConfig", settings)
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
        self.assertIn("quickshell", src)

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

    def test_requests_match_core_protocol_shapes(self):
        src = (APP / "CoreService.qml").read_text()
        for text in ("Model.requestStatus", "Model.requestConfig",
                     "Model.requestAgent", "Model.requestCancel",
                     "Model.requestConfigSet", "Model.requestReceipts",
                     "Model.requestReceipt", "Model.parseSpawn"):
            self.assertIn(text, src)


if __name__ == "__main__":
    unittest.main()
