import QtQuick
import QtTest
import "../../../apps/wisp-gui/lib/model.js" as Model

TestCase {
  name: "gui_model"

  function test_parse_spawn_reads_only_spawned_names() {
    compare(Model.parseSpawn("SPAWNED task-1 (pid 42)"), "task-1")
    compare(Model.parseSpawn("  SPAWNED solo  "), "solo")
    compare(Model.parseSpawn("SKIP (agent limit reached)"), "")
    compare(Model.parseSpawn(""), "")
    compare(Model.parseSpawn(null), "")
  }

  function test_badge_state_matches_core_statuses() {
    compare(Model.badgeState({status: "done"}), "done")
    compare(Model.badgeState({status: "running"}), "running")
    compare(Model.badgeState({status: "awaiting"}), "confirm")
    compare(Model.badgeState({status: "cancelled"}), "cancelled")
    compare(Model.badgeState({status: "timed_out"}), "failed")
    compare(Model.badgeState({status: "exited"}), "notDone")
    compare(Model.badgeState(null), "notDone")
  }

  function test_ordered_tasks_put_running_first_then_newest() {
    var tasks = {
      old: {status: "done", ts: "2026-01-01T00:00:00Z"},
      now: {status: "running", ts: "2025-01-01T00:00:00Z"},
      failed: {status: "failed", ts: "2026-02-01T00:00:00Z"}
    }
    compare(Model.orderedTaskNames(tasks), ["now", "failed", "old"])
    compare(Model.hasRunning(tasks), true)
    compare(Model.hasRunning({old: tasks.old}), false)
  }

  function test_task_line_uses_live_step_then_tail_then_task() {
    compare(Model.taskLine({line: "Clicking save\nnow", tail: "tail"}),
            "Clicking save now")
    compare(Model.taskLine({tail: "last output"}), "last output")
    compare(Model.taskLine({learned: "saved rule", task: "task"}), "saved rule")
    compare(Model.taskLine({task: "plain task"}), "plain task")
    compare(Model.taskLine({task: "a\nb"}), "a b")
    compare(Model.taskLine(null), "")
  }

  function test_flatten_and_filter_config() {
    var flat = Model.flattenConfig({
      ui: {theme: "dark"},
      agent: {max_concurrent: 3, ok: true}
    })
    compare(flat["ui.theme"], "dark")
    compare(flat["agent.max_concurrent"], "3")
    compare(flat["agent.ok"], "true")
    compare(Model.flattenConfig({"ui.theme": "light"})["ui.theme"], "light")
    compare(Model.filterConfig(flat, "theme"), ["ui.theme"])
    compare(Model.filterConfig(flat, "TRUE"), ["agent.ok"])
    compare(Model.filterConfig(flat, ""),
            ["agent.max_concurrent", "agent.ok", "ui.theme"])
  }

  function test_request_builders_match_core_protocol() {
    compare(Model.requestStatus(), {cmd: "status"})
    compare(Model.requestConfig(), {cmd: "config"})
    compare(Model.requestAgent(" do\nthing "),
            {cmd: "agent", task: "do thing"})
    compare(Model.requestAgent("   "), null)
    compare(Model.requestCancel(" task-1 "),
            {cmd: "task_cancel", name: "task-1"})
    compare(Model.requestCancel(""), null)
    compare(Model.requestConfigSet("ui.theme", "light"),
            {cmd: "config", set: {"ui.theme": "light"}})
    compare(Model.requestConfigSet("", "x"), null)
    compare(Model.requestReceipts(), {cmd: "receipts"})
    compare(Model.requestReceipt(" t42 "), {cmd: "receipt", turn: "t42"})
    compare(Model.requestReceipt("   "), null)
  }

  function test_receipts_never_promote_unproven_to_done() {
    compare(Model.receiptBadgeState("done"), "done")
    compare(Model.receiptBadgeState("failed"), "failed")
    compare(Model.receiptBadgeState("unproven"), "unproven")
    compare(Model.receiptBadgeState("blocked"), "blocked")
    compare(Model.receiptBadgeState("limit"), "limit")
    compare(Model.receiptBadgeState("cancelled"), "cancelled")
    compare(Model.receiptBadgeState("anything_else"), "notDone")
    compare(Model.receiptStatusKey("unproven"), "ui.badge.unproven")
    compare(Model.receiptStatusKey("limit"), "ui.badge.limit")
    compare(Model.proofBadgeState("proven"), "done")
    compare(Model.proofBadgeState("unproven"), "unproven")
    compare(Model.proofBadgeState("none"), "notDone")
    compare(Model.proofKey("proven"), "ui.proof.proven")
    compare(Model.proofKey("unproven"), "ui.proof.unproven")
    compare(Model.proofKey("none"), "ui.proof.none")
    compare(Model.receiptDetail({failing_check: "Window title did not match",
                                 evidence_excerpt: "ignored"}),
            "ui.receipts.detail.failing: Window title did not match")
    compare(Model.receiptDetail({evidence_excerpt: "Saved dialog closed"}),
            "ui.receipts.detail.evidence: Saved dialog closed")
    compare(Model.receiptDetail({summary: "Nothing recorded"}),
            "Nothing recorded")
    compare(Model.receiptDetail(null), "")
  }
}
