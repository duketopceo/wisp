//! CLI bridge for the GUI receipt queries.
//!
//! Reads a typed GUI request on stdin and returns the same JSON envelope shape
//! sent over the daemon socket. Missing trace data is an application-level
//! error (`ok: false`), not a process crash.

use serde_json::{json, Value};
use std::io::Read;
use std::path::PathBuf;
use wisp_ipc::Request;
use wisp_proof::{list_receipts, read_receipt, ReceiptError};

fn stdin_request() -> Result<Request, String> {
    let mut raw = String::new();
    std::io::stdin()
        .read_to_string(&mut raw)
        .map_err(|e| format!("could not read stdin: {e}"))?;
    Request::parse(&raw).map_err(|e| format!("invalid request: {e}"))
}

fn path_arg(args: &[String]) -> PathBuf {
    let mut path = String::new();
    let mut it = args.iter();
    while let Some(arg) = it.next() {
        if arg == "--path" {
            path = it.next().cloned().unwrap_or_default();
        }
    }
    if path.is_empty() {
        crate::config::data_dir().join("trace.jsonl")
    } else {
        PathBuf::from(path)
    }
}

fn error_text(err: ReceiptError) -> String {
    err.to_string()
}

fn emit(value: Value) -> i32 {
    match serde_json::to_string(&value) {
        Ok(out) => {
            println!("{out}");
            0
        }
        Err(e) => {
            eprintln!("could not encode receipt reply: {e}");
            1
        }
    }
}

pub fn main(args: &[String]) -> i32 {
    let req = match stdin_request() {
        Ok(req) => req,
        Err(e) => {
            eprintln!("{e}");
            return 2;
        }
    };
    let path = path_arg(args);
    match req {
        Request::Receipts => match list_receipts(&path) {
            Ok(receipts) => emit(json!({"ok": true, "receipts": receipts})),
            Err(err) => emit(json!({"ok": false, "error": error_text(err)})),
        },
        Request::Receipt { turn } => match read_receipt(&path, &turn) {
            Ok(receipt) => emit(json!({"ok": true, "receipt": receipt})),
            Err(err) => emit(json!({"ok": false, "error": error_text(err)})),
        },
        _ => {
            eprintln!("usage: wispd receipts [--path FILE] < request.json");
            2
        }
    }
}
