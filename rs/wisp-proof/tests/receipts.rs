use serde_json::json;
use std::fs;
use wisp_proof::{list_receipts, read_receipt, ReceiptError};

fn temp_path(name: &str) -> std::path::PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "wisp-receipts-test-{}-{}",
        std::process::id(),
        name
    ));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir.join("trace.jsonl")
}

fn write_events(path: &std::path::Path, events: &[serde_json::Value]) {
    let text = events
        .iter()
        .map(|event| serde_json::to_string(event).unwrap())
        .collect::<Vec<_>>()
        .join("\n");
    fs::write(path, text + "\n").unwrap();
}

fn proof_event(turn: &str, passed: bool, labels: &[&str], holds: &[bool]) -> serde_json::Value {
    json!({
        "ts": "2026-12-29T04:00:00+00:00",
        "turn": turn,
        "step": "proof",
        "kind": "act",
        "ms": 4,
        "data": {
            "checks": ["shows", "shows"],
            "labels": labels,
            "holds": holds,
            "new": holds,
            "passed": passed,
            "snapshot_id": "obs-1"
        },
        "snapshot_id": "obs-1"
    })
}

fn receipt_event(turn: &str, task: &str, status: &str, summary: &str) -> serde_json::Value {
    json!({
        "ts": "2026-12-29T04:00:01+00:00",
        "turn": turn,
        "step": "engine_receipt",
        "kind": "engine",
        "ms": null,
        "data": {
            "receipt": {
                "turn_id": turn,
                "task": task,
                "status": status,
                "summary": summary
            }
        }
    })
}

#[test]
fn completed_turn_shows_proof_evidence_and_steps() {
    let path = temp_path("completed");
    write_events(
        &path,
        &[
            json!({
                "ts": "2026-12-29T03:59:59+00:00",
                "turn": "t-done",
                "step": "click",
                "kind": "tool",
                "ms": 18,
                "data": {"line": "Clicked Save"}
            }),
            proof_event("t-done", true, &["shows \"Saved\""], &[true]),
            receipt_event("t-done", "Save the note", "completed", "Saved the note"),
        ],
    );
    let list = list_receipts(&path).unwrap();
    assert_eq!(list.len(), 1);
    let summary = &list[0];
    assert_eq!(summary.turn_id, "t-done");
    assert_eq!(summary.task, "Save the note");
    assert_eq!(summary.status, "done");
    assert_eq!(summary.proof_status, "proven");
    assert_eq!(summary.evidence_excerpt, "shows \"Saved\"");
    assert_eq!(summary.failing_check, "");
    assert_eq!(summary.step_count, 3);

    let detail = read_receipt(&path, "t-done").unwrap();
    assert_eq!(detail.steps.len(), 3);
    assert_eq!(detail.steps[0].detail, "Clicked Save");
    assert_eq!(detail.steps[1].detail, "Proof passed: shows \"Saved\"");
    assert!(detail.steps[2]
        .detail
        .starts_with("Receipt recorded: completed"));
    assert_eq!(detail.steps[1].snapshot_id.as_deref(), Some("obs-1"));
}

#[test]
fn failed_turn_names_the_failing_check_without_success() {
    let path = temp_path("failed");
    write_events(
        &path,
        &[
            proof_event(
                "t-fail",
                false,
                &["shows \"Saved\"", "gone \"Draft\""],
                &[false, true],
            ),
            receipt_event("t-fail", "Save the note", "unproven", "UNPROVEN: not saved"),
        ],
    );
    let summary = &list_receipts(&path).unwrap()[0];
    assert_eq!(summary.status, "unproven");
    assert_eq!(summary.proof_status, "unproven");
    assert_eq!(summary.failing_check, "shows \"Saved\"");
    assert_eq!(summary.evidence_excerpt, "");
    let detail = read_receipt(&path, "t-fail").unwrap();
    assert_eq!(detail.steps[0].detail, "Proof failed: shows \"Saved\"");
}

