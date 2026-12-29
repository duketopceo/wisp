use serde_json::Value;
use wisp_policy::api::handle;

const VECTORS: &str = include_str!("vectors.json");

#[test]
fn frozen_policy_vectors_match_core() {
    let root: Value = serde_json::from_str(VECTORS).expect("vectors.json parses");
    let vectors = root
        .get("vectors")
        .and_then(Value::as_array)
        .expect("vectors array");
    assert!(vectors.len() >= 150, "expected the full frozen vector set");

    for vector in vectors {
        let name = vector
            .get("name")
            .and_then(Value::as_str)
            .expect("vector name");
        let action = vector
            .get("action")
            .and_then(Value::as_str)
            .expect("vector action");
        let mut cmd = vector
            .get("params")
            .cloned()
            .unwrap_or_else(|| serde_json::json!({}));
        let object = cmd.as_object_mut().expect("vector params object");
        object.insert("action".to_string(), Value::String(action.to_string()));
        let expect = vector.get("expect").cloned().unwrap_or(Value::Null);
        let got = handle(&cmd);
        assert_eq!(
            got.get("ok"),
            Some(&Value::Bool(true)),
            "{name}: envelope was {got}"
        );
        assert_eq!(
            got.get("value"),
            Some(&expect),
            "{name}: action={action} cmd={cmd}"
        );
    }
}

#[test]
fn unknown_policy_action_is_an_error() {
    let got = handle(&serde_json::json!({"action": "does_not_exist"}));
    assert_eq!(got.get("ok"), Some(&Value::Bool(false)));
    assert!(got
        .get("error")
        .and_then(Value::as_str)
        .unwrap_or("")
        .contains("unknown policy action"));
}
