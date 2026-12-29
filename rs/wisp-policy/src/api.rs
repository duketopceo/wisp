//! JSON dispatch for the policy core. Python calls the same rules through
//! `wispd` while the migration to the Rust daemon is in progress.

use crate::{
    always_human_hit, decide, floor_risky, target_words, word_hit, Decision, Mode,
};
use regex::Regex;
use serde_json::{json, Map, Value};
use std::sync::OnceLock;

const TEXT_INPUT: &[&str] = &["type_text", "key", "type_el"];
const SENSITIVE_MUTATING: &[&str] = &[
    "click", "type_text", "key", "fill", "press_el", "type_el", "focus_el",
];
const TYPING_TOOLS: &[&str] = &["type_text", "key", "type_el"];
const POINTING_TOOLS: &[&str] = &["press_el", "focus_el"];
const CLICK_TOOLS: &[&str] = &["click", "press_el", "focus_el"];
const FLOOR_TOOLS: &[&str] = &["click", "fill", "press_el", "type_el", "focus_el"];
const EL_TOOLS: &[&str] = &["press_el", "type_el", "focus_el"];
const SKILL_OPS: &[&str] = &["create", "edit"];
const PASSIVE_LAYERS: &[&str] = &["omarchy-background", "omarchy-notifications", "wisp-points"];

const SHELL_DENYLIST: &[&str] = &[
    "rm -rf /", "rm -rf ~", "rm -rf $HOME", "mkfs", "dd if=", ":(){ ",
    "shutdown", "reboot",
];

const MCP_T3: &[&str] = &[
    "oauth", "login", "signin", "sign_in", "credential", "password", "passwd",
    "secret", "token", "payment", "purchase", "checkout", "billing",
];
const MCP_READ: &[&str] = &[
    "list", "get", "read", "search", "fetch", "query", "describe", "find",
    "status", "show", "tabs", "poll", "snapshot", "inspect",
];
const MCP_WRITE: &[&str] = &[
    "delete", "remove", "purge", "create", "update", "write", "send", "post",
    "put", "set", "move", "rename", "execute", "run", "submit", "replace",
    "close", "modify", "drop", "insert", "add", "new", "edit", "open", "click",
    "fill", "navigate", "unlock", "charge", "buy", "pay", "import", "export",
    "save", "delete_all", "destroy", "approve",
];
const MCP_SEND: &[&str] = &[
    "send", "post", "reply", "forward", "publish", "tweet", "comment", "message",
    "email", "invite", "share",
];
const MCP_DELETE: &[&str] = &[
    "delete", "remove", "purge", "destroy", "drop", "trash", "archive",
];

const CHORD_REFUSAL: &str =
    "REFUSED (gauntlet: super and alt chords reach the compositor, not the window)";

fn secret_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(r"(?-u:\b)(?:sk_live_[A-Za-z0-9]{10,}|rk_live_[A-Za-z0-9]{10,}|whsec_[A-Za-z0-9]{10,})(?-u:\b)")
            .expect("secret regex")
    })
}

fn destructive_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(
            r"(^|[;&|]\s*|\s)(rm|rmdir|mv|cp|dd|shred|truncate|mkfs\S*|chmod|chown|kill|pkill|killall)\b|>|\bgit\s+(push|reset|clean|checkout\s+--)\b|\b(pacman|yay|paru)\s+-R|\b(apt|apt-get|dnf)\s+(remove|purge)\b|\b(curl|wget)\b.*\s(-(d|X|F|T)\b|--(data|upload-file|post-data|form))|\bsed\s+(-\w*i|--in-place)|\bfind\b.*\s-(delete|exec)\b|\btee\b|\b(sudo|doas|mail|mailx|sendmail|msmtp|scp|rsync|sftp|gio\s+trash|trash-put|unlink)\b|\bgh\s+\w+\s+(create|delete|merge|close|comment)\b",
        )
        .expect("destructive regex")
    })
}

