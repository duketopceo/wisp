//! Read past turns from the replayable trace.
//!
//! The receipt view is derived from real trace events: the engine receipt
//! supplies task and status, and the proof event supplies the named evidence
//! or failing check. Nothing here invents success when proof is absent.

use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::fmt;
use std::path::Path;

const EXCERPT_CHARS: usize = 240;

/// Why a turn's trace could not be read.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ReceiptError {
    MissingTrace,
    TurnNotFound(String),
    Unreadable(String),
}

impl fmt::Display for ReceiptError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::MissingTrace => write!(f, "Trace file not found."),
            Self::TurnNotFound(turn) => {
                write!(f, "No trace steps were recorded for turn {turn}.")
            }
            Self::Unreadable(reason) => write!(f, "Could not read trace: {reason}"),
        }
    }
}

/// One past turn as shown in the receipts list.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct ReceiptSummary {
    pub turn_id: String,
    pub task: String,
    pub status: String,
    pub summary: String,
    pub proof_status: String,
    pub evidence_excerpt: String,
    pub failing_check: String,
    pub ts: String,
    pub step_count: usize,
}

/// One trace event formatted for the receipt detail view.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct TraceStepView {
    pub ts: String,
    pub step: String,
    pub kind: String,
    pub detail: String,
    pub ms: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub snapshot_id: Option<String>,
}

/// A turn summary plus its ordered trace steps.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct ReceiptView {
    #[serde(flatten)]
    pub summary: ReceiptSummary,
    pub steps: Vec<TraceStepView>,
}

struct Event {
    ts: String,
    turn: String,
    step: String,
    kind: String,
    ms: Option<i64>,
    data: Value,
    snapshot_id: Option<String>,
}

struct ProofInfo {
    passed: bool,
    evidence: Vec<String>,
    failing: Vec<String>,
    reason: String,
}

/// Summarize every turn that recorded a proof or engine receipt, newest first.
pub fn list_receipts(path: impl AsRef<Path>) -> Result<Vec<ReceiptSummary>, ReceiptError> {
    let events = load_events(path.as_ref())?;
    let groups = group_turns(events);
    Ok(groups
        .iter()
        .filter_map(|(turn, items)| summarize(turn, items))
        .rev()
        .collect())
}

/// Read one turn's receipt and full ordered trace.
pub fn read_receipt(path: impl AsRef<Path>, turn: &str) -> Result<ReceiptView, ReceiptError> {
    let events = load_events(path.as_ref())?;
    let groups = group_turns(events);
    let Some((_, items)) = groups.iter().find(|(id, _)| id == turn) else {
        return Err(ReceiptError::TurnNotFound(turn.to_string()));
    };
    if !has_receipt_signal(items) {
        return Err(ReceiptError::TurnNotFound(turn.to_string()));
    }
    let summary =
        summarize(turn, items).ok_or_else(|| ReceiptError::TurnNotFound(turn.to_string()))?;
    let steps = items.iter().map(step_view).collect();
    Ok(ReceiptView { summary, steps })
}

fn load_events(path: &Path) -> Result<Vec<Event>, ReceiptError> {
    let text = match std::fs::read_to_string(path) {
        Ok(text) => text,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
            return Err(ReceiptError::MissingTrace)
        }
        Err(e) => return Err(ReceiptError::Unreadable(e.to_string())),
    };
    Ok(text
        .lines()
        .filter_map(|line| serde_json::from_str::<Value>(line).ok())
        .filter_map(event_from_value)
        .collect())
}

fn event_from_value(value: Value) -> Option<Event> {
    let turn = value.get("turn")?.as_str()?.to_string();
    let step = value.get("step")?.as_str()?.to_string();
    let kind = value.get("kind")?.as_str()?.to_string();
    let ts = value
        .get("ts")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let ms = value.get("ms").and_then(Value::as_i64);
    let data = value.get("data").cloned().unwrap_or_else(|| Value::Null);
    let snapshot_id = value
        .get("snapshot_id")
        .and_then(|v| v.as_str())
        .map(str::to_string);
    Some(Event {
        ts,
        turn,
        step,
        kind,
        ms,
        data,
        snapshot_id,
    })
}

