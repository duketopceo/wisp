//! Stable element targets for Wisp actions.
//!
//! Identity excludes screen bounds so an element keeps its id when layout
//! shifts. Bounds only disambiguate repeated role/label/window tuples.

use std::collections::{BTreeMap, HashMap};
use std::fmt;

use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
pub struct ElementId {
    pub role: String,
    pub label: String,
    pub window: String,
    pub occurrence: u32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct Bounds {
    pub y: i32,
    pub x: i32,
    pub width: u32,
    pub height: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Element {
    pub role: String,
    pub label: String,
    pub window: String,
    pub bounds: Bounds,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Snapshot {
    pub id: String,
    pub captured_at_ms: u64,
    pub elements: Vec<Element>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Target {
    pub snapshot_id: String,
    pub bounds: Bounds,
    pub seen_at_ms: u64,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ApplyError {
    EmptySnapshotId,
    OutOfOrderSnapshot { got_ms: u64, latest_ms: u64 },
}

impl fmt::Display for ApplyError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::EmptySnapshotId => write!(f, "snapshot id is empty"),
            Self::OutOfOrderSnapshot { got_ms, latest_ms } => {
                write!(
                    f,
                    "snapshot captured at {got_ms} ms precedes {latest_ms} ms"
                )
            }
        }
    }
}

impl std::error::Error for ApplyError {}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ResolveError {
    NoObservation,
    NotInLatestSnapshot {
        id: ElementId,
        snapshot_id: String,
    },
    FutureObservation {
        snapshot_id: String,
        seen_at_ms: u64,
        now_ms: u64,
    },
    StaleObservation {
        snapshot_id: String,
        age_ms: u64,
        max_age_ms: u64,
    },
}

impl fmt::Display for ResolveError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NoObservation => write!(f, "no observation has been applied"),
            Self::NotInLatestSnapshot { id, snapshot_id } => write!(
                f,
                "element {}:{}:{}#{} is not in snapshot {snapshot_id}",
                id.window, id.role, id.label, id.occurrence
            ),
            Self::FutureObservation {
                snapshot_id,
                seen_at_ms,
                now_ms,
            } => write!(
                f,
                "snapshot {snapshot_id} was seen at {seen_at_ms} ms, after now {now_ms} ms"
            ),
            Self::StaleObservation {
                snapshot_id,
                age_ms,
                max_age_ms,
            } => write!(
                f,
                "snapshot {snapshot_id} is {age_ms} ms old, over {max_age_ms} ms"
            ),
        }
    }
}

impl std::error::Error for ResolveError {}

#[derive(Clone, Debug)]
pub struct ElementTable {
    max_age_ms: u64,
    targets: BTreeMap<ElementId, Target>,
    latest_snapshot: Option<String>,
    latest_captured_at_ms: Option<u64>,
}

impl ElementTable {
    pub fn new(max_age_ms: u64) -> Self {
        Self {
            max_age_ms,
            targets: BTreeMap::new(),
            latest_snapshot: None,
            latest_captured_at_ms: None,
        }
    }

    /// Replace the live target set with one observation.
    ///
    /// Entries absent from the new snapshot disappear, so a changed label or
    /// vanished control cannot resolve to an old rectangle.
    pub fn apply(&mut self, snapshot: &Snapshot) -> Result<(), ApplyError> {
        if snapshot.id.is_empty() {
            return Err(ApplyError::EmptySnapshotId);
        }
        if let Some(latest_ms) = self.latest_captured_at_ms {
            if snapshot.captured_at_ms < latest_ms {
                return Err(ApplyError::OutOfOrderSnapshot {
                    got_ms: snapshot.captured_at_ms,
                    latest_ms,
                });
            }
        }

        let mut ordered = snapshot.elements.clone();
        ordered.sort_by(|a, b| {
            (&a.window, &a.role, &a.label, a.bounds).cmp(&(&b.window, &b.role, &b.label, b.bounds))
        });

        let mut counts: HashMap<(String, String, String), u32> = HashMap::new();
        let mut targets = BTreeMap::new();
        for element in ordered {
            let base = (element.window, element.role, element.label);
            let occurrence = counts.entry(base.clone()).or_insert(0);
            let id = ElementId {
                role: base.1,
                label: base.2,
                window: base.0,
                occurrence: *occurrence,
            };
            *occurrence += 1;
            targets.insert(
                id,
                Target {
                    snapshot_id: snapshot.id.clone(),
                    bounds: element.bounds,
                    seen_at_ms: snapshot.captured_at_ms,
                },
            );
        }

        self.targets = targets;
        self.latest_snapshot = Some(snapshot.id.clone());
        self.latest_captured_at_ms = Some(snapshot.captured_at_ms);
        Ok(())
    }