fn coord_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"^\s*(-?\d+)\s*,\s*(-?\d+)").expect("coord regex"))
}

fn s<'a>(v: &'a Value, key: &str) -> &'a str {
    v.get(key).and_then(Value::as_str).unwrap_or("")
}

fn b(v: &Value, key: &str) -> bool {
    v.get(key).and_then(Value::as_bool).unwrap_or(false)
}

fn stringify(v: Option<&Value>) -> String {
    match v {
        None | Some(Value::Null) => String::new(),
        Some(Value::String(x)) => x.clone(),
        Some(Value::Bool(x)) => x.to_string(),
        Some(Value::Number(x)) => x.to_string(),
        Some(other) => other.to_string(),
    }
}

fn norm_addr(a: &str) -> String {
    let a = a.trim().to_lowercase();
    if !a.is_empty() && !a.starts_with("0x") {
        format!("0x{a}")
    } else {
        a
    }
}

fn dev<'a>(cfg: &'a Value, key: &str) -> Option<&'a Value> {
    cfg.get("dev")?.get(key)
}

fn is_gauntlet(cfg: &Value) -> bool {
    stringify(dev(cfg, "gauntlet")).to_lowercase() == "true"
}

fn sandbox_root(cfg: &Value) -> String {
    stringify(dev(cfg, "sandbox_root")).trim().to_string()
}

fn sandbox_windows(cfg: &Value) -> Vec<String> {
    let raw = stringify(dev(cfg, "sandbox_windows"));
    let mut out = Vec::new();
    for part in raw.split(',') {
        if part.trim().is_empty() {
            continue;
        }
        let addr = norm_addr(part);
        if !out.contains(&addr) {
            out.push(addr);
        }
    }
    out
}

fn shell_sandboxed(name: &str, cfg: &Value) -> bool {
    name == "shell" && is_gauntlet(cfg) && !sandbox_root(cfg).is_empty()
}

fn skill_op(arg: &str) -> String {
    arg.split('|').next().unwrap_or("").trim().to_lowercase()
}

fn global_chord(arg: &str) -> bool {
    let compact = arg.to_lowercase().replace(' ', "");
    let parts: Vec<&str> = compact.split('+').collect();
    parts.len() > 1
        && parts[..parts.len() - 1]
            .iter()
            .any(|m| matches!(*m, "super" | "meta" | "cmd" | "alt" | "mod4" | "win"))
}

fn is_split_ws(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}'..='\u{1f}')
}

fn split_ws_max(text: &str, max: usize) -> Vec<&str> {
    let mut parts = Vec::new();
    let mut rest = text.trim_start_matches(is_split_ws);
    while parts.len() + 1 < max && !rest.is_empty() {
        match rest.find(is_split_ws) {
            Some(i) => {
                parts.push(&rest[..i]);
                rest = rest[i..].trim_start_matches(is_split_ws);
            }
            None => {
                parts.push(rest);
                rest = "";
            }
        }
    }
    if !rest.is_empty() && parts.len() < max {
        parts.push(rest);
    }
    parts
}

fn tool_tokens(tool: &str) -> Vec<&str> {
    tool.split(|c: char| c == '_' || c == '.' || c == '-' || c == '/' || c.is_whitespace())
        .filter(|t| !t.is_empty())
        .collect()
}