fn group_turns(events: Vec<Event>) -> Vec<(String, Vec<Event>)> {
    let mut groups: Vec<(String, Vec<Event>)> = Vec::new();
    for event in events {
        let turn = event.turn.clone();
        if let Some((_, items)) = groups.iter_mut().find(|(id, _)| *id == turn) {
            items.push(event);
        } else {
            groups.push((turn, vec![event]));
        }
    }
    groups
}

fn has_receipt_signal(events: &[Event]) -> bool {
    events
        .iter()
        .any(|e| receipt_payload(e).is_some() || proof_info(e).is_some())
}

fn receipt_payload(event: &Event) -> Option<&Value> {
    if event.kind != "engine" || event.step != "engine_receipt" {
        return None;
    }
    event.data.get("receipt").filter(|v| v.is_object())
}

fn is_proof_event(event: &Event) -> bool {
    (event.kind == "act" && event.step == "proof") || event.kind == "proof"
}

fn proof_info(event: &Event) -> Option<ProofInfo> {
    if !is_proof_event(event) {
        return None;
    }
    let data = &event.data;
    let status_passed = data
        .get("status")
        .and_then(|v| v.as_str())
        .map(|s| s == "proven");
    let passed = data
        .get("passed")
        .and_then(Value::as_bool)
        .or(status_passed)?;
    let labels = string_list(data.get("labels"));
    let checks = string_list(data.get("checks"));
    let names = if labels.is_empty() { checks } else { labels };
    let holds = data
        .get("holds")
        .and_then(Value::as_array)
        .map(|items| items.iter().map(Value::as_bool).collect::<Vec<_>>())
        .unwrap_or_default();
    let mut evidence = Vec::new();
    let mut failing = Vec::new();
    for (i, name) in names.iter().enumerate() {
        match holds.get(i).copied().flatten() {
            Some(false) => failing.push(name.clone()),
            None if !passed => failing.push(name.clone()),
            _ if passed => evidence.push(name.clone()),
            _ => {}
        }
    }
    if evidence.is_empty() {
        if let Some(items) = data.get("evidence").and_then(Value::as_array) {
            for item in items {
                if let Some(detail) = item.get("detail").and_then(Value::as_str) {
                    evidence.push(detail.to_string());
                }
            }
        }
    }
    let reason = data
        .get("reason")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_string();
    if !passed && failing.is_empty() {
        if let Some(first) = names.first() {
            failing.push(first.clone());
        } else if !reason.is_empty() {
            failing.push(reason.clone());
        }
    }
    Some(ProofInfo {
        passed,
        evidence,
        failing,
        reason,
    })
}

fn string_list(value: Option<&Value>) -> Vec<String> {
    value
        .and_then(Value::as_array)
        .map(|items| {
            items
                .iter()
                .filter_map(|v| v.as_str())
                .map(str::to_string)
                .collect()
        })
        .unwrap_or_default()
}

