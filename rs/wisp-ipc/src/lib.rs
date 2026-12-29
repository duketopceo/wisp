//! Typed request contract shared by the GUI and core daemon.
//!
//! The GUI speaks newline-delimited JSON over wispd's local socket. Each
//! request must round-trip through this enum so the Rust core cannot silently
//! drift from the command shapes emitted by `apps/wisp-gui/lib/model.js`.

use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

/// Every request the desktop GUI is allowed to send to wispd.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "cmd", rename_all = "snake_case")]
pub enum Request {
    Status,
    Config {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        set: Option<BTreeMap<String, String>>,
    },
    Agent {
        task: String,
    },
    TaskCancel {
        name: String,
    },
    Receipts,
    Receipt {
        turn: String,
    },
}

impl Request {
    pub fn parse(raw: &str) -> Result<Self, serde_json::Error> {
        serde_json::from_str(raw)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn gui_model_requests_round_trip() {
        let samples = [
            (r#"{"cmd":"status"}"#, Request::Status),
            (r#"{"cmd":"config"}"#, Request::Config { set: None }),
            (
                r#"{"cmd":"agent","task":"open downloads"}"#,
                Request::Agent {
                    task: "open downloads".into(),
                },
            ),
            (
                r#"{"cmd":"task_cancel","name":"task-1"}"#,
                Request::TaskCancel {
                    name: "task-1".into(),
                },
            ),
            (r#"{"cmd":"receipts"}"#, Request::Receipts),
            (
                r#"{"cmd":"receipt","turn":"turn-7"}"#,
                Request::Receipt {
                    turn: "turn-7".into(),
                },
            ),
        ];
        for (raw, want) in samples {
            let got = Request::parse(raw).unwrap();
            assert_eq!(got, want);
            let encoded = serde_json::to_string(&got).unwrap();
            assert_eq!(Request::parse(&encoded).unwrap(), want);
        }
    }

    #[test]
    fn config_set_uses_section_key_strings() {
        let req = Request::parse(r#"{"cmd":"config","set":{"ui.theme":"light"}}"#).unwrap();
        let Request::Config { set: Some(set) } = req else {
            panic!("wrong variant");
        };
        assert_eq!(set.get("ui.theme").map(String::as_str), Some("light"));
    }

    #[test]
    fn unknown_commands_and_missing_fields_are_rejected() {
        assert!(Request::parse(r#"{"cmd":"launch_missiles"}"#).is_err());
        assert!(Request::parse(r#"{"cmd":"receipt"}"#).is_err());
        assert!(Request::parse(r#"{"cmd":"task_cancel"}"#).is_err());
    }
}