fn mcp_tier(arg: &str) -> &'static str {
    let parts = split_ws_max(arg, 3);
    if parts.len() < 2 {
        return "T2";
    }
    let probe = format!("{} {}", parts[0], parts[1]).to_lowercase();
    if MCP_T3.iter().any(|h| probe.contains(h)) {
        return "T3";
    }
    let tool = parts[1].to_lowercase();
    let tool = tool.rsplit('/').next().unwrap_or("");
    let tokens = tool_tokens(tool);
    if tokens.iter().any(|t| MCP_WRITE.contains(t)) {
        return "T2";
    }
    if let Some(first) = tokens.first() {
        if MCP_READ.contains(first) {
            if parts.len() < 3 {
                return "T0";
            }
            let payload = serde_json::from_str::<Value>(parts[2]).ok();
            if let Some(Value::Object(map)) = &payload {
                if map.is_empty() {
                    return "T0";
                }
                let action = stringify(map.get("action")).to_lowercase();
                if !action.is_empty() {
                    let head = action
                        .split(|c: char| c == '_' || c == '.' || c.is_whitespace())
                        .next()
                        .unwrap_or("");
                    if MCP_READ.contains(&head) {
                        return "T0";
                    }
                }
            }
        }
    }
    "T2"
}

fn mode_of(cfg: &Value) -> &'static str {
    let raw = cfg
        .get("agent")
        .and_then(|a| a.get("autonomy"))
        .map(|_| stringify(cfg.get("agent").and_then(|a| a.get("autonomy"))))
        .unwrap_or_default();
    match raw.trim().to_lowercase().as_str() {
        "guided" => "guided",
        "always_ask" => "always_ask",
        _ => "autonomous",
    }
}

fn parse_mode(cfg: &Value) -> Mode {
    match mode_of(cfg) {
        "guided" => Mode::Guided,
        "always_ask" => Mode::AlwaysAsk,
        _ => Mode::Autonomous,
    }
}

fn refine_tier(name: &str, arg: &str, tier: &str, safe_shell_kind: &str) -> String {
    if name == "memory" {
        let op = if let Some((_, rest)) = arg.split_once('|') {
            rest.split('|').next().unwrap_or("").trim().to_lowercase()
        } else {
            String::new()
        };
        return if op == "add" { "T1" } else { "T2" }.to_string();
    }
    if name == "mcp_call" {
        return mcp_tier(arg).to_string();
    }
    if name == "skill_manage" {
        return if skill_op(arg) == "list" { "T0" } else { "T2" }.to_string();
    }
    if name == "shell" {
        return match safe_shell_kind {
            "read" => "T0",
            "create" => "T1",
            _ => tier,
        }
        .to_string();
    }
    tier.to_string()
}

fn hard_stop(name: &str, arg: &str, safe_shell: bool, credential_path: bool) -> Option<&'static str> {
    let text_input = TEXT_INPUT.contains(&name);
    if (text_input || SENSITIVE_MUTATING.contains(&name)) && always_human_hit(arg).is_some() {
        return Some("always_human");
    }
    if (text_input || name == "fill" || name == "shell") && secret_re().is_match(arg) {
        return Some("credentials");
    }
    if name == "post_send" {
        return Some("send");
    }
    if name == "memory" {
        let op = if let Some((_, rest)) = arg.split_once('|') {
            rest.split('|').next().unwrap_or("").trim().to_lowercase()
        } else {
            String::new()
        };
        return if op == "replace" || op == "remove" {
            Some("irreversible")
        } else {
            None
        };
    }
    if name == "skill_manage" {
        let op = skill_op(arg);
        return if op == "delete" || op == "remove_file" {
            Some("irreversible")
        } else {
            None
        };
    }
    if name == "mcp_call" {
        let parts = split_ws_max(arg, 3);
        let probe = parts
            .iter()
            .take(2)
            .copied()
            .collect::<Vec<_>>()
            .join(" ")
            .to_lowercase();
        if ["payment", "purchase", "checkout", "billing", "charge", "buy", "pay"]
            .iter()
            .any(|h| probe.contains(h))
        {
            return Some("money");
        }
        if [
            "oauth", "login", "signin", "sign_in", "credential", "password",
            "passwd", "secret", "token",
        ]
        .iter()
        .any(|h| probe.contains(h))
        {
            return Some("credentials");
        }
        let tool = parts.get(1).copied().unwrap_or("").to_lowercase();
        let tool = tool.rsplit('/').next().unwrap_or("");
        let toks = tool_tokens(tool);
        if toks.iter().any(|t| MCP_SEND.contains(t)) {
            return Some("send");
        }
        if toks.iter().any(|t| MCP_DELETE.contains(t)) {
            return Some("irreversible");
        }
        return None;
    }
    if name == "shell" {
        if safe_shell {
            return None;
        }
        if credential_path {
            return Some("credentials");
        }
        if destructive_re().is_match(arg) {
            return Some("irreversible");
        }
        return None;
    }
    if name == "click" {
        return word_hit(&target_words(arg));
    }
    if name == "fill" {
        let first = arg.split_whitespace().next().unwrap_or("");
        return word_hit(&target_words(first));
    }
    None
}