#[test]
fn failed_proof_with_unknown_check_is_named_as_failing() {
    let path = temp_path("unknown-check");
    write_events(
        &path,
        &[
            proof_event("t-unknown", false, &["shows \"Saved\""], &[]),
            receipt_event("t-unknown", "Save", "unproven", "UNPROVEN"),
        ],
    );
    let summary = &list_receipts(&path).unwrap()[0];
    assert_eq!(summary.failing_check, "shows \"Saved\"");
    assert_eq!(summary.evidence_excerpt, "");
}

#[test]
fn completed_without_proof_is_not_shown_as_done() {
    let path = temp_path("no-proof");
    write_events(
        &path,
        &[receipt_event(
            "t-none",
            "Save the note",
            "completed",
            "Saved the note",
        )],
    );
    let summary = &list_receipts(&path).unwrap()[0];
    assert_eq!(summary.status, "unproven");
    assert_eq!(summary.proof_status, "none");
    assert_eq!(summary.failing_check, "No proof evidence was recorded.");
}

#[test]
fn unproven_status_wins_even_if_a_proof_passed() {
    let path = temp_path("status-wins");
    write_events(
        &path,
        &[
            proof_event("t-block", true, &["shows \"Saved\""], &[true]),
            receipt_event("t-block", "Save the note", "blocked", "Stopped at confirm"),
        ],
    );
    let summary = &list_receipts(&path).unwrap()[0];
    assert_eq!(summary.status, "blocked");
    assert_eq!(summary.proof_status, "proven");
}

#[test]
fn receipts_are_newest_first() {
    let path = temp_path("order");
    write_events(
        &path,
        &[
            proof_event("t-old", true, &["shows \"Old\""], &[true]),
            receipt_event("t-old", "Old task", "completed", "old"),
            proof_event("t-new", true, &["shows \"New\""], &[true]),
            receipt_event("t-new", "New task", "completed", "new"),
        ],
    );
    let ids: Vec<String> = list_receipts(&path)
        .unwrap()
        .into_iter()
        .map(|r| r.turn_id)
        .collect();
    assert_eq!(ids, vec!["t-new", "t-old"]);
}

#[test]
fn rust_proof_trace_evidence_is_used() {
    let path = temp_path("rust-proof");
    write_events(
        &path,
        &[
            json!({
                "ts": "2026-12-29T04:00:00+00:00",
                "turn": "t-rust",
                "step": "done",
                "kind": "proof",
                "ms": null,
                "data": {
                    "passed": true,
                    "status": "proven",
                    "reason": "",
                    "snapshot_id": "obs-9",
                    "evidence": [{"snapshot_id": "obs-9", "check": "shows", "detail": "shows \"Done\" in obs-9"}]
                },
                "snapshot_id": "obs-9"
            }),
            receipt_event("t-rust", "Finish", "completed", "Done"),
        ],
    );
    let summary = &list_receipts(&path).unwrap()[0];
    assert_eq!(summary.status, "done");
    assert_eq!(summary.evidence_excerpt, "shows \"Done\" in obs-9");
}

#[test]
fn missing_trace_is_a_distinct_error() {
    let path = temp_path("missing").with_file_name("absent.jsonl");
    assert_eq!(
        list_receipts(&path).unwrap_err(),
        ReceiptError::MissingTrace
    );
    assert_eq!(
        read_receipt(&path, "t1").unwrap_err(),
        ReceiptError::MissingTrace
    );
    assert_eq!(
        ReceiptError::MissingTrace.to_string(),
        "Trace file not found."
    );
}

#[test]
fn unknown_turn_is_not_found_and_malformed_lines_are_ignored() {
    let path = temp_path("unknown");
    let good = serde_json::to_string(&receipt_event("t1", "Task", "failed", "boom")).unwrap();
    fs::write(&path, format!("not json\n{good}\n{{\"turn\":\"t1\"}}\n")).unwrap();
    let list = list_receipts(&path).unwrap();
    assert_eq!(list.len(), 1);
    assert_eq!(list[0].status, "failed");
    let err = read_receipt(&path, "missing").unwrap_err();
    assert_eq!(err, ReceiptError::TurnNotFound("missing".into()));
    assert_eq!(
        err.to_string(),
        "No trace steps were recorded for turn missing."
    );
}