fn summarize(turn: &str, events: &[Event]) -> Option<ReceiptSummary> {
    let receipt = events.iter().rev().find_map(receipt_payload);
    let proof = events.iter().rev().find_map(proof_info);
    if receipt.is_none() && proof.is_none() {
        return None;
    }
    let raw_status = receipt
        .and_then(|r| r.get("status"))
        .and_then(Value::as_str)
        .unwrap_or("");
    let status = normalize_status(raw_status, proof.as_ref());
    let task = receipt
        .and_then(|r| r.get("task"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .unwrap_or_else(|| format!("Turn {turn}"));
    let mut summary = receipt
        .and_then(|r| r.get("summary"))
        .and_then(Value::as_str)
        .map(str::trim)
        .unwrap_or("")
        .to_string();
    if summary.is_empty() {
        summary = match status.as_str() {
            "done" => "Proof passed.".to_string(),
            "unproven" => "Proof did not pass.".to_string(),
            _ => String::new(),
        };
    }
    let proof_status = match proof.as_ref() {
        Some(p) if p.passed => "proven",
        Some(_) => "unproven",
        None => "none",
    }
    .to_string();
    let evidence = proof
        .as_ref()
        .filter(|p| p.passed)
        .map(|p| p.evidence.join("; "))
        .unwrap_or_default();
    let mut failing = proof
        .as_ref()
        .filter(|p| !p.passed)
        .map(|p| p.failing.join("; "))
        .unwrap_or_default();
    if failing.is_empty() {
        if let Some(p) = proof.as_ref().filter(|p| !p.passed) {
            failing = p.reason.clone();
        }
    }
    if status == "unproven" && proof.is_none() {
        failing = "No proof evidence was recorded.".to_string();
    }
    let ts = events.last().map(|e| e.ts.clone()).unwrap_or_default();
    Some(ReceiptSummary {
        turn_id: turn.to_string(),
        task,
        status,
        summary: truncate(&summary, EXCERPT_CHARS),
        proof_status,
        evidence_excerpt: truncate(&evidence, EXCERPT_CHARS),
        failing_check: truncate(&failing, EXCERPT_CHARS),
        ts,
        step_count: events.len(),
    })
}

fn normalize_status(raw: &str, proof: Option<&ProofInfo>) -> String {
    let proof_passed = proof.map(|p| p.passed);
    match raw.trim().to_ascii_lowercase().as_str() {
        "completed" | "acted" | "done" => {
            if proof_passed == Some(true) {
                "done".to_string()
            } else {
                "unproven".to_string()
            }
        }
        "unproven" => "unproven".to_string(),
        "blocked" | "refused" | "denied" => "blocked".to_string(),
        "interrupted" | "cancelled" | "canceled" => "cancelled".to_string(),
        "limit" | "aborted" | "stalled" => "limit".to_string(),
        "failed" => "failed".to_string(),
        "" => match proof_passed {
            Some(true) => "done".to_string(),
            _ => "unproven".to_string(),
        },
        _ => "failed".to_string(),
    }
}

fn step_view(event: &Event) -> TraceStepView {
    TraceStepView {
        ts: event.ts.clone(),
        step: event.step.clone(),
        kind: event.kind.clone(),
        detail: step_detail(event),
        ms: event.ms,
        snapshot_id: event.snapshot_id.clone(),
    }
}

fn step_detail(event: &Event) -> String {
    if let Some(receipt) = receipt_payload(event) {
        let status = receipt
            .get("status")
            .and_then(Value::as_str)
            .unwrap_or("unknown");
        let summary = receipt.get("summary").and_then(Value::as_str).unwrap_or("");
        let line = if summary.is_empty() {
            format!("Receipt recorded: {status}")
        } else {
            format!("Receipt recorded: {status} — {summary}")
        };
        return truncate(&one_line(&line), EXCERPT_CHARS);
    }
    if let Some(proof) = proof_info(event) {
        let line = if proof.passed {
            let evidence = if proof.evidence.is_empty() {
                "passed".to_string()
            } else {
                proof.evidence.join("; ")
            };
            format!("Proof passed: {evidence}")
        } else {
            let failing = if proof.failing.is_empty() {
                proof.reason.clone()
            } else {
                proof.failing.join("; ")
            };
            format!("Proof failed: {failing}")
        };
        return truncate(&one_line(&line), EXCERPT_CHARS);
    }
    if event.kind == "engine" && event.step == "engine_degraded" {
        let reason = event
            .data
            .get("reason")
            .and_then(Value::as_str)
            .unwrap_or("engine degraded");
        return truncate(&one_line(reason), EXCERPT_CHARS);
    }
    if let Some(detail) = event.data.get("detail").and_then(Value::as_str) {
        return truncate(&one_line(detail), EXCERPT_CHARS);
    }
    if let Some(line) = event.data.get("line").and_then(Value::as_str) {
        return truncate(&one_line(line), EXCERPT_CHARS);
    }
    let compact = serde_json::to_string(&event.data).unwrap_or_default();
    truncate(&one_line(&compact), EXCERPT_CHARS)
}

fn one_line(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn truncate(text: &str, limit: usize) -> String {
    if text.chars().count() <= limit {
        return text.to_string();
    }
    let kept: String = text.chars().take(limit.saturating_sub(1)).collect();
    format!("{kept}…")
}