fn secret_hit(text: &str) -> bool {
    secret_re().is_match(text)
}

fn shell_denied(cmd: &str) -> bool {
    let c = cmd.to_lowercase();
    SHELL_DENYLIST.iter().any(|d| c.contains(d))
}

fn to_int(v: &Value) -> Option<i64> {
    match v {
        Value::Number(n) => n
            .as_i64()
            .or_else(|| n.as_f64().map(|f| f.trunc() as i64)),
        Value::String(x) => x.trim().parse::<i64>().ok(),
        Value::Bool(x) => Some(if *x { 1 } else { 0 }),
        _ => None,
    }
}

fn to_num(v: &Value) -> Option<f64> {
    match v {
        Value::Number(n) => n.as_f64(),
        _ => None,
    }
}

fn row_str(row: &Value, key: &str) -> String {
    row.get(key)
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string()
}

fn row_rect(row: &Value) -> Option<(i64, i64, i64, i64)> {
    let rect = row.get("rect")?.as_array()?;
    if rect.len() < 4 {
        return None;
    }
    Some((
        to_int(&rect[0])?,
        to_int(&rect[1])?,
        to_int(&rect[2])?,
        to_int(&rect[3])?,
    ))
}

fn row_at_point(x: i64, y: i64, rows: &Value) -> Option<Value> {
    let list: Vec<&Value> = match rows {
        Value::Array(a) => a.iter().collect(),
        Value::Object(m) => m.values().collect(),
        _ => return None,
    };
    let mut best: Option<(i128, Value)> = None;
    for r in list {
        if !r.is_object() {
            continue;
        }
        let Some((rx, ry, rw, rh)) = row_rect(r) else {
            continue;
        };
        if rw <= 0 || rh <= 0 {
            continue;
        }
        let inside = rx as i128 <= x as i128
            && (x as i128) < rx as i128 + rw as i128
            && ry as i128 <= y as i128
            && (y as i128) < ry as i128 + rh as i128;
        if !inside {
            continue;
        }
        let area = rw as i128 * rh as i128;
        if best.as_ref().map(|(a, _)| area < *a).unwrap_or(true) {
            best = Some((
                area,
                json!({
                    "name": row_str(r, "name"),
                    "dialog_title": row_str(r, "dialog_title"),
                }),
            ));
        }
    }
    best.map(|(_, row)| row)
}

fn converted_point(v: &Value) -> Option<(i64, i64)> {
    let arr = v.as_array()?;
    if arr.len() < 2 {
        return None;
    }
    Some((to_int(&arr[0])?, to_int(&arr[1])?))
}

fn row_at(target: &str, rows: &Value, converted: &Value) -> Option<Value> {
    let caps = coord_re().captures(target)?;
    let raw = (caps.get(1)?.as_str().parse::<i64>().ok()?, caps.get(2)?.as_str().parse::<i64>().ok()?);
    let mut pts = Vec::new();
    if let Some(conv) = converted_point(converted) {
        if conv != raw {
            pts.push(conv);
        }
    }
    pts.push(raw);
    let hits: Vec<Value> = pts
        .into_iter()
        .filter_map(|(x, y)| row_at_point(x, y, rows))
        .collect();
    if let Some(r) = hits.iter().find(|r| {
        floor_risky(&row_str(r, "name")) || floor_risky(&row_str(r, "dialog_title"))
    }) {
        return Some(r.clone());
    }
    hits.first().cloned()
}

