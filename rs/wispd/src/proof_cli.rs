//! CLI bridge for completion proofs and replayable trace records.
//!
//! Python calls these subcommands during migration. Each proof carries the
//! observation snapshot it read, and trace events are written by wisp-proof.

use serde::Deserialize;
use serde_json::{json, Value};
use std::io::Read;
use wisp_proof::{verify, Observation, ProofRequest, TraceWriter};

#[derive(Deserialize)]
struct VerifyInput {
    request: ProofRequest,
    current: Observation,
    #[serde(default)]
    baseline: Option<Observation>,
}

#[derive(Deserialize)]
struct TraceInput {
    turn: String,
    step: String,
    kind: String,
    #[serde(default)]
    data: Option<Value>,
    #[serde(default)]
    ms: Option<i64>,
    #[serde(default)]
    snapshot_id: Option<String>,
}

fn stdin_json<T: for<'de> Deserialize<'de>>() -> Result<T, String> {
    let mut raw = String::new();
    std::io::stdin()
        .read_to_string(&mut raw)
        .map_err(|e| format!("could not read stdin: {e}"))?;
    serde_json::from_str(&raw).map_err(|e| format!("invalid json: {e}"))
}

fn fail(message: &str, code: i32) -> i32 {
    eprintln!("{message}");
    code
}

pub fn main(args: &[String]) -> i32 {
    match args.first().map(|s| s.as_str()) {
        Some("verify") => verify_cmd(),
        Some("schema") => {
            println!("{}", json!({
                "checks": ["shows", "gone", "browser_dom", "filesystem_exists", "filesystem_changed"],
                "trace_schema": {"ts": "string", "turn": "string", "step": "string", "kind": "string", "ms": "int|null", "data": "object", "snapshot_id": "string|absent"}
            }));
            0
        }
        _ => fail("usage: wispd proof [verify|schema]", 2),
    }
}

fn verify_cmd() -> i32 {
    let input: VerifyInput = match stdin_json() {
        Ok(v) => v,
        Err(e) => return fail(&e, 2),
    };
    let result = verify(&input.request, &input.current, input.baseline.as_ref());
    match serde_json::to_string(&result) {
        Ok(s) => {
            println!("{s}");
            0
        }
        Err(e) => fail(&format!("could not encode proof: {e}"), 1),
    }
}

pub fn trace_emit(args: &[String]) -> i32 {
    let mut path = String::new();
    let mut it = args.iter();
    while let Some(a) = it.next() {
        if a == "--path" {
            path = it.next().cloned().unwrap_or_default();
        }
    }
    let input: TraceInput = match stdin_json() {
        Ok(v) => v,
        Err(e) => return fail(&e, 2),
    };
    let writer = if path.is_empty() {
        TraceWriter::new(default_trace_path())
    } else {
        TraceWriter::new(path)
    };
    let event = writer.emit_with_snapshot(
        &input.turn,
        &input.step,
        &input.kind,
        input.data.unwrap_or_else(|| json!({})),
        input.ms,
        input.snapshot_id,
    );
    match event {
        Ok(ev) => match serde_json::to_string(&ev) {
            Ok(s) => {
                println!("{s}");
                0
            }
            Err(e) => fail(&format!("could not encode trace event: {e}"), 1),
        },
        Err(e) => fail(&format!("could not write trace: {e}"), 1),
    }
}

fn default_trace_path() -> std::path::PathBuf {
    let base = std::env::var("XDG_DATA_HOME")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|_| {
            std::env::var("HOME")
                .map(|h| std::path::PathBuf::from(h).join(".local/share"))
                .unwrap_or_else(|_| std::path::PathBuf::from("."))
        });
    base.join("wisp").join("trace.jsonl")
}
