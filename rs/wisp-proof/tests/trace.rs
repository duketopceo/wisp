use serde_json::json;
use std::fs;
use wisp_proof::{verify, Check, Observation, ProofRequest, TraceWriter};

fn temp_path(name: &str) -> std::path::PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "wisp-proof-test-{}-{}",
        std::process::id(),
        name
    ));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir.join("trace.jsonl")
}

#[test]
fn trace_emit_and_read_filter_round_trip() {
    let path = temp_path("roundtrip");
    let writer = TraceWriter::new(&path);
    writer
        .emit("t1", "listen_start", "lifecycle", json!({"seconds": 5}), Some(12))
        .unwrap();
    writer.emit("t2", "tool_call", "tool", json!({}), None).unwrap();
    let all = writer.read(50, "", "");
    assert_eq!(all.len(), 2);
    for key in ["ts", "turn", "step", "kind", "ms", "data"] {
        assert!(all[0].get(key).is_some(), "missing {key}");
    }
    assert!(all[1].get("snapshot_id").is_none());
    assert_eq!(writer.read(50, "t1", "").len(), 1);
    assert_eq!(writer.read(50, "", "tool").len(), 1);
    assert_eq!(writer.read(1, "", "").len(), 1);
}

#[test]
fn trace_clips_long_data_and_rotates() {
    let path = temp_path("clip");
    let writer = TraceWriter::with_limits(&path, 512, 64);
    writer
        .emit("t1", "x", "brain", json!({"big": "z".repeat(200)}), None)
        .unwrap();
    let events = writer.read(10, "", "");
    let big = events[0]["data"]["big"].as_str().unwrap();
    assert!(big.len() <= 68, "{}", big.len());
    assert!(big.ends_with('…'));

    fs::write(&path, "x".repeat(600)).unwrap();
    writer.emit("t1", "y", "tool", json!({}), None).unwrap();
    let prev = path.parent().unwrap().join("trace.1.jsonl");
    assert!(prev.exists());
    assert_eq!(writer.read(10, "", "").len(), 1);
}

#[test]
fn proof_trace_event_carries_snapshot_and_status() {
    let path = temp_path("proof");
    let writer = TraceWriter::new(&path);
    let base = Observation::window("obs-1", ["Start"]);
    let now = Observation::window("obs-2", ["Done"]);
    let request = ProofRequest {
        snapshot_id: "obs-2".into(),
        baseline_snapshot_id: Some("obs-1".into()),
        check: Check::Shows { text: "Done".into() },
        typed: vec![],
        pending: vec![],
        scrolled: false,
        require_baseline: true,
    };
    let result = verify(&request, &now, Some(&base));
    let event = writer.record_proof("turn-1", "done", &result).unwrap();
    assert_eq!(event.snapshot_id.as_deref(), Some("obs-2"));
    let events = writer.read(10, "turn-1", "proof");
    assert_eq!(events.len(), 1);
    assert_eq!(events[0]["snapshot_id"], json!("obs-2"));
    assert_eq!(events[0]["data"]["status"], json!("proven"));
    assert_eq!(events[0]["data"]["snapshot_id"], json!("obs-2"));
    assert_eq!(events[0]["data"]["passed"], json!(true));
}

#[test]
fn malformed_trace_lines_are_skipped() {
    let path = temp_path("malformed");
    fs::write(
        &path,
        "{\"ok\":1}\nnot json\n{\"ts\":\"t\",\"turn\":\"a\",\"step\":\"s\",\"kind\":\"k\",\"ms\":null,\"data\":{}}\n",
    )
    .unwrap();
    let writer = TraceWriter::new(&path);
    assert_eq!(writer.read(10, "", "").len(), 1);
}