fn clip60(s: &str) -> String {
    s.chars().take(60).collect()
}

fn ref_number(target: &str) -> Option<i64> {
    let t = target.trim();
    let t = t.strip_prefix('#').unwrap_or(t);
    let digits: String = t.chars().take_while(|c| c.is_ascii_digit()).collect();
    if digits.is_empty() {
        return None;
    }
    digits.parse().ok()
}

fn row_n_match(row: &Value, n: i64) -> bool {
    match row.get("n") {
        Some(Value::Number(num)) => num
            .as_i64()
            .map(|v| v == n)
            .or_else(|| num.as_f64().map(|f| f == n as f64))
            .unwrap_or(false),
        Some(Value::String(x)) => x.parse::<i64>().ok() == Some(n),
        _ => false,
    }
}

fn row_n_match_key(row: &Value, key: Option<&str>, n: i64) -> bool {
    if row_n_match(row, n) {
        return true;
    }
    key.and_then(ref_number).map(|k| k == n).unwrap_or(false)
}

fn floor_message(name: &str, arg: &str, target_desc: &str, rows: &Value, converted: &Value) -> String {
    if !FLOOR_TOOLS.contains(&name) {
        return String::new();
    }
    let mut target = arg.trim().to_string();
    if name == "fill" || name == "type_el" {
        target = arg.split_whitespace().next().unwrap_or("").to_string();
    }
    if coord_re().is_match(&target) {
        let mut desc = target_desc.to_string();
        if desc.is_empty() {
            let row = row_at(&target, rows, converted);
            if let Some(row) = row {
                desc = row_str(&row, "name");
                let dialog = row_str(&row, "dialog_title");
                if !floor_risky(&desc) && !dialog.is_empty() && floor_risky(&dialog) {
                    let who = if desc.is_empty() { "unnamed element".to_string() } else { desc };
                    return format!("{who} in dialog {}", clip60(&dialog));
                }
            }
        }
        return if floor_risky(&desc) {
            format!("target is {}", clip60(&desc))
        } else {
            String::new()
        };
    }
    if !(target.starts_with('#') || (EL_TOOLS.contains(&name) && !target.is_empty() && target.chars().all(|c| c.is_ascii_digit()))) {
        return String::new();
    }
    let Some(n) = ref_number(&target) else {
        return String::new();
    };
    let found: Option<&Value> = match rows {
        Value::Array(a) => a.iter().find(|r| r.is_object() && row_n_match(r, n)),
        Value::Object(m) => m
            .iter()
            .find(|(k, r)| r.is_object() && row_n_match_key(r, Some(k), n))
            .map(|(_, r)| r),
        _ => None,
    };
    let Some(row) = found else {
        return String::new();
    };
    let name_s = row_str(row, "name");
    if floor_risky(&name_s) {
        return format!("target is {}", clip60(&name_s));
    }
    let dialog = row_str(row, "dialog_title");
    if !dialog.is_empty() && floor_risky(&dialog) {
        let who = if name_s.is_empty() { "unnamed element".to_string() } else { name_s };
        return format!("{who} in dialog {}", clip60(&dialog));
    }
    String::new()
}

fn in_rect(x: f64, y: f64, at: &Value, size: &Value) -> bool {
    let (Some(at), Some(size)) = (at.as_array(), size.as_array()) else {
        return false;
    };
    if at.len() < 2 || size.len() < 2 {
        return false;
    }
    let (Some(ax), Some(ay), Some(sw), Some(sh)) = (
        to_num(&at[0]),
        to_num(&at[1]),
        to_num(&size[0]),
        to_num(&size[1]),
    ) else {
        return false;
    };
    ax <= x && x < ax + sw && ay <= y && y < ay + sh
}

