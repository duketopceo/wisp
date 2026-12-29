//! The turn state machine for Wisp engine v3.
//!
//! The engine owns turn order, observation freshness, guard gates, step
//! accounting, and receipts. Model output and device I/O arrive through
//! adapters; a plan never executes an action without a fresh observation and
//! an explicit guard decision.

use std::collections::HashSet;
use std::time::{SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use wisp_proof::{verify, Check, Observation, ProofRequest, ProofResult, ProofStatus};

pub const DEFAULT_MAX_TURNS: usize = 6;
pub const DEFAULT_MAX_STEPS: usize = 24;
pub const DEFAULT_MAX_ERRORS: usize = 3;
pub const DEFAULT_MAX_DONE_REFUSALS: usize = 2;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Limits {
    #[serde(default = "default_max_turns")]
    pub max_turns: usize,
    #[serde(default = "default_max_steps")]
    pub max_steps: usize,
    #[serde(default = "default_max_errors")]
    pub max_errors: usize,
    #[serde(default = "default_max_done_refusals")]
    pub max_done_refusals: usize,
}

fn default_max_turns() -> usize {
    DEFAULT_MAX_TURNS
}
fn default_max_steps() -> usize {
    DEFAULT_MAX_STEPS
}
fn default_max_errors() -> usize {
    DEFAULT_MAX_ERRORS
}
fn default_max_done_refusals() -> usize {
    DEFAULT_MAX_DONE_REFUSALS
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            max_turns: DEFAULT_MAX_TURNS,
            max_steps: DEFAULT_MAX_STEPS,
            max_errors: DEFAULT_MAX_ERRORS,
            max_done_refusals: DEFAULT_MAX_DONE_REFUSALS,
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Command {
    pub verb: String,
    #[serde(default)]
    pub args: Value,
    #[serde(default)]
    pub raw: String,
}

impl Command {
    pub fn new(verb: impl Into<String>, args: Value) -> Self {
        let verb = verb.into();
        let raw = format!("{verb} {}", args);
        Self {
            verb,
            args,
            raw: raw.trim().to_string(),
        }
    }

    pub fn summary(&self) -> String {
        self.args
            .get("summary")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string()
    }

    pub fn checks(&self) -> Vec<Check> {
        self.args
            .get("checks")
            .cloned()
            .and_then(|v| serde_json::from_value::<Vec<Check>>(v).ok())
            .unwrap_or_default()
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Default)]
pub struct Plan {
    #[serde(default)]
    pub commands: Vec<Command>,
    #[serde(default)]
    pub reply: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct ActionResult {
    pub changed: bool,
    #[serde(default = "default_true")]
    pub ok: bool,
    #[serde(default)]
    pub result: String,
}

fn default_true() -> bool {
    true
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "decision", rename_all = "snake_case")]
pub enum GuardDecision {
    Allow,
    Deny {
        reason: String,
        #[serde(default)]
        stop: bool,
    },
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum ReceiptStatus {
    Running,
    Completed,
    Failed,
    Blocked,
    Unproven,
    Interrupted,
    Limit,
}

impl ReceiptStatus {
    pub fn terminal(self) -> bool {
        !matches!(self, Self::Running)
    }

    pub fn parse(raw: &str) -> Self {
        match raw.trim().to_ascii_lowercase().as_str() {
            "completed" | "acted" | "done" => Self::Completed,
            "blocked" | "refused" | "denied" => Self::Blocked,
            "unproven" => Self::Unproven,
            "interrupted" | "cancelled" | "canceled" => Self::Interrupted,
            "limit" | "aborted" | "stalled" => Self::Limit,
            _ => Self::Failed,
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct ReceiptStep {
    pub index: usize,
    pub verb: String,
    #[serde(default)]
    pub args: Value,
    #[serde(default)]
    pub raw: String,
    pub status: String,
    #[serde(default)]
    pub result: String,
    #[serde(default)]
    pub snapshot_id: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Receipt {
    pub turn_id: String,
    pub task: String,
    pub status: ReceiptStatus,
    #[serde(default)]
    pub summary: String,
    #[serde(default)]
    pub steps: Vec<ReceiptStep>,
    pub turns: usize,
    pub observations: usize,
    pub proofs: usize,
    pub done_refusals: usize,
    #[serde(default)]
    pub final_snapshot_id: String,
    pub started_at_ms: u64,
    pub finished_at_ms: u64,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum EngineEvent {
    Started {
        turn_id: String,
        task: String,
    },
    TurnBegan {
        turn: usize,
    },
    Observed {
        snapshot_id: String,
        observed: usize,
    },
    ObservationLost {
        snapshot_id: String,
        reason: String,
    },
    GuardDenied {
        verb: String,
        raw: String,
        reason: String,
        snapshot_id: String,
        stopped: bool,
    },
    Rejected {
        verb: String,
        raw: String,
        reason: String,
    },
    Action {
        verb: String,
        raw: String,
        changed: bool,
        ok: bool,
        result: String,
        snapshot_id: String,
    },
    Plan {
        turn: usize,
        commands: usize,
        reply: String,
    },
    Proof {
        snapshot_id: String,
        passed: bool,
        status: ProofStatus,
        reason: String,
        evidence: Vec<wisp_proof::EvidenceItem>,
    },
    Stopped {
        status: ReceiptStatus,
        reason: String,
    },
    Receipt {
        receipt: Receipt,
    },
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "decision", rename_all = "snake_case")]
pub enum CommandDecision {
    Say,
    Wait,
    Done,
    Act { snapshot_id: String },
    Reobserve { reason: String },
    Stop { status: ReceiptStatus },
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct EngineError(pub String);

impl std::fmt::Display for EngineError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for EngineError {}

fn err(message: impl Into<String>) -> EngineError {
    EngineError(message.into())
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

/// Actions that point at screen coordinates need a fresh observation.
pub fn needs_fresh_view(command: &Command) -> bool {
    if matches!(
        command.verb.as_str(),
        "wait" | "say" | "done" | "inspect" | "point" | "circle" | "arrow"
            | "browser"
    ) {
        return false;
    }
    if command.verb == "scroll" {
        return false;
    }
    command.args.get("x").is_some() || command.args.get("x1").is_some()
}

fn sensitive_verb(verb: &str) -> bool {
    matches!(verb, "type" | "type_text" | "type_el")
}

fn receipt_args(command: &Command) -> Value {
    let mut args = command.args.clone();
    if sensitive_verb(&command.verb) {
        if let Some(map) = args.as_object_mut() {
            if map.contains_key("text") {
                map.insert("text".to_string(), json!("[redacted]"));
            }
        }
    }
    args
}

fn redact_secret(command: &Command, text: &str) -> String {
    if !sensitive_verb(&command.verb) {
        return text.to_string();
    }
    match command.args.get("text").and_then(|v| v.as_str()) {
        Some(secret) if !secret.is_empty() => text.replace(secret, "[redacted]"),
        _ => text.to_string(),
    }
}

fn receipt_raw(command: &Command) -> String {
    if sensitive_verb(&command.verb) {
        format!("{} [redacted]", command.verb)
    } else {
        command.raw.clone()
    }
}

fn screen_safe(verb: &str) -> bool {
    matches!(
        verb,
        "wait" | "say" | "done" | "inspect" | "point" | "circle" | "arrow"
            | "browser"
    )
}

#[derive(Clone, Debug)]
pub struct Engine {
    turn_id: String,
    task: String,
    limits: Limits,
    turn: usize,
    steps: usize,
    errors: usize,
    observations: usize,
    proofs: usize,
    done_refusals: usize,
    current: Option<Observation>,
    baseline: Option<Observation>,
    stale: bool,
    seen_ids: HashSet<String>,
    pending: Option<Command>,
    waiting_for_action: bool,
    typed: Vec<String>,
    history: Vec<String>,
    receipt_steps: Vec<ReceiptStep>,
    status: ReceiptStatus,
    summary: String,
    started_at_ms: u64,
    finished_at_ms: u64,
    events: Vec<EngineEvent>,
}

impl Engine {
    pub fn new(task: impl Into<String>, limits: Limits) -> Self {
        let task = task.into();
        let turn_id = format!("eng-{}", now_ms());
        let mut engine = Self {
            turn_id: turn_id.clone(),
            task: task.clone(),
            limits,
            turn: 0,
            steps: 0,
            errors: 0,
            observations: 0,
            proofs: 0,
            done_refusals: 0,
            current: None,
            baseline: None,
            stale: false,
            seen_ids: HashSet::new(),
            pending: None,
            waiting_for_action: false,
            typed: Vec::new(),
            history: Vec::new(),
            receipt_steps: Vec::new(),
            status: ReceiptStatus::Running,
            summary: String::new(),
            started_at_ms: now_ms(),
            finished_at_ms: 0,
            events: Vec::new(),
        };
        engine.events.push(EngineEvent::Started { turn_id, task });
        engine
    }

    pub fn turn_id(&self) -> &str {
        &self.turn_id
    }

    pub fn status(&self) -> ReceiptStatus {
        self.status
    }

    pub fn is_terminal(&self) -> bool {
        self.status.terminal()
    }

    pub fn current(&self) -> Option<&Observation> {
        self.current.as_ref()
    }

    pub fn stale(&self) -> bool {
        self.stale
    }

    pub fn history(&self) -> &[String] {
        &self.history
    }

    pub fn take_events(&mut self) -> Vec<EngineEvent> {
        std::mem::take(&mut self.events)
    }

    pub fn receipt(&self) -> Receipt {
        Receipt {
            turn_id: self.turn_id.clone(),
            task: self.task.clone(),
            status: self.status,
            summary: self.summary.clone(),
            steps: self.receipt_steps.clone(),
            turns: self.turn,
            observations: self.observations,
            proofs: self.proofs,
            done_refusals: self.done_refusals,
            final_snapshot_id: self
                .current
                .as_ref()
                .map(|o| o.id.clone())
                .unwrap_or_default(),
            started_at_ms: self.started_at_ms,
            finished_at_ms: if self.finished_at_ms == 0 {
                now_ms()
            } else {
                self.finished_at_ms
            },
        }
    }

    pub fn observe(&mut self, observation: Observation) -> Result<Vec<EngineEvent>, EngineError> {
        if observation.id.trim().is_empty() {
            return Err(err("observation snapshot id is empty"));
        }
        if self.seen_ids.contains(&observation.id) {
            return Err(err(format!(
                "observation snapshot id {} was already used",
                observation.id
            )));
        }
        self.seen_ids.insert(observation.id.clone());
        self.observations += 1;
        if observation.source == wisp_proof::SnapshotSource::Browser {
            if self
                .baseline
                .as_ref()
                .is_some_and(|base| base.source != wisp_proof::SnapshotSource::Browser)
            {
                self.baseline = None;
            }
        }
        self.current = Some(observation);
        self.stale = false;
        self.events.push(EngineEvent::Observed {
            snapshot_id: self.current.as_ref().unwrap().id.clone(),
            observed: self.observations,
        });
        Ok(self.take_events())
    }

    pub fn begin_turn(&mut self) -> Result<Vec<EngineEvent>, EngineError> {
        if self.is_terminal() {
            return Err(err("turn is already finished"));
        }
        if self.current.is_none() {
            return Err(err("observe before planning a turn"));
        }
        if self.turn >= self.limits.max_turns {
            self.stop(ReceiptStatus::Limit, "max turns");
            return Ok(self.take_events());
        }
        self.turn += 1;
        self.pending = None;
        self.waiting_for_action = false;
        self.events.push(EngineEvent::TurnBegan { turn: self.turn });
        Ok(self.take_events())
    }

    pub fn plan(&mut self, plan: &Plan) -> Vec<EngineEvent> {
        self.events.push(EngineEvent::Plan {
            turn: self.turn,
            commands: plan.commands.len(),
            reply: plan.reply.clone(),
        });
        self.take_events()
    }

    pub fn check(&mut self, command: &Command) -> Result<CommandDecision, EngineError> {
        if self.is_terminal() {
            return Ok(CommandDecision::Stop {
                status: self.status,
            });
        }
        if self.waiting_for_action {
            return Err(err("previous action still needs a guard decision"));
        }
        if matches!(command.verb.as_str(), "say" | "wait") {
            return Ok(if command.verb == "say" {
                CommandDecision::Say
            } else {
                CommandDecision::Wait
            });
        }
        if command.verb == "done" {
            return Ok(CommandDecision::Done);
        }
        if self.current.is_none() {
            return Ok(CommandDecision::Reobserve {
                reason: "no observation".to_string(),
            });
        }
        if self.stale && needs_fresh_view(command) {
            let sid = self.current.as_ref().unwrap().id.clone();
            self.events.push(EngineEvent::ObservationLost {
                snapshot_id: sid,
                reason: "the screen changed after the last observation".to_string(),
            });
            self.events.push(EngineEvent::Rejected {
                verb: command.verb.clone(),
                raw: receipt_raw(command),
                reason: "stale pointer".to_string(),
            });
            return Ok(CommandDecision::Reobserve {
                reason: "the screen changed after the last observation".to_string(),
            });
        }
        if self.steps >= self.limits.max_steps {
            self.stop(ReceiptStatus::Limit, "max steps");
            return Ok(CommandDecision::Stop {
                status: self.status,
            });
        }
        let sid = self.current.as_ref().unwrap().id.clone();
        self.pending = Some(command.clone());
        self.waiting_for_action = true;
        Ok(CommandDecision::Act { snapshot_id: sid })
    }

    /// Record the guard decision for the pending action. A denied action is
    /// never dispatched. `stop` ends the turn; otherwise the adapter may ask
    /// the planner again.
    pub fn guard(
        &mut self,
        allowed: bool,
        reason: &str,
        stop: bool,
    ) -> Result<Vec<EngineEvent>, EngineError> {
        let command = self
            .pending
            .clone()
            .ok_or_else(|| err("guard called without a pending action"))?;
        if !allowed {
            let sid = self
                .current
                .as_ref()
                .map(|o| o.id.clone())
                .unwrap_or_default();
            let index = self.receipt_steps.len() + 1;
            self.receipt_steps.push(ReceiptStep {
                index,
                verb: command.verb.clone(),
                args: receipt_args(&command),
                raw: receipt_raw(&command),
                status: "denied".to_string(),
                result: redact_secret(&command, reason),
                snapshot_id: sid.clone(),
            });
            self.history.push(format!(
                "{} -> DENIED: {}",
                receipt_raw(&command),
                redact_secret(&command, reason)
            ));
            self.pending = None;
            self.waiting_for_action = false;
            self.events.push(EngineEvent::GuardDenied {
                verb: command.verb.clone(),
                raw: receipt_raw(&command),
                reason: redact_secret(&command, reason),
                snapshot_id: sid,
                stopped: stop,
            });
            if stop {
                self.stop(ReceiptStatus::Blocked, reason);
            }
            return Ok(self.take_events());
        }
        Ok(self.take_events())
    }

    /// Finish the pending action after it has been dispatched.
    pub fn acted(
        &mut self,
        changed: bool,
        ok: bool,
        result: &str,
    ) -> Result<Vec<EngineEvent>, EngineError> {
        let command = self
            .pending
            .clone()
            .ok_or_else(|| err("acted called without a pending action"))?;
        if !self.waiting_for_action {
            return Err(err("action was not allowed by the guard"));
        }
        self.pending = None;
        self.waiting_for_action = false;
        let sid = self
            .current
            .as_ref()
            .map(|o| o.id.clone())
            .unwrap_or_default();
        self.steps += 1;
        if ok {
            self.errors = 0;
        } else {
            self.errors += 1;
        }
        let index = self.receipt_steps.len() + 1;
        self.receipt_steps.push(ReceiptStep {
            index,
            verb: command.verb.clone(),
            args: receipt_args(&command),
            raw: receipt_raw(&command),
            status: if ok { "done" } else { "failed" }.to_string(),
            result: redact_secret(&command, result),
            snapshot_id: sid.clone(),
        });
        let shown = redact_secret(&command, result);
        self.history.push(format!(
            "{} -> {}",
            receipt_raw(&command),
            shown.chars().take(200).collect::<String>()
        ));
        if matches!(command.verb.as_str(), "type" | "type_text" | "type_el") {
            if let Some(text) = command.args.get("text").and_then(|v| v.as_str()) {
                if !text.trim().is_empty() {
                    self.typed.push(text.to_string());
                }
            }
        }
        if changed && !screen_safe(&command.verb) {
            self.stale = true;
            if let Some(current) = self.current.clone() {
                self.baseline = Some(current.clone());
                self.events.push(EngineEvent::ObservationLost {
                    snapshot_id: current.id,
                    reason: "the screen changed".to_string(),
                });
            }
        }
        self.events.push(EngineEvent::Action {
            verb: command.verb.clone(),
            raw: receipt_raw(&command),
            changed,
            ok,
            result: redact_secret(&command, result),
            snapshot_id: sid,
        });
        if self.errors > self.limits.max_errors {
            self.stop(ReceiptStatus::Failed, "repeated failures");
        }
        Ok(self.take_events())
    }

    /// Clear a pending action that could not be mapped to a real tool.
    pub fn reject(&mut self, reason: &str) -> Vec<EngineEvent> {
        if let Some(command) = self.pending.take() {
            self.events.push(EngineEvent::Rejected {
                verb: command.verb.clone(),
                raw: receipt_raw(&command),
                reason: reason.to_string(),
            });
        }
        self.waiting_for_action = false;
        self.take_events()
    }

    /// Verify the done checks with the proof core and bind them to the current
    /// observation. Returns the proof result; the caller decides whether to
    /// keep planning when a check is not yet proven.
    pub fn prove_done(&mut self, checks: &[Check]) -> ProofResult {
        let current = match self.current.clone() {
            Some(obs) => obs,
            None => {
                let result = ProofResult {
                    passed: false,
                    status: ProofStatus::Unproven,
                    snapshot_id: String::new(),
                    reason: "no observation to prove".to_string(),
                    evidence: Vec::new(),
                };
                self.events.push(EngineEvent::Proof {
                    snapshot_id: result.snapshot_id.clone(),
                    passed: false,
                    status: result.status,
                    reason: result.reason.clone(),
                    evidence: result.evidence.clone(),
                });
                return result;
            }
        };
        if checks.is_empty() {
            let result = ProofResult {
                passed: false,
                status: ProofStatus::Unproven,
                snapshot_id: current.id.clone(),
                reason: "done needs a check".to_string(),
                evidence: Vec::new(),
            };
            self.proofs += 1;
            self.events.push(EngineEvent::Proof {
                snapshot_id: result.snapshot_id.clone(),
                passed: false,
                status: result.status,
                reason: result.reason.clone(),
                evidence: result.evidence.clone(),
            });
            return result;
        }
        let mut last = None;
        for check in checks {
            let request = ProofRequest {
                snapshot_id: current.id.clone(),
                baseline_snapshot_id: self.baseline.as_ref().map(|b| b.id.clone()),
                check: check.clone(),
                typed: self.typed.clone(),
                pending: Vec::new(),
                scrolled: false,
                require_baseline: self.baseline.is_some(),
            };
            let result = verify(&request, &current, self.baseline.as_ref());
            self.proofs += 1;
            self.events.push(EngineEvent::Proof {
                snapshot_id: result.snapshot_id.clone(),
                passed: result.passed,
                status: result.status,
                reason: result.reason.clone(),
                evidence: result.evidence.clone(),
            });
            if !result.is_proven() {
                self.done_refusals += 1;
                return result;
            }
            last = Some(result);
        }
        last.unwrap_or_else(|| ProofResult {
            passed: false,
            status: ProofStatus::Unproven,
            snapshot_id: current.id,
            reason: "no checks".to_string(),
            evidence: Vec::new(),
        })
    }

    pub fn note_done_refusal(&mut self, reason: &str) -> bool {
        self.done_refusals += 1;
        self.history.push(format!("done refused: {reason}"));
        self.done_refusals > self.limits.max_done_refusals
    }

    pub fn stop(&mut self, status: ReceiptStatus, summary: impl Into<String>) {
        if self.status.terminal() {
            return;
        }
        self.status = status;
        self.summary = summary.into();
        self.finished_at_ms = now_ms();
        self.pending = None;
        self.waiting_for_action = false;
        self.events.push(EngineEvent::Stopped {
            status,
            reason: self.summary.clone(),
        });
    }

    pub fn finish(&mut self, outcome: &str, summary: &str) -> Receipt {
        if !self.status.terminal() {
            let status = ReceiptStatus::parse(outcome);
            self.status = status;
        }
        if !summary.is_empty() {
            self.summary = summary.to_string();
        }
        self.finished_at_ms = now_ms();
        self.pending = None;
        self.waiting_for_action = false;
        let receipt = self.receipt();
        self.events.push(EngineEvent::Receipt {
            receipt: receipt.clone(),
        });
        receipt
    }
}

/// Adapter port for a full engine-driven turn.
pub trait Host {
    fn observe(&mut self) -> Result<Observation, EngineError>;
    fn plan(&mut self, ctx: &PlanContext) -> Result<Plan, EngineError>;
    fn guard(&mut self, command: &Command, snapshot_id: &str) -> GuardDecision;
    fn act(&mut self, command: &Command, snapshot_id: &str) -> ActionResult;
    fn emit(&mut self, event: &EngineEvent);
    fn wait(&mut self, _ms: u64) {}
    fn say(&mut self, _text: &str) {}
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PlanContext {
    pub task: String,
    pub turn: usize,
    pub steps: usize,
    pub observation: Observation,
    pub history: Vec<String>,
    pub feedback: Vec<String>,
}

/// Run a full turn loop against an adapter. The engine owns every state
/// transition; the adapter only observes, plans, guards, and acts.
pub fn run<H: Host>(engine: &mut Engine, host: &mut H) -> Receipt {
    let mut feedback: Vec<String> = Vec::new();
    let mut empty_turns = 0usize;
    loop {
        if engine.is_terminal() {
            return finish_and_emit(engine, host);
        }
        let observation = match host.observe() {
            Ok(obs) => obs,
            Err(e) => {
                engine.stop(ReceiptStatus::Failed, format!("observation failed: {e}"));
                return finish_and_emit(engine, host);
            }
        };
        if let Err(e) = engine.observe(observation) {
            engine.stop(ReceiptStatus::Failed, format!("observation rejected: {e}"));
            return finish_and_emit(engine, host);
        }
        emit_pending(engine, host);
        if let Err(e) = engine.begin_turn() {
            engine.stop(ReceiptStatus::Failed, e.to_string());
            return finish_and_emit(engine, host);
        }
        emit_pending(engine, host);
        if engine.is_terminal() {
            return finish_and_emit(engine, host);
        }
        let ctx = PlanContext {
            task: engine.task.clone(),
            turn: engine.turn,
            steps: engine.steps,
            observation: engine.current.clone().unwrap(),
            history: engine.history.clone(),
            feedback: std::mem::take(&mut feedback),
        };
        let plan = match host.plan(&ctx) {
            Ok(plan) => plan,
            Err(e) => {
                engine.stop(ReceiptStatus::Failed, format!("planning failed: {e}"));
                return finish_and_emit(engine, host);
            }
        };
        engine.plan(&plan);
        emit_pending(engine, host);
        if plan.commands.is_empty() {
            empty_turns += 1;
            feedback.push("empty response; give one command or done".to_string());
            if empty_turns >= 2 {
                engine.stop(ReceiptStatus::Failed, "model gave no answer");
                return finish_and_emit(engine, host);
            }
            continue;
        }
        empty_turns = 0;
        let mut replan = false;
        for command in &plan.commands {
            let decision = match engine.check(command) {
                Ok(decision) => decision,
                Err(e) => {
                    engine.stop(ReceiptStatus::Failed, e.to_string());
                    return finish_and_emit(engine, host);
                }
            };
            emit_pending(engine, host);
            match decision {
                CommandDecision::Say => {
                    let text = command
                        .args
                        .get("text")
                        .and_then(|v| v.as_str())
                        .unwrap_or("");
                    host.say(text);
                }
                CommandDecision::Wait => {
                    let ms = command.args.get("ms").and_then(|v| v.as_u64()).unwrap_or(0);
                    host.wait(ms);
                }
                CommandDecision::Reobserve { reason } => {
                    feedback.push(format!("{} -> stale view: {reason}", command.raw));
                    replan = true;
                    break;
                }
                CommandDecision::Stop { .. } => return finish_and_emit(engine, host),
                CommandDecision::Done => {
                    let checks = command.checks();
                    let result = engine.prove_done(&checks);
                    emit_pending(engine, host);
                    if result.is_proven() {
                        engine.stop(
                            ReceiptStatus::Completed,
                            if command.summary().is_empty() {
                                "done".to_string()
                            } else {
                                command.summary()
                            },
                        );
                        return finish_and_emit(engine, host);
                    }
                    feedback.push(format!(
                        "done not proven: {}. Carry on, or finish with a check that shows what changed.",
                        result.reason
                    ));
                    if engine.done_refusals > engine.limits.max_done_refusals {
                        engine.stop(ReceiptStatus::Unproven, result.reason);
                        return finish_and_emit(engine, host);
                    }
                    replan = true;
                    break;
                }
                CommandDecision::Act { snapshot_id } => {
                    let guard = host.guard(command, &snapshot_id);
                    match guard {
                        GuardDecision::Deny { reason, stop } => {
                            match engine.guard(false, &reason, stop) {
                                Ok(events) => emit_all(host, events),
                                Err(e) => {
                                    engine.stop(ReceiptStatus::Failed, e.to_string());
                                    return finish_and_emit(engine, host);
                                }
                            }
                            emit_pending(engine, host);
                            if engine.is_terminal() {
                                return finish_and_emit(engine, host);
                            }
                            feedback.push(format!("{} -> refused: {reason}", command.raw));
                            replan = true;
                            break;
                        }
                        GuardDecision::Allow => {
                            if let Err(e) = engine.guard(true, "", false) {
                                engine.stop(ReceiptStatus::Failed, e.to_string());
                                return finish_and_emit(engine, host);
                            }
                            let action = host.act(command, &snapshot_id);
                            if let Err(e) = engine.acted(action.changed, action.ok, &action.result)
                            {
                                engine.stop(ReceiptStatus::Failed, e.to_string());
                                return finish_and_emit(engine, host);
                            }
                            emit_pending(engine, host);
                            feedback.push(format!(
                                "{} -> {}",
                                command.raw,
                                action.result.chars().take(200).collect::<String>()
                            ));
                            if engine.is_terminal() {
                                return finish_and_emit(engine, host);
                            }
                            if action.changed {
                                // A changed screen is a lost observation: re-observe
                                // and re-plan before another action can run.
                                replan = true;
                                break;
                            }
                        }
                    }
                }
            }
        }
        if replan {
            continue;
        }
    }
}

fn emit_pending<H: Host>(engine: &mut Engine, host: &mut H) {
    emit_all(host, engine.take_events());
}

fn emit_all<H: Host>(host: &mut H, events: Vec<EngineEvent>) {
    for event in events {
        host.emit(&event);
    }
}

fn finish_and_emit<H: Host>(engine: &mut Engine, host: &mut H) -> Receipt {
    let summary = engine.summary.clone();
    let status = engine.status;
    let outcome = match status {
        ReceiptStatus::Completed => "completed",
        ReceiptStatus::Blocked => "blocked",
        ReceiptStatus::Unproven => "unproven",
        ReceiptStatus::Interrupted => "interrupted",
        ReceiptStatus::Limit => "limit",
        ReceiptStatus::Failed => "failed",
        ReceiptStatus::Running => "failed",
    };
    let receipt = engine.finish(outcome, &summary);
    emit_pending(engine, host);
    receipt
}

/// Build the JSON-line response for one session operation.
pub fn session_response(engine: &mut Engine, req: &Value) -> Value {
    let op = req.get("op").and_then(|v| v.as_str()).unwrap_or("");
    let result: Result<(Option<Value>, Vec<EngineEvent>), EngineError> = match op {
        "observe" => {
            let obs: Observation = match req.get("observation").cloned() {
                Some(v) => match serde_json::from_value(v) {
                    Ok(obs) => obs,
                    Err(e) => return json!({"ok": false, "error": format!("bad observation: {e}")}),
                },
                None => return json!({"ok": false, "error": "observe needs observation"}),
            };
            engine.observe(obs).map(|events| (None, events))
        }
        "begin_turn" => engine.begin_turn().map(|events| (None, events)),
        "plan" => {
            let plan: Plan = match req.get("plan").cloned() {
                Some(v) => match serde_json::from_value(v) {
                    Ok(plan) => plan,
                    Err(e) => return json!({"ok": false, "error": format!("bad plan: {e}")}),
                },
                None => Plan::default(),
            };
            let events = engine.plan(&plan);
            Ok((None, events))
        }
        "command" => {
            let cmd: Command = match req.get("command").cloned() {
                Some(v) => match serde_json::from_value(v) {
                    Ok(cmd) => cmd,
                    Err(e) => return json!({"ok": false, "error": format!("bad command: {e}")}),
                },
                None => return json!({"ok": false, "error": "command needs command"}),
            };
            match engine.check(&cmd) {
                Ok(decision) => Ok((Some(json!({"decision": decision})), engine.take_events())),
                Err(e) => Err(e),
            }
        }
        "guard" => {
            let allowed = req
                .get("allowed")
                .and_then(|v| v.as_bool())
                .unwrap_or(false);
            let reason = req.get("reason").and_then(|v| v.as_str()).unwrap_or("");
            let stop = req.get("stop").and_then(|v| v.as_bool()).unwrap_or(false);
            engine
                .guard(allowed, reason, stop)
                .map(|events| (None, events))
        }
        "acted" => {
            let changed = req
                .get("changed")
                .and_then(|v| v.as_bool())
                .unwrap_or(false);
            let ok = req.get("ok").and_then(|v| v.as_bool()).unwrap_or(true);
            let result = req.get("result").and_then(|v| v.as_str()).unwrap_or("");
            engine
                .acted(changed, ok, result)
                .map(|events| (None, events))
        }
        "reject" => {
            let reason = req.get("reason").and_then(|v| v.as_str()).unwrap_or("");
            Ok((None, engine.reject(reason)))
        }
        "proof" => {
            let checks: Vec<Check> = req
                .get("checks")
                .cloned()
                .and_then(|v| serde_json::from_value(v).ok())
                .unwrap_or_default();
            let result = engine.prove_done(&checks);
            let passed = result.is_proven();
            Ok((
                Some(
                    json!({"decision": {"proof": {"passed": passed, "reason": result.reason, "status": result.status, "snapshot_id": result.snapshot_id}}}),
                ),
                engine.take_events(),
            ))
        }
        "finish" => {
            let outcome = req.get("outcome").and_then(|v| v.as_str()).unwrap_or("");
            let summary = req.get("summary").and_then(|v| v.as_str()).unwrap_or("");
            let receipt = engine.finish(outcome, summary);
            let mut events = engine.take_events();
            if let Some(last) = events.last().cloned() {
                if !matches!(last, EngineEvent::Receipt { .. }) {
                    events.push(last);
                }
            }
            Ok((Some(json!({"receipt": receipt})), events))
        }
        "receipt" => Ok((Some(json!({"receipt": engine.receipt()})), Vec::new())),
        _ => Err(err(format!("unknown engine op {op:?}"))),
    };
    match result {
        Ok((extra, events)) => {
            let mut out = json!({"ok": true, "events": events});
            if let Some(Value::Object(map)) = extra {
                for (k, v) in map {
                    out[k] = v;
                }
            }
            out
        }
        Err(e) => json!({"ok": false, "error": e.0}),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use wisp_proof::SnapshotSource;

    fn obs(id: &str, lines: &[&str]) -> Observation {
        Observation {
            id: id.to_string(),
            source: SnapshotSource::Window,
            partial: false,
            title: String::new(),
            app: String::new(),
            lines: lines.iter().map(|s| s.to_string()).collect(),
            fixed: Vec::new(),
            terminal: Vec::new(),
            fields: Vec::new(),
            hidden_child_exposed: false,
            dom: None,
            fs: None,
        }
    }

    #[test]
    fn fresh_pointer_after_a_change_is_rejected_until_observed_again() {
        let mut e = Engine::new("click save", Limits::default());
        e.observe(obs("s1", &["before"])).unwrap();
        let click = Command::new(
            "click",
            json!({"x": 10, "y": 20, "button": "left", "count": 1}),
        );
        assert!(matches!(
            e.check(&click).unwrap(),
            CommandDecision::Act { .. }
        ));
        e.guard(true, "", false).unwrap();
        e.acted(true, true, "clicked").unwrap();
        let again = e.check(&click).unwrap();
        assert!(matches!(again, CommandDecision::Reobserve { .. }));
        e.observe(obs("s2", &["after"])).unwrap();
        assert!(matches!(
            e.check(&click).unwrap(),
            CommandDecision::Act { .. }
        ));
    }

    #[test]
    fn duplicate_snapshot_ids_are_rejected() {
        let mut e = Engine::new("task", Limits::default());
        e.observe(obs("s1", &["one"])).unwrap();
        assert!(e.observe(obs("s1", &["two"])).is_err());
    }

    #[test]
    fn receipts_never_store_typed_text() {
        let mut e = Engine::new("log in", Limits::default());
        e.observe(obs("s1", &["login form"])).unwrap();
        e.begin_turn().unwrap();
        let typing = Command::new("type", json!({"text": "hunter2-zz"}));
        assert!(matches!(
            e.check(&typing).unwrap(),
            CommandDecision::Act { .. }
        ));
        e.guard(true, "", false).unwrap();
        e.acted(false, true, "ok, typed hunter2-zz").unwrap();
        let receipt = e.finish("failed", "unproven");
        let text = serde_json::to_string(&receipt).unwrap();
        assert!(!text.contains("hunter2-zz"), "{text}");
        assert_eq!(receipt.steps[0].raw, "type [redacted]");
        assert_eq!(receipt.steps[0].args["text"], "[redacted]");
    }

    #[test]
    fn proof_rejects_text_only_typed_by_the_assistant() {
        let mut e = Engine::new("type", Limits::default());
        e.observe(obs("s1", &["field"])).unwrap();
        e.begin_turn().unwrap();
        let typing = Command::new("type", json!({"text": "hello"}));
        assert!(matches!(
            e.check(&typing).unwrap(),
            CommandDecision::Act { .. }
        ));
        e.guard(true, "", false).unwrap();
        e.acted(false, true, "typed").unwrap();
        e.observe(obs("s2", &["hello"])).unwrap();
        let check = Check::Shows {
            text: "hello".to_string(),
        };
        let got = e.prove_done(&[check]);
        assert!(!got.is_proven());
        assert!(got.reason.contains("typed by the assistant"));
    }
}
