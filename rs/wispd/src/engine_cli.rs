//! JSON-line session bridge for the Rust turn engine.
//!
//! Each stdin line is one engine operation. Each stdout line is the matching
//! response. Python adapters keep one process per turn so the engine owns all
//! freshness, guard, proof, and receipt state.

use serde_json::Value;
use std::io::{BufRead, Write};
use wisp_engine::{session_response, Engine, Limits};

pub fn main(args: &[String]) -> i32 {
    let mut task = String::new();
    let mut limits = Limits::default();
    let mut it = args.iter();
    while let Some(arg) = it.next() {
        match arg.as_str() {
            "--task" => task = it.next().cloned().unwrap_or_default(),
            "--max-turns" => {
                if let Some(v) = it.next().and_then(|v| v.parse().ok()) {
                    limits.max_turns = v;
                }
            }
            "--max-steps" => {
                if let Some(v) = it.next().and_then(|v| v.parse().ok()) {
                    limits.max_steps = v;
                }
            }
            "--max-errors" => {
                if let Some(v) = it.next().and_then(|v| v.parse().ok()) {
                    limits.max_errors = v;
                }
            }
            "--max-done-refusals" => {
                if let Some(v) = it.next().and_then(|v| v.parse().ok()) {
                    limits.max_done_refusals = v;
                }
            }
            _ => {
                eprintln!("usage: wispd engine [--task TEXT] [--max-turns N] [--max-steps N] [--max-errors N] [--max-done-refusals N]");
                return 2;
            }
        }
    }
    let mut engine = Engine::new(task, limits);
    let stdin = std::io::stdin();
    let stdout = std::io::stdout();
    let mut out = std::io::BufWriter::new(stdout.lock());
    for line in stdin.lock().lines() {
        let line = match line {
            Ok(line) => line,
            Err(e) => {
                eprintln!("engine stdin failed: {e}");
                return 1;
            }
        };
        if line.trim().is_empty() {
            continue;
        }
        let response: Value = match serde_json::from_str::<Value>(&line) {
            Ok(req) => session_response(&mut engine, &req),
            Err(e) => serde_json::json!({"ok": false, "error": format!("invalid json: {e}")}),
        };
        if writeln!(out, "{response}").is_err() || out.flush().is_err() {
            return 0;
        }
    }
    0
}