fn visible_ws(mons: &[Value]) -> Vec<Value> {
    let mut ids = Vec::new();
    for m in mons {
        for key in ["activeWorkspace", "specialWorkspace"] {
            if let Some(w) = m.get(key).and_then(Value::as_object) {
                if let Some(id) = w.get("id") {
                    if id.is_null() || id.as_i64() == Some(0) {
                        continue;
                    }
                    if !ids.contains(id) {
                        ids.push(id.clone());
                    }
                }
            }
        }
    }
    ids
}

fn click_refusal(cmd: &Value, cfg: &Value) -> Result<Value, String> {
    let allowed = sandbox_windows(cfg);
    if allowed.is_empty() {
        return Ok(json!("REFUSED (gauntlet: no sandbox window is registered)"));
    }
    if b(cmd, "compositor_error") {
        return Ok(json!("REFUSED (gauntlet: cannot read the compositor for the click)"));
    }
    let x = cmd.get("x").and_then(to_int);
    let y = cmd.get("y").and_then(to_int);
    let clients = cmd.get("clients");
    let monitors = cmd.get("monitors");
    let layers = cmd.get("layers");
    let (Some(x), Some(y), Some(Value::Array(clients)), Some(Value::Array(monitors)), Some(Value::Object(layers))) =
        (x, y, clients, monitors, layers)
    else {
        return Ok(json!("REFUSED (gauntlet: cannot read the compositor for the click)"));
    };
    let vis = visible_ws(monitors);
    let mut under: Vec<String> = Vec::new();
    for c in clients {
        let Some(obj) = c.as_object() else { continue };
        if obj.get("mapped").and_then(Value::as_bool) != Some(true) {
            continue;
        }
        if obj.get("hidden").and_then(Value::as_bool) == Some(true) {
            continue;
        }
        let ws = obj
            .get("workspace")
            .and_then(Value::as_object)
            .and_then(|w| w.get("id"));
        if let Some(ws) = ws {
            if !vis.iter().any(|v| v == ws) {
                continue;
            }
        } else {
            continue;
        }
        let at = obj.get("at").unwrap_or(&Value::Null);
        let size = obj.get("size").unwrap_or(&Value::Null);
        if in_rect(x as f64, y as f64, at, size) {
            under.push(norm_addr(obj.get("address").map(|a| stringify(Some(a))).unwrap_or_default().as_str()));
        }
    }
    if under.is_empty() {
        return Ok(json!("REFUSED (gauntlet: no sandbox window under the click point)"));
    }
    if under.iter().any(|a| !allowed.contains(a)) {
        return Ok(json!("REFUSED (gauntlet: a window that is not a sandbox window is under the click point)"));
    }
    let mut offs: Vec<(f64, f64)> = vec![(0.0, 0.0)];
    for m in monitors {
        if m.is_object() {
            let ox = m.get("x").and_then(to_num).unwrap_or(0.0);
            let oy = m.get("y").and_then(to_num).unwrap_or(0.0);
            offs.push((ox, oy));
        }
    }
    for per_mon in layers.values() {
        let Some(levels) = per_mon.get("levels") else { continue };
        let Some(levels) = levels.as_object() else { continue };
        for (lvl, items) in levels {
            if lvl == "0" || lvl == "1" {
                continue;
            }
            let Some(items) = items.as_array() else { continue };
            for l in items {
                let Some(obj) = l.as_object() else { continue };
                let ns = obj.get("namespace").map(|v| stringify(Some(v))).unwrap_or_default();
                if PASSIVE_LAYERS.contains(&ns.as_str()) {
                    continue;
                }
                for (ox, oy) in &offs {
                    let (Some(lx), Some(ly), Some(lw), Some(lh)) = (
                        obj.get("x").and_then(to_num),
                        obj.get("y").and_then(to_num),
                        obj.get("w").and_then(to_num),
                        obj.get("h").and_then(to_num),
                    ) else {
                        return Ok(json!("REFUSED (gauntlet: unreadable layer surface over the click point)"));
                    };
                    let at = json!([lx + ox, ly + oy]);
                    let size = json!([lw, lh]);
                    if in_rect(x as f64, y as f64, &at, &size) {
                        let label = if ns.is_empty() { "?" } else { ns.as_str() };
                        let label: String = label.chars().take(40).collect();
                        return Ok(json!(format!(
                            "REFUSED (gauntlet: a layer surface ({label}) is over the click point)"
                        )));
                    }
                }
            }
        }
    }
    Ok(Value::Null)
}

