use serde_json::json;
use wisp_proof::{
    verify, Check, DomEvidence, FilesystemEvidence, Observation, ProofRequest, ProofStatus,
    SnapshotSource,
};

fn req(snapshot: &str, baseline: Option<&str>, check: Check) -> ProofRequest {
    ProofRequest {
        snapshot_id: snapshot.into(),
        baseline_snapshot_id: baseline.map(str::to_string),
        check,
        typed: vec![],
        pending: vec![],
        scrolled: false,
        require_baseline: true,
    }
}

#[test]
fn echo_only_typing_fails_shows_proof() {
    let base = Observation::window("obs-1", ["Start"]);
    let now = Observation::window("obs-2", ["Saved the file", "Start"]);
    let mut request = req(
        "obs-2",
        Some("obs-1"),
        Check::Shows {
            text: "Saved the file".into(),
        },
    );
    request.typed = vec!["Saved the file".into()];
    let result = verify(&request, &now, Some(&base));
    assert!(!result.passed);
    assert_eq!(result.status, ProofStatus::Unproven);
    assert!(result.reason.contains("typed by the assistant"), "{}", result.reason);
}

#[test]
fn typed_prefix_in_longer_output_still_proves_shows() {
    let base = Observation::window("obs-1", ["Todo"]);
    let now = Observation::window("obs-2", ["Todo", "Ada suggestion", "Ada added"]);
    let mut request = req(
        "obs-2",
        Some("obs-1"),
        Check::Shows {
            text: "Ada added".into(),
        },
    );
    request.typed = vec!["Ada".into()];
    request.pending = vec!["Ada".into()];
    let result = verify(&request, &now, Some(&base));
    assert!(result.passed, "{}", result.reason);
}

#[test]
fn echo_wrapped_over_lines_is_still_echo() {
    let base = Observation::window("obs-1", ["Start"]);
    let now = Observation::window("obs-2", ["Saved", "the", "file"]);
    let mut request = req(
        "obs-2",
        Some("obs-1"),
        Check::Shows {
            text: "Saved the file".into(),
        },
    );
    request.typed = vec!["Saved the file".into()];
    let result = verify(&request, &now, Some(&base));
    assert!(!result.passed);
    assert!(result.reason.contains("typed by the assistant"));
}

#[test]
fn hidden_child_text_fails_read_proof() {
    let base = Observation::window("obs-1", ["Start"]);
    let mut now = Observation::window("obs-2", ["Visible Secret"]);
    now.hidden_child_exposed = true;
    let request = req("obs-2", Some("obs-1"), Check::Shows { text: "Secret".into() });
    let result = verify(&request, &now, Some(&base));
    assert!(!result.passed);
    assert!(result.reason.contains("hidden child"), "{}", result.reason);
}

#[test]
fn browser_proof_requires_real_dom_evidence() {
    let base = Observation::browser_dom(
        "obs-1",
        DomEvidence {
            ready: true,
            url: "https://example.test/inbox".into(),
            title: "Example".into(),
            text: "Old page".into(),
        },
    );
    let screenshot_only = Observation {
        id: "obs-2".into(),
        source: SnapshotSource::Browser,
        partial: false,
        title: "Inbox".into(),
        app: "browser".into(),
        lines: vec!["Inbox".into()],
        fixed: vec![],
        terminal: vec![],
        fields: vec![],
        hidden_child_exposed: false,
        dom: None,
        fs: None,
    };
    let request = req(
        "obs-2",
        Some("obs-1"),
        Check::BrowserDom {
            text: Some("Inbox".into()),
            url: None,
            title: None,
        },
    );
    let failed = verify(&request, &screenshot_only, Some(&base));
    assert!(!failed.passed);
    assert!(failed.reason.contains("DOM evidence"));

    let with_dom = Observation::browser_dom(
        "obs-3",
        DomEvidence {
            ready: true,
            url: "https://example.test/inbox".into(),
            title: "Example".into(),
            text: "Inbox 2 messages".into(),
        },
    );
    let request = req(
        "obs-3",
        Some("obs-1"),
        Check::BrowserDom {
            text: Some("Inbox".into()),
            url: Some("https://example.test/inbox".into()),
            title: None,
        },
    );
    let passed = verify(&request, &with_dom, Some(&base));
    assert!(passed.passed, "{}", passed.reason);
}