    pub fn resolve(&self, id: &ElementId, now_ms: u64) -> Result<Target, ResolveError> {
        let snapshot_id = match &self.latest_snapshot {
            Some(snapshot_id) => snapshot_id,
            None => return Err(ResolveError::NoObservation),
        };
        let target = self
            .targets
            .get(id)
            .ok_or_else(|| ResolveError::NotInLatestSnapshot {
                id: id.clone(),
                snapshot_id: snapshot_id.clone(),
            })?;
        if now_ms < target.seen_at_ms {
            return Err(ResolveError::FutureObservation {
                snapshot_id: target.snapshot_id.clone(),
                seen_at_ms: target.seen_at_ms,
                now_ms,
            });
        }
        let age_ms = now_ms - target.seen_at_ms;
        if age_ms > self.max_age_ms {
            return Err(ResolveError::StaleObservation {
                snapshot_id: target.snapshot_id.clone(),
                age_ms,
                max_age_ms: self.max_age_ms,
            });
        }
        Ok(target.clone())
    }

    pub fn latest_snapshot(&self) -> Option<&str> {
        self.latest_snapshot.as_deref()
    }

    pub fn max_age_ms(&self) -> u64 {
        self.max_age_ms
    }

    pub fn len(&self) -> usize {
        self.targets.len()
    }

    pub fn is_empty(&self) -> bool {
        self.targets.is_empty()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn element(role: &str, label: &str, window: &str, x: i32, y: i32) -> Element {
        Element {
            role: role.into(),
            label: label.into(),
            window: window.into(),
            bounds: Bounds {
                x,
                y,
                width: 80,
                height: 30,
            },
        }
    }

    fn snapshot(id: &str, at: u64, elements: Vec<Element>) -> Snapshot {
        Snapshot {
            id: id.into(),
            captured_at_ms: at,
            elements,
        }
    }

    #[test]
    fn duplicate_labels_get_distinct_targets() {
        let mut table = ElementTable::new(1_000);
        table
            .apply(&snapshot(
                "obs-1",
                100,
                vec![
                    element("button", "More", "mail", 10, 40),
                    element("button", "More", "mail", 10, 10),
                ],
            ))
            .unwrap();

        let top = ElementId {
            role: "button".into(),
            label: "More".into(),
            window: "mail".into(),
            occurrence: 0,
        };
        let bottom = ElementId {
            occurrence: 1,
            ..top.clone()
        };
        assert_eq!(table.resolve(&top, 200).unwrap().bounds.y, 10);
        assert_eq!(table.resolve(&bottom, 200).unwrap().bounds.y, 40);
    }

    #[test]
    fn stale_boundary_is_inclusive() {
        let mut table = ElementTable::new(1_000);
        table
            .apply(&snapshot(
                "obs-1",
                100,
                vec![element("button", "Save", "editor", 0, 0)],
            ))
            .unwrap();
        let id = ElementId {
            role: "button".into(),
            label: "Save".into(),
            window: "editor".into(),
            occurrence: 0,
        };
        assert!(table.resolve(&id, 1_100).is_ok());
        assert_eq!(
            table.resolve(&id, 1_101),
            Err(ResolveError::StaleObservation {
                snapshot_id: "obs-1".into(),
                age_ms: 1_001,
                max_age_ms: 1_000,
            })
        );
    }

    #[test]
    fn rejects_empty_and_older_snapshots_without_losing_state() {
        let mut table = ElementTable::new(1_000);
        assert_eq!(
            table.apply(&snapshot("", 100, vec![])),
            Err(ApplyError::EmptySnapshotId)
        );
        table
            .apply(&snapshot(
                "obs-2",
                200,
                vec![element("button", "Save", "editor", 0, 0)],
            ))
            .unwrap();
        assert_eq!(
            table.apply(&snapshot("obs-1", 100, vec![])),
            Err(ApplyError::OutOfOrderSnapshot {
                got_ms: 100,
                latest_ms: 200
            })
        );
        assert_eq!(table.latest_snapshot(), Some("obs-2"));
        assert_eq!(table.len(), 1);
    }

    #[test]
    fn resolve_before_any_observation_or_after_clock_regression_is_refused() {
        let id = ElementId {
            role: "button".into(),
            label: "Save".into(),
            window: "editor".into(),
            occurrence: 0,
        };
        let mut table = ElementTable::new(1_000);
        assert_eq!(table.resolve(&id, 100), Err(ResolveError::NoObservation));
        table
            .apply(&snapshot(
                "obs-1",
                200,
                vec![element("button", "Save", "editor", 0, 0)],
            ))
            .unwrap();
        assert_eq!(
            table.resolve(&id, 199),
            Err(ResolveError::FutureObservation {
                snapshot_id: "obs-1".into(),
                seen_at_ms: 200,
                now_ms: 199,
            })
        );
    }
}