fn sandbox_refusal(cmd: &Value, cfg: &Value) -> Value {
    let allowed = sandbox_windows(cfg);
    if allowed.is_empty() {
        return json!("REFUSED (gauntlet: no sandbox window is registered)");
    }
    if !b(cmd, "focused_ready") {
        return json!({"needs_focus": true});
    }
    if b(cmd, "focused_error") {
        return json!("REFUSED (gauntlet: cannot read the focused window)");
    }
    let addr = norm_addr(s(cmd, "focused_address"));
    if addr.is_empty() || !allowed.contains(&addr) {
        return json!("REFUSED (gauntlet sandbox: the focused window is not a sandbox window)");
    }
    Value::Null
}

fn preempt(cmd: &Value, cfg: &Value) -> Value {
    if !is_gauntlet(cfg) {
        return Value::Null;
    }
    let name = s(cmd, "name");
    let arg = s(cmd, "arg");
    if name == "key" && global_chord(arg) {
        return json!(CHORD_REFUSAL);
    }
    if TYPING_TOOLS.contains(&name) || POINTING_TOOLS.contains(&name) {
        return sandbox_refusal(cmd, cfg);
    }
    if name == "skill_manage" && !SKILL_OPS.contains(&skill_op(arg).as_str()) && skill_op(arg) != "list" {
        return json!("REFUSED (gauntlet allows skill create and edit only)");
    }
    if name == "shell" && sandbox_root(cfg).is_empty() {
        return json!("REFUSED (gauntlet: no sandbox workspace for the shell)");
    }
    Value::Null
}

fn keystroke_guard(cmd: &Value, cfg: &Value) -> Value {
    if !is_gauntlet(cfg) {
        return Value::Null;
    }
    let arg = s(cmd, "arg");
    if global_chord(arg) {
        return json!(CHORD_REFUSAL);
    }
    sandbox_refusal(cmd, cfg)
}

fn element_guard(cmd: &Value, cfg: &Value) -> Value {
    if !is_gauntlet(cfg) {
        return Value::Null;
    }
    let window = cmd.get("window").unwrap_or(&Value::Null);
    let title = s(cmd, "title");
    if window.get("by_pid").and_then(Value::as_bool) != Some(true) {
        return json!("REFUSED (gauntlet: the element's app is known only by its name)");
    }
    let allowed = sandbox_windows(cfg);
    let addr = norm_addr(&stringify(window.get("address")));
    let wtitle = stringify(window.get("title"));
    if !allowed.contains(&addr) || title.is_empty() || title != wtitle {
        return json!("REFUSED (gauntlet: the element's window is not a sandbox window)");
    }
    if b(cmd, "clients_error") {
        return json!("REFUSED (gauntlet: cannot read the compositor's windows)");
    }
    let Some(clients) = cmd.get("clients").and_then(Value::as_array) else {
        return json!("REFUSED (gauntlet: cannot read the compositor's windows)");
    };
    let pid = window.get("pid").cloned().unwrap_or(Value::Null);
    let mut twins = false;
    for c in clients {
        let Some(obj) = c.as_object() else {
            return json!("REFUSED (gauntlet: cannot read the compositor's windows)");
        };
        let cpid = obj.get("pid").cloned().unwrap_or(Value::Null);
        let ctitle = obj.get("title").cloned().unwrap_or(Value::Null);
        let caddr = norm_addr(&stringify(obj.get("address")));
        if cpid == pid && ctitle == Value::String(title.to_string()) && !allowed.contains(&caddr) {
            twins = true;
            break;
        }
    }
    if twins {
        return json!("REFUSED (gauntlet: a window outside the sandbox looks the same as the element's window)");
    }
    Value::Null
}

