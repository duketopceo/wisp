//! Deterministic completion proofs and replayable trace records.
//!
//! A proof is bound to the observation snapshot it read. Text typed by the
//! assistant never proves its own result, and a tainted read (a parent text
//! node that exposed hidden child characters) cannot prove anything.

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::fs::OpenOptions;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

mod receipts;
pub use receipts::{
    list_receipts, read_receipt, ReceiptError, ReceiptSummary, ReceiptView, TraceStepView,
};

pub const DEFAULT_TRACE_MAX_BYTES: u64 = 10 * 1024 * 1024;
pub const DEFAULT_TRACE_DATA_BYTES: usize = 8192;

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum SnapshotSource {
    Window,
    Browser,
    Filesystem,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct DomEvidence {
    #[serde(default)]
    pub ready: bool,
    #[serde(default)]
    pub url: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub text: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct FilesystemEvidence {
    pub path: String,
    pub exists: bool,
    #[serde(default)]
    pub fingerprint: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Observation {
    pub id: String,
    pub source: SnapshotSource,
    #[serde(default)]
    pub partial: bool,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub app: String,
    #[serde(default)]
    pub lines: Vec<String>,
    #[serde(default)]
    pub fixed: Vec<String>,
    #[serde(default)]
    pub terminal: Vec<String>,
    #[serde(default)]
    pub fields: Vec<String>,
    /// True when a parent node's text read included a hidden child.
    #[serde(default)]
    pub hidden_child_exposed: bool,
    #[serde(default)]
    pub dom: Option<DomEvidence>,
    #[serde(default)]
    pub fs: Option<FilesystemEvidence>,
}

impl Observation {
    pub fn window(id: impl Into<String>, lines: impl IntoIterator<Item = impl Into<String>>) -> Self {
        Self {
            id: id.into(),
            source: SnapshotSource::Window,
            partial: false,
            title: String::new(),
            app: String::new(),
            lines: lines.into_iter().map(Into::into).collect(),
            fixed: Vec::new(),
            terminal: Vec::new(),
            fields: Vec::new(),
            hidden_child_exposed: false,
            dom: None,
            fs: None,
        }
    }

    pub fn browser_dom(id: impl Into<String>, dom: DomEvidence) -> Self {
        Self {
            id: id.into(),
            source: SnapshotSource::Browser,
            partial: false,
            title: dom.title.clone(),
            app: String::new(),
            lines: Vec::new(),
            fixed: Vec::new(),
            terminal: Vec::new(),
            fields: Vec::new(),
            hidden_child_exposed: false,
            dom: Some(dom),
            fs: None,
        }
    }

    pub fn filesystem(id: impl Into<String>, fs: FilesystemEvidence) -> Self {
        Self {
            id: id.into(),
            source: SnapshotSource::Filesystem,
            partial: false,
            title: String::new(),
            app: String::new(),
            lines: Vec::new(),
            fixed: Vec::new(),
            terminal: Vec::new(),
            fields: Vec::new(),
            hidden_child_exposed: false,
            dom: None,
            fs: Some(fs),
        }
    }
}

fn default_true() -> bool {
    true
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Check {
    Shows { text: String },
    Gone { text: String },
    BrowserDom {
        #[serde(default)]
        text: Option<String>,
        #[serde(default)]
        url: Option<String>,
        #[serde(default)]
        title: Option<String>,
    },
    FilesystemExists { path: String },
    FilesystemChanged { path: String },
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct ProofRequest {
    pub snapshot_id: String,
    #[serde(default)]
    pub baseline_snapshot_id: Option<String>,
    pub check: Check,
    #[serde(default)]
    pub typed: Vec<String>,
    #[serde(default)]
    pub pending: Vec<String>,
    #[serde(default)]
    pub scrolled: bool,
    #[serde(default = "default_true")]
    pub require_baseline: bool,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum ProofStatus {
    Proven,
    Unproven,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct EvidenceItem {
    pub snapshot_id: String,
    pub check: String,
    pub detail: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct ProofResult {
    pub passed: bool,
    pub status: ProofStatus,
    pub snapshot_id: String,
    pub reason: String,
    pub evidence: Vec<EvidenceItem>,
}

impl ProofResult {
    fn fail(snapshot_id: &str, reason: impl Into<String>) -> Self {
        Self {
            passed: false,
            status: ProofStatus::Unproven,
            snapshot_id: snapshot_id.to_string(),
            reason: reason.into(),
            evidence: Vec::new(),
        }
    }

    fn pass(snapshot_id: &str, check: &str, detail: impl Into<String>) -> Self {
        Self {
            passed: true,
            status: ProofStatus::Proven,
            snapshot_id: snapshot_id.to_string(),
            reason: String::new(),
            evidence: vec![EvidenceItem {
                snapshot_id: snapshot_id.to_string(),
                check: check.to_string(),
                detail: detail.into(),
            }],
        }
    }

    pub fn is_proven(&self) -> bool {
        self.passed && self.status == ProofStatus::Proven
    }
}

pub fn verify(
    request: &ProofRequest,
    current: &Observation,
    baseline: Option<&Observation>,
) -> ProofResult {
    let sid = &request.snapshot_id;
    if sid.is_empty() || current.id.is_empty() || current.id != *sid {
        return ProofResult::fail(
            sid,
            "proof is not bound to the current observation snapshot",
        );
    }
    if let Some(want) = &request.baseline_snapshot_id {
        match baseline {
            Some(base) if base.id == *want && !want.is_empty() => {}
            _ => {
                return ProofResult::fail(
                    sid,
                    "proof baseline is not bound to the named snapshot",
                )
            }
        }
    }
    let baseline = match baseline {
        Some(base) => Some(base),
        None if request.require_baseline => {
            return ProofResult::fail(sid, "no baseline observation to compare")
        }
        None => None,
    };
    if current.hidden_child_exposed {
        return ProofResult::fail(
            sid,
            "observation exposed hidden child text from a parent node",
        );
    }
    if let Some(base) = baseline {
        if base.hidden_child_exposed {
            return ProofResult::fail(
                sid,
                "baseline exposed hidden child text from a parent node",
            );
        }
    }

    match &request.check {
        Check::Shows { text } => check_shows(request, current, baseline, text),
        Check::Gone { text } => check_gone(request, current, baseline, text),
        Check::BrowserDom { text, url, title } => {
            check_browser(request, current, baseline, text, url, title)
        }
        Check::FilesystemExists { path } => {
            check_filesystem_exists(request, current, baseline, path)
        }
        Check::FilesystemChanged { path } => {
            check_filesystem_changed(request, current, baseline, path)
        }
    }
}

fn check_shows(
    request: &ProofRequest,
    current: &Observation,
    baseline: Option<&Observation>,
    text: &str,
) -> ProofResult {
    let sid = &request.snapshot_id;
    if current.source != SnapshotSource::Window {
        return ProofResult::fail(sid, "shows requires window text");
    }
    if current.partial {
        return ProofResult::fail(sid, "shows needs a full window read");
    }
    let needle = flat(text);
    if needle.is_empty() {
        return ProofResult::fail(sid, "shows needs text to look for");
    }
    let (now_lines, echo_removed) =
        proven_lines(current, &request.typed, &request.pending, &needle);
    if !lines_contain(&now_lines, &needle) {
        if echo_removed && (!request.typed.is_empty() || !request.pending.is_empty()) {
            return ProofResult::fail(sid, "matches only text typed by the assistant");
        }
        return ProofResult::fail(sid, "shows does not hold now");
    }
    if let Some(base) = baseline {
        if base.partial {
            return ProofResult::fail(sid, "baseline window read was partial");
        }
        if base.source != SnapshotSource::Window {
            return ProofResult::fail(sid, "baseline has no window text to compare");
        }
        let base_lines = lines_for(base);
        if lines_contain(&base_lines, &needle) {
            return ProofResult::fail(sid, "was already true at baseline");
        }
    }
    ProofResult::pass(sid, "shows", format!("shows \"{needle}\" in {}", current.id))
}

fn check_gone(
    request: &ProofRequest,
    current: &Observation,
    baseline: Option<&Observation>,
    text: &str,
) -> ProofResult {
    let sid = &request.snapshot_id;
    if current.source != SnapshotSource::Window {
        return ProofResult::fail(sid, "gone requires window text");
    }
    if current.partial {
        return ProofResult::fail(sid, "gone needs a full window read");
    }
    if request.scrolled {
        return ProofResult::fail(sid, "text may only be scrolled out of view");
    }
    let needle = flat(text);
    if needle.is_empty() {
        return ProofResult::fail(sid, "gone needs text to look for");
    }
    let now_lines = lines_for(current);
    if lines_contain(&now_lines, &needle) {
        return ProofResult::fail(sid, "gone does not hold now");
    }
    let base = match baseline {
        Some(base) => base,
        None => return ProofResult::fail(sid, "gone needs a baseline observation"),
    };
    if base.source != SnapshotSource::Window {
        return ProofResult::fail(sid, "baseline has no window text to compare");
    }
    if base.partial {
        return ProofResult::fail(sid, "baseline window read was partial");
    }
    if base.title != current.title {
        return ProofResult::fail(sid, "baseline is about a different window view");
    }
    if !lines_contain(&lines_for(base), &needle) {
        return ProofResult::fail(sid, "was already gone at baseline");
    }
    ProofResult::pass(sid, "gone", format!("gone \"{needle}\" from {}", current.id))
}

fn check_browser(
    request: &ProofRequest,
    current: &Observation,
    baseline: Option<&Observation>,
    text: &Option<String>,
    url: &Option<String>,
    title: &Option<String>,
) -> ProofResult {
    let sid = &request.snapshot_id;
    if current.source != SnapshotSource::Browser {
        return ProofResult::fail(sid, "browser proof requires DOM evidence");
    }
    let dom = match &current.dom {
        Some(dom) => dom,
        None => return ProofResult::fail(sid, "browser proof requires DOM evidence"),
    };
    if current.partial {
        return ProofResult::fail(sid, "browser DOM read was partial");
    }
    if !dom.ready {
        return ProofResult::fail(sid, "browser DOM evidence is not ready");
    }
    let mut matched = Vec::new();
    if let Some(want) = text.as_deref().filter(|s| !s.trim().is_empty()) {
        let needle = flat(want);
        if !contains_phrase_bounded(&flat(&dom.text), &needle) {
            return ProofResult::fail(sid, "browser DOM does not show the requested text");
        }
        matched.push(format!("text \"{needle}\""));
    }
    if let Some(want) = url.as_deref().filter(|s| !s.trim().is_empty()) {
        if dom.url.trim() != want.trim() {
            return ProofResult::fail(sid, "browser DOM URL does not match");
        }
        matched.push(format!("url \"{}\"", want.trim()));
    }
    if let Some(want) = title.as_deref().filter(|s| !s.trim().is_empty()) {
        let needle = flat(want);
        if !contains_phrase_bounded(&flat(&dom.title), &needle) {
            return ProofResult::fail(sid, "browser DOM title does not match");
        }
        matched.push(format!("title \"{needle}\""));
    }
    if matched.is_empty() {
        return ProofResult::fail(sid, "browser proof needs a DOM claim to check");
    }
    if let Some(base) = baseline {
        let base_dom = match &base.dom {
            Some(dom) => dom,
            None => {
                return ProofResult::fail(sid, "baseline has no DOM evidence to compare")
            }
        };
        let same = browser_same(
            dom,
            base_dom,
            text.as_deref(),
            url.as_deref(),
            title.as_deref(),
        );
        if same {
            return ProofResult::fail(sid, "was already true at baseline");
        }
    }
    ProofResult::pass(
        sid,
        "browser_dom",
        format!("DOM evidence: {}", matched.join(", ")),
    )
}

fn browser_same(
    current: &DomEvidence,
    base: &DomEvidence,
    text: Option<&str>,
    url: Option<&str>,
    title: Option<&str>,
) -> bool {
    if let Some(want) = text.filter(|s| !s.trim().is_empty()) {
        let needle = flat(want);
        if !contains_phrase_bounded(&flat(&base.text), &needle) {
            return false;
        }
    }
    if let Some(want) = url.filter(|s| !s.trim().is_empty()) {
        if base.url.trim() != want.trim() {
            return false;
        }
    }
    if let Some(want) = title.filter(|s| !s.trim().is_empty()) {
        if !contains_phrase_bounded(&flat(&base.title), &flat(want)) {
            return false;
        }
    }
    base.ready && current.ready
}

fn check_filesystem_exists(
    request: &ProofRequest,
    current: &Observation,
    baseline: Option<&Observation>,
    path: &str,
) -> ProofResult {
    let sid = &request.snapshot_id;
    if current.source != SnapshotSource::Filesystem {
        return ProofResult::fail(sid, "filesystem proof requires filesystem evidence");
    }
    if current.partial {
        return ProofResult::fail(sid, "filesystem observation was partial");
    }
    let fs = match &current.fs {
        Some(fs) => fs,
        None => return ProofResult::fail(sid, "filesystem proof requires filesystem evidence"),
    };
    if fs.path != path {
        return ProofResult::fail(sid, "filesystem observation is about a different path");
    }
    if !fs.exists {
        return ProofResult::fail(sid, "filesystem path does not exist now");
    }
    if let Some(base) = baseline {
        let b = match &base.fs {
            Some(fs) => fs,
            None => return ProofResult::fail(sid, "baseline has no filesystem evidence"),
        };
        if base.partial {
            return ProofResult::fail(sid, "baseline filesystem observation was partial");
        }
        if b.path != path {
            return ProofResult::fail(sid, "baseline filesystem evidence is about a different path");
        }
        if b.exists {
            return ProofResult::fail(sid, "was already true at baseline");
        }
    }
    ProofResult::pass(sid, "filesystem_exists", format!("exists: {path}"))
}

fn check_filesystem_changed(
    request: &ProofRequest,
    current: &Observation,
    baseline: Option<&Observation>,
    path: &str,
) -> ProofResult {
    let sid = &request.snapshot_id;
    if current.source != SnapshotSource::Filesystem {
        return ProofResult::fail(sid, "filesystem proof requires filesystem evidence");
    }
    if current.partial {
        return ProofResult::fail(sid, "filesystem observation was partial");
    }
    let fs = match &current.fs {
        Some(fs) => fs,
        None => return ProofResult::fail(sid, "filesystem proof requires filesystem evidence"),
    };
    if fs.path != path {
        return ProofResult::fail(sid, "filesystem observation is about a different path");
    }
    if !fs.exists {
        return ProofResult::fail(sid, "filesystem path does not exist now");
    }
    let base = match baseline {
        Some(base) => base,
        None => return ProofResult::fail(sid, "filesystem change needs a baseline observation"),
    };
    let b = match &base.fs {
        Some(fs) => fs,
        None => return ProofResult::fail(sid, "baseline has no filesystem evidence"),
    };
    if base.partial {
        return ProofResult::fail(sid, "baseline filesystem observation was partial");
    }
    if b.path != path {
        return ProofResult::fail(sid, "baseline filesystem evidence is about a different path");
    }
    let changed = !b.exists || b.fingerprint != fs.fingerprint;
    if !changed {
        return ProofResult::fail(sid, "filesystem state did not change");
    }
    ProofResult::pass(sid, "filesystem_changed", format!("changed: {path}"))
}

fn flat(text: &str) -> String {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase()
}

/// Mirrors the Python proof's word-edge set, so CJK text can match inside a run.
fn is_word_char(c: char) -> bool {
    c.is_ascii_digit()
        || c.is_ascii_lowercase()
        || ('\u{00c0}'..='\u{024f}').contains(&c)
        || ('\u{0370}'..='\u{04ff}').contains(&c)
}

fn contains_phrase_bounded(haystack: &str, needle: &str) -> bool {
    if needle.is_empty() {
        return false;
    }
    let first_word = needle.chars().next().map(is_word_char).unwrap_or(false);
    let last_word = needle.chars().last().map(is_word_char).unwrap_or(false);
    let mut start = 0usize;
    while let Some(pos) = haystack[start..].find(needle) {
        let at = start + pos;
        let before = haystack[..at].chars().next_back();
        let after = haystack[at + needle.len()..].chars().next();
        let pre_ok = !first_word || !before.map(is_word_char).unwrap_or(false);
        let post_ok = !last_word || !after.map(is_word_char).unwrap_or(false);
        if pre_ok && post_ok {
            return true;
        }
        let advance = haystack[at..].chars().next().map(|c| c.len_utf8()).unwrap_or(1);
        start = at + advance;
    }
    false
}

fn lines_contain(lines: &[String], needle: &str) -> bool {
    lines
        .iter()
        .any(|line| contains_phrase_bounded(&flat(line), needle))
}

fn lines_for(obs: &Observation) -> Vec<String> {
    if obs.fixed.is_empty() && obs.terminal.is_empty() && obs.fields.is_empty() {
        return obs.lines.clone();
    }
    let mut out = Vec::new();
    out.extend(obs.fixed.iter().cloned());
    out.extend(obs.terminal.iter().cloned());
    out.extend(obs.fields.iter().cloned());
    out
}

fn proven_lines(
    obs: &Observation,
    typed: &[String],
    pending: &[String],
    needle: &str,
) -> (Vec<String>, bool) {
    // Strip only echoes that alone could satisfy the check. A prefix typed by
    // the assistant can be part of a longer result line ("Ada added").
    let typed: Vec<String> = typed
        .iter()
        .filter(|phrase| flat(phrase).contains(needle))
        .cloned()
        .collect();
    let pending: Vec<String> = pending
        .iter()
        .filter(|phrase| flat(phrase).contains(needle))
        .cloned()
        .collect();
    if obs.fixed.is_empty() && obs.terminal.is_empty() && obs.fields.is_empty() {
        return strip_echoes(&obs.lines, &typed, &pending);
    }
    let (fixed, mut removed) = strip_echoes(&obs.fixed, &[], &pending);
    let (mut term, r1) = strip_echoes(&obs.terminal, &typed, &pending);
    let (mut fields, r2) = strip_echoes(&obs.fields, &typed, &pending);
    removed |= r1 || r2;
    let mut out = fixed;
    out.append(&mut term);
    out.append(&mut fields);
    (out, removed)
}

/// Remove assistant-typed text from candidate lines, preserving line breaks and
/// word boundaries. Whitespace inside a phrase may wrap across lines.
fn strip_echoes(lines: &[String], typed: &[String], pending: &[String]) -> (Vec<String>, bool) {
    let mut phrases: Vec<Vec<char>> = typed
        .iter()
        .chain(pending.iter())
        .map(|s| s.chars().filter(|c| !c.is_whitespace()).collect())
        .filter(|chars: &Vec<char>| !chars.is_empty())
        .collect();
    phrases.sort_by(|a, b| b.len().cmp(&a.len()));
    let mut text = lines.join("\n");
    let mut removed = false;
    for phrase in phrases {
        loop {
            if !remove_one_echo(&mut text, &phrase) {
                break;
            }
            removed = true;
        }
    }
    let out: Vec<String> = text
        .split('\n')
        .map(|line| line.split_whitespace().collect::<Vec<_>>().join(" "))
        .filter(|line| !line.is_empty())
        .collect();
    (out, removed)
}

fn remove_one_echo(text: &mut String, phrase: &[char]) -> bool {
    if phrase.is_empty() {
        return false;
    }
    let norm: Vec<(char, usize, usize)> = text
        .char_indices()
        .filter(|(_, c)| !c.is_whitespace())
        .map(|(i, c)| (c, i, c.len_utf8()))
        .collect();
    if norm.len() < phrase.len() {
        return false;
    }
    let first_word = is_word_char(phrase[0]);
    let last_word = is_word_char(phrase[phrase.len() - 1]);
    let mut i = 0usize;
    while i + phrase.len() <= norm.len() {
        let matches = (0..phrase.len()).all(|k| norm[i + k].0 == phrase[k]);
        if !matches {
            i += 1;
            continue;
        }
        let start = norm[i].1;
        let last = norm[i + phrase.len() - 1];
        let end = last.1 + last.2;
        let before = text[..start].chars().next_back();
        let after = text[end..].chars().next();
        let pre_ok = !first_word || !before.map(is_word_char).unwrap_or(false);
        let post_ok = !last_word || !after.map(is_word_char).unwrap_or(false);
        if !pre_ok || !post_ok {
            i += 1;
            continue;
        }
        let replacement: String = text[start..end]
            .chars()
            .map(|c| if c == '\n' { '\n' } else { ' ' })
            .collect();
        text.replace_range(start..end, &replacement);
        return true;
    }
    false
}

// ---------------------------------------------------------------------------
// Replayable trace JSONL
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct TraceEvent {
    pub ts: String,
    pub turn: String,
    pub step: String,
    pub kind: String,
    pub ms: Option<i64>,
    pub data: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub snapshot_id: Option<String>,
}

#[derive(Clone, Debug)]
pub struct TraceWriter {
    path: PathBuf,
    max_bytes: u64,
    data_bytes: usize,
}

impl TraceWriter {
    pub fn new(path: impl Into<PathBuf>) -> Self {
        Self {
            path: path.into(),
            max_bytes: DEFAULT_TRACE_MAX_BYTES,
            data_bytes: DEFAULT_TRACE_DATA_BYTES,
        }
    }

    pub fn with_limits(path: impl Into<PathBuf>, max_bytes: u64, data_bytes: usize) -> Self {
        Self {
            path: path.into(),
            max_bytes,
            data_bytes,
        }
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    fn rotate(&self) {
        let Ok(meta) = std::fs::metadata(&self.path) else {
            return;
        };
        if meta.len() <= self.max_bytes {
            return;
        }
        let name = self
            .path
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("trace.jsonl");
        let prev_name = if let Some(stem) = name.strip_suffix(".jsonl") {
            format!("{stem}.1.jsonl")
        } else {
            format!("{name}.1")
        };
        let prev = self.path.with_file_name(prev_name);
        let _ = std::fs::remove_file(&prev);
        let _ = std::fs::rename(&self.path, prev);
    }

    pub fn emit(
        &self,
        turn: &str,
        step: &str,
        kind: &str,
        data: Value,
        ms: Option<i64>,
    ) -> std::io::Result<TraceEvent> {
        self.emit_with_snapshot(turn, step, kind, data, ms, None)
    }

    pub fn emit_with_snapshot(
        &self,
        turn: &str,
        step: &str,
        kind: &str,
        data: Value,
        ms: Option<i64>,
        snapshot_id: Option<String>,
    ) -> std::io::Result<TraceEvent> {
        let event = TraceEvent {
            ts: now_iso(),
            turn: turn.to_string(),
            step: step.to_string(),
            kind: kind.to_string(),
            ms,
            data: clip(&data, self.data_bytes),
            snapshot_id,
        };
        self.append(&event)?;
        Ok(event)
    }

    /// Proof events always carry the observation snapshot id at top level.
    pub fn record_proof(
        &self,
        turn: &str,
        step: &str,
        result: &ProofResult,
    ) -> std::io::Result<TraceEvent> {
        let status = match result.status {
            ProofStatus::Proven => "proven",
            ProofStatus::Unproven => "unproven",
        };
        let event = TraceEvent {
            ts: now_iso(),
            turn: turn.to_string(),
            step: step.to_string(),
            kind: "proof".to_string(),
            ms: None,
            data: clip(
                &json!({
                    "passed": result.passed,
                    "status": status,
                    "reason": result.reason,
                    "snapshot_id": result.snapshot_id,
                    "evidence": result.evidence,
                }),
                self.data_bytes,
            ),
            snapshot_id: Some(result.snapshot_id.clone()),
        };
        self.append(&event)?;
        Ok(event)
    }

    fn append(&self, event: &TraceEvent) -> std::io::Result<()> {
        if let Some(parent) = self.path.parent() {
            #[cfg(unix)]
            {
                use std::os::unix::fs::DirBuilderExt;
                std::fs::DirBuilder::new()
                    .recursive(true)
                    .mode(0o700)
                    .create(parent)?;
            }
            #[cfg(not(unix))]
            std::fs::create_dir_all(parent)?;
        }
        self.rotate();
        let line = serde_json::to_string(event).unwrap_or_default();
        let mut opts = OpenOptions::new();
        opts.create(true).append(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            opts.mode(0o600);
        }
        let mut file = opts.open(&self.path)?;
        file.write_all(line.as_bytes())?;
        file.write_all(b"\n")?;
        Ok(())
    }

    pub fn read(&self, tail: usize, turn: &str, kind: &str) -> Vec<Value> {
        let Ok(text) = std::fs::read_to_string(&self.path) else {
            return Vec::new();
        };
        let mut events: Vec<Value> = text
            .lines()
            .filter_map(|line| serde_json::from_str::<Value>(line).ok())
            .filter(|event| event.get("turn").is_some() && event.get("step").is_some())
            .filter(|event| {
                turn.is_empty()
                    || event.get("turn").and_then(|v| v.as_str()) == Some(turn)
            })
            .filter(|event| {
                kind.is_empty()
                    || event.get("kind").and_then(|v| v.as_str()) == Some(kind)
            })
            .collect();
        if events.len() > tail {
            events.drain(..events.len() - tail);
        }
        events
    }
}

fn clip(value: &Value, limit: usize) -> Value {
    match value {
        Value::String(s) if s.len() > limit => Value::String(clip_str(s, limit)),
        Value::String(s) => Value::String(s.clone()),
        Value::Array(items) => Value::Array(items.iter().map(|v| clip(v, limit)).collect()),
        Value::Object(map) => Value::Object(
            map.iter()
                .map(|(k, v)| (k.clone(), clip(v, limit)))
                .collect(),
        ),
        other => other.clone(),
    }
}

fn clip_str(s: &str, limit: usize) -> String {
    if s.len() <= limit {
        return s.to_string();
    }
    let mut end = limit;
    while end > 0 && !s.is_char_boundary(end) {
        end -= 1;
    }
    format!("{}…", &s[..end])
}

fn now_iso() -> String {
    let d = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let secs = d.as_secs();
    let days = secs / 86400;
    let rem = secs % 86400;
    let (h, m, s) = (rem / 3600, (rem % 3600) / 60, rem % 60);
    let (y, mo, dd) = civil(days as i64);
    let frac = if d.subsec_micros() > 0 {
        format!(".{:06}", d.subsec_micros())
    } else {
        String::new()
    };
    format!("{y:04}-{mo:02}-{dd:02}T{h:02}:{m:02}:{s:02}{frac}+00:00")
}

fn civil(z: i64) -> (i64, u32, u32) {
    let z = z + 719468;
    let era = z.div_euclid(146097);
    let doe = z.rem_euclid(146097);
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}
