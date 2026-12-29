use serde_json::json;
use std::collections::VecDeque;
use wisp_engine::{
    run, session_response, ActionResult, Command, Engine, EngineError, EngineEvent, GuardDecision,
    Host, Limits, Plan, PlanContext, ReceiptStatus,
};
use wisp_proof::{Observation, SnapshotSource};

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

struct ScriptedHost {
    observations: VecDeque<Observation>,
    plans: VecDeque<Plan>,
    guard_decision: GuardDecision,
    actions: usize,
    events: Vec<EngineEvent>,
}

impl ScriptedHost {
    fn new(
        observations: Vec<Observation>,
        plans: Vec<Plan>,
        guard_decision: GuardDecision,
    ) -> Self {
        Self {
            observations: observations.into(),
            plans: plans.into(),
            guard_decision,
            actions: 0,
            events: Vec::new(),
        }
    }
}

impl Host for ScriptedHost {
    fn observe(&mut self) -> Result<Observation, EngineError> {
        self.observations
            .pop_front()
            .ok_or_else(|| EngineError("no scripted observation".to_string()))
    }

    fn plan(&mut self, _ctx: &PlanContext) -> Result<Plan, EngineError> {
        self.plans
            .pop_front()
            .ok_or_else(|| EngineError("no scripted plan".to_string()))
    }

    fn guard(&mut self, _command: &Command, _snapshot_id: &str) -> GuardDecision {
        self.guard_decision.clone()
    }

    fn act(&mut self, command: &Command, _snapshot_id: &str) -> ActionResult {
        self.actions += 1;
        ActionResult {
            changed: true,
            ok: true,
            result: format!("ran {}", command.verb),
        }
    }

    fn emit(&mut self, event: &EngineEvent) {
        self.events.push(event.clone());
    }
}

fn click() -> Command {
    Command::new(
        "click",
        json!({"x": 10, "y": 20, "button": "left", "count": 1}),
    )
}

#[test]
fn scripted_task_completes_with_a_receipt() {
    let mut engine = Engine::new("save the form", Limits::default());
    let done = Command::new(
        "done",
        json!({"summary": "saved", "checks": [{"kind": "shows", "text": "Saved"}]}),
    );
    let mut host = ScriptedHost::new(
        vec![obs("s1", &["form"]), obs("s2", &["Saved"])],
        vec![
            Plan {
                commands: vec![click()],
                reply: "clicking save".to_string(),
            },
            Plan {
                commands: vec![done],
                reply: "saved".to_string(),
            },
        ],
        GuardDecision::Allow,
    );

    let receipt = run(&mut engine, &mut host);

    assert_eq!(receipt.status, ReceiptStatus::Completed);
    assert_eq!(receipt.steps.len(), 1);
    assert_eq!(receipt.steps[0].status, "done");
    assert_eq!(receipt.turns, 2);
    assert_eq!(receipt.proofs, 1);
    assert_eq!(receipt.final_snapshot_id, "s2");
    assert_eq!(host.actions, 1);
    assert!(host
        .events
        .iter()
        .any(|e| matches!(e, EngineEvent::Receipt { .. })));
}

#[test]
fn guard_denial_stops_before_the_action_runs() {
    let mut engine = Engine::new("delete everything", Limits::default());
    let mut host = ScriptedHost::new(
        vec![obs("s1", &["danger"])],
        vec![Plan {
            commands: vec![click()],
            reply: "clicking".to_string(),
        }],
        GuardDecision::Deny {
            reason: "destructive action needs approval".to_string(),
            stop: true,
        },
    );

    let receipt = run(&mut engine, &mut host);

    assert_eq!(receipt.status, ReceiptStatus::Blocked);
    assert_eq!(host.actions, 0);
    assert_eq!(receipt.steps.len(), 1);
    assert_eq!(receipt.steps[0].status, "denied");
    assert_eq!(receipt.steps[0].result, "destructive action needs approval");
    assert!(host
        .events
        .iter()
        .any(|e| matches!(e, EngineEvent::GuardDenied { stopped: true, .. })));
    assert!(!host
        .events
        .iter()
        .any(|e| matches!(e, EngineEvent::Action { .. })));
}

#[test]
fn lost_observation_forces_reobserve_before_the_next_pointer_action() {
    let mut engine = Engine::new("click twice", Limits::default());
    let first = session_response(
        &mut engine,
        &json!({"op": "observe", "observation": obs("s1", &["before"])}),
    );
    assert_eq!(first["ok"], true);
    let command = json!({"op": "command", "command": {"verb": "click", "args": {"x": 1, "y": 2}}});
    let act = session_response(&mut engine, &command);
    assert_eq!(act["decision"]["decision"], "act");
    assert_eq!(
        session_response(&mut engine, &json!({"op": "guard", "allowed": true}))["ok"],
        true
    );
    assert_eq!(
        session_response(
            &mut engine,
            &json!({"op": "acted", "changed": true, "ok": true, "result": "clicked"})
        )["ok"],
        true
    );

    let stale = session_response(&mut engine, &command);
    assert_eq!(stale["decision"]["decision"], "reobserve");
    assert!(stale["events"]
        .as_array()
        .unwrap()
        .iter()
        .any(|e| e["type"] == "observation_lost"));

    let again = session_response(
        &mut engine,
        &json!({"op": "observe", "observation": obs("s2", &["after"])}),
    );
    assert_eq!(again["ok"], true);
    let fresh = session_response(&mut engine, &command);
    assert_eq!(fresh["decision"]["decision"], "act");

    let duplicate = session_response(
        &mut engine,
        &json!({"op": "observe", "observation": obs("s2", &["after"])}),
    );
    assert_eq!(duplicate["ok"], false);
}

#[test]
fn session_guard_denial_never_accepts_an_acted_event() {
    let mut engine = Engine::new("deny", Limits::default());
    session_response(
        &mut engine,
        &json!({"op": "observe", "observation": obs("s1", &["before"])}),
    );
    session_response(
        &mut engine,
        &json!({"op": "command", "command": {"verb": "click", "args": {"x": 1, "y": 2}}}),
    );
    let denied = session_response(
        &mut engine,
        &json!({"op": "guard", "allowed": false, "reason": "no", "stop": true}),
    );
    assert_eq!(denied["ok"], true);
    assert_eq!(engine.status(), ReceiptStatus::Blocked);
    let acted = session_response(
        &mut engine,
        &json!({"op": "acted", "changed": true, "ok": true, "result": "should not happen"}),
    );
    assert_eq!(acted["ok"], false);
}