fn pre_approved(cmd: &Value, cfg: &Value) -> Value {
    if !is_gauntlet(cfg) {
        return json!({"result": false});
    }
    let name = s(cmd, "name");
    let arg = s(cmd, "arg");
    if name == "skill_manage" {
        return json!({"result": SKILL_OPS.contains(&skill_op(arg).as_str())});
    }
    if TYPING_TOOLS.contains(&name) || POINTING_TOOLS.contains(&name) {
        return json!({"result": false});
    }
    if shell_sandboxed(name, cfg) {
        return json!({"result": true});
    }
    if CLICK_TOOLS.contains(&name) {
        return json!({"need_surface": true, "allow_unknown": true, "need_sandbox": true});
    }
    json!({"result": false})
}

fn dispatch(cmd: &Value) -> Result<Value, String> {
    let cfg = cmd.get("cfg").unwrap_or(&Value::Null);
    let action = s(cmd, "action");
    let arg = s(cmd, "arg");
    match action {
        "mode" => Ok(json!(mode_of(cfg))),
        "decision" => {
            let tier = s(cmd, "tier");
            let out = match decide(tier, parse_mode(cfg)) {
                Decision::Run => "run",
                Decision::Confirm => "confirm",
                Decision::Handoff => "handoff",
            };
            Ok(json!(out))
        }
        "always_human_hit" => Ok(json!(always_human_hit(arg))),
        "secret_hit" => Ok(json!(secret_hit(arg))),
        "shell_denied" => Ok(json!(shell_denied(arg))),
        "sensitive_mutating" => Ok(json!(SENSITIVE_MUTATING.contains(&s(cmd, "name")))),
        "refine_tier" => Ok(json!(refine_tier(
            s(cmd, "name"),
            arg,
            s(cmd, "tier"),
            s(cmd, "safe_shell_kind"),
        ))),
        "hard_stop" => Ok(json!(hard_stop(
            s(cmd, "name"),
            arg,
            b(cmd, "safe_shell"),
            b(cmd, "credential_path"),
        ))),
        "floor" => Ok(json!(floor_message(
            s(cmd, "name"),
            arg,
            s(cmd, "target_desc"),
            cmd.get("rows").unwrap_or(&Value::Null),
            cmd.get("converted").unwrap_or(&Value::Null),
        ))),
        "floor_risky" => Ok(json!(floor_risky(arg))),
        "is_gauntlet" => Ok(json!(is_gauntlet(cfg))),
        "sandbox_windows" => Ok(json!(sandbox_windows(cfg))),
        "sandbox_root" => Ok(json!(sandbox_root(cfg))),
        "shell_sandboxed" => Ok(json!(shell_sandboxed(s(cmd, "name"), cfg))),
        "sandbox_refusal" => Ok(sandbox_refusal(cmd, cfg)),
        "preempt" => Ok(preempt(cmd, cfg)),
        "keystroke_guard" => Ok(keystroke_guard(cmd, cfg)),
        "click_refusal" => click_refusal(cmd, cfg),
        "element_guard" => Ok(element_guard(cmd, cfg)),
        "pre_approved" => Ok(pre_approved(cmd, cfg)),
        other => Err(format!("unknown policy action '{other}'")),
    }
}

/// Handle one JSON policy request and return an `{ok, value}` envelope.
pub fn handle(cmd: &Value) -> Value {
    match dispatch(cmd) {
        Ok(value) => json!({"ok": true, "value": value}),
        Err(error) => json!({"ok": false, "error": error}),
    }
}

#[allow(dead_code)]
fn _unused(_: Map<String, Value>) {}
