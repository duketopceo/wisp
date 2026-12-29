use serde::Deserialize;
use serde_json::Value;
use wisp_element_table::{Bounds, ElementId, ElementTable, ResolveError, Snapshot};

fn fixture<T: for<'de> Deserialize<'de>>(name: &str) -> T {
    let root: Value = serde_json::from_str(include_str!("fixtures.json")).unwrap();
    serde_json::from_value(root[name].clone()).unwrap()
}

#[derive(Deserialize)]
struct LayoutShift {
    max_age_ms: u64,
    first: Snapshot,
    second: Snapshot,
    id: ElementId,
    now_ms: u64,
    expected_bounds: Bounds,
}

#[derive(Deserialize)]
struct LabelChange {
    max_age_ms: u64,
    first: Snapshot,
    second: Snapshot,
    old_id: ElementId,
    new_id: ElementId,
    now_ms: u64,
}

#[derive(Deserialize)]
struct Stale {
    max_age_ms: u64,
    snapshot: Snapshot,
    id: ElementId,
    now_ms: u64,
}

#[test]
fn same_element_survives_layout_shift() {
    let case: LayoutShift = fixture("layout_shift");
    let mut table = ElementTable::new(case.max_age_ms);
    table.apply(&case.first).unwrap();
    table.apply(&case.second).unwrap();

    let target = table.resolve(&case.id, case.now_ms).unwrap();
    assert_eq!(target.bounds, case.expected_bounds);
    assert_eq!(target.snapshot_id, "obs-2");
}

#[test]
fn changed_label_is_a_new_target() {
    let case: LabelChange = fixture("label_change");
    let mut table = ElementTable::new(case.max_age_ms);
    table.apply(&case.first).unwrap();
    table.apply(&case.second).unwrap();

    assert_eq!(
        table.resolve(&case.old_id, case.now_ms),
        Err(ResolveError::NotInLatestSnapshot {
            id: case.old_id,
            snapshot_id: "obs-2".into(),
        })
    );
    assert_eq!(
        table
            .resolve(&case.new_id, case.now_ms)
            .unwrap()
            .snapshot_id,
        "obs-2"
    );
}

#[test]
fn stale_observation_refuses_action() {
    let case: Stale = fixture("stale");
    let mut table = ElementTable::new(case.max_age_ms);
    table.apply(&case.snapshot).unwrap();

    assert_eq!(
        table.resolve(&case.id, case.now_ms),
        Err(ResolveError::StaleObservation {
            snapshot_id: "obs-1".into(),
            age_ms: 6000,
            max_age_ms: 5000,
        })
    );
}