#[test]
fn valid_filesystem_change_passes_and_unchanged_state_fails() {
    let before = Observation::filesystem(
        "obs-1",
        FilesystemEvidence {
            path: "/tmp/new-name.txt".into(),
            exists: false,
            fingerprint: String::new(),
        },
    );
    let after = Observation::filesystem(
        "obs-2",
        FilesystemEvidence {
            path: "/tmp/new-name.txt".into(),
            exists: true,
            fingerprint: "size:12:mtime:7".into(),
        },
    );
    let request = req(
        "obs-2",
        Some("obs-1"),
        Check::FilesystemChanged {
            path: "/tmp/new-name.txt".into(),
        },
    );
    let passed = verify(&request, &after, Some(&before));
    assert!(passed.passed, "{}", passed.reason);

    let request = req(
        "obs-2",
        Some("obs-1"),
        Check::FilesystemExists {
            path: "/tmp/new-name.txt".into(),
        },
    );
    let exists = verify(&request, &after, Some(&before));
    assert!(exists.passed, "{}", exists.reason);

    let again = req(
        "obs-2",
        Some("obs-1"),
        Check::FilesystemChanged {
            path: "/tmp/new-name.txt".into(),
        },
    );
    let mut same_before = after.clone();
    same_before.id = "obs-1".into();
    let no_change = verify(&again, &after, Some(&same_before));
    assert!(!no_change.passed);
    assert!(no_change.reason.contains("did not change"), "{}", no_change.reason);
}

#[test]
fn proof_is_bound_to_observation_snapshot_ids() {
    let base = Observation::window("obs-1", ["Start"]);
    let now = Observation::window("obs-2", ["Done"]);
    let request = req("obs-old", Some("obs-1"), Check::Shows { text: "Done".into() });
    let result = verify(&request, &now, Some(&base));
    assert!(!result.passed);
    assert!(result.reason.contains("bound to the current observation"));

    let request = req("obs-2", Some("obs-other"), Check::Shows { text: "Done".into() });
    let result = verify(&request, &now, Some(&base));
    assert!(!result.passed);
    assert!(result.reason.contains("baseline is not bound"));
}

#[test]
fn shows_already_present_at_baseline_fails() {
    let base = Observation::window("obs-1", ["Ada"]);
    let now = Observation::window("obs-2", ["Ada", "Done"]);
    let request = req("obs-2", Some("obs-1"), Check::Shows { text: "Ada".into() });
    let result = verify(&request, &now, Some(&base));
    assert!(!result.passed);
    assert!(result.reason.contains("already true at baseline"));
}

#[test]
fn gone_requires_baseline_evidence_and_matching_view() {
    let base = Observation::window("obs-1", ["Saving...", "Doc"]);
    let now = Observation::window("obs-2", ["Doc"]);
    let request = req("obs-2", Some("obs-1"), Check::Gone { text: "Saving".into() });
    let result = verify(&request, &now, Some(&base));
    assert!(result.passed, "{}", result.reason);

    let mut other_view = now.clone();
    other_view.title = "Other".into();
    let mut base_titled = base.clone();
    base_titled.title = "Doc".into();
    let result = verify(&request, &other_view, Some(&base_titled));
    assert!(!result.passed);
    assert!(result.reason.contains("different window view"));
}

#[test]
fn request_round_trips_through_json_api() {
    let request = req(
        "obs-2",
        Some("obs-1"),
        Check::Shows {
            text: "Saved".into(),
        },
    );
    let value = serde_json::to_value(&request).unwrap();
    assert_eq!(value["check"]["kind"], json!("shows"));
    let back: ProofRequest = serde_json::from_value(value).unwrap();
    assert_eq!(back, request);
}
