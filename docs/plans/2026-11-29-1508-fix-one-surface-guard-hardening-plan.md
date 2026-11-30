---
title: One-Surface Guard Hardening - Plan
type: fix
date: 2026-11-29
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
status: "completed (U1-U3 merged in #444; U3 needed no product QML change)"
---

# One-Surface Guard Hardening - Plan

## Goal Capsule

- **Objective:** a contributor who reintroduces the old metrics font/spacing blocks in any QML/JS file, or ships a text field with no focus indicator, gets a failing test instead of a green suite.
- **Means:** widen the static metrics guard (KTD1, KTD2) and mask the text cursor out of the focus-visible pixel diff (KTD3), each proven by a planted-violation test (KTD4).
- **Authority:** this plan; the one-surface plan `docs/plans/2026-11-23-0145-feat-wisp-one-surface-plan.md` owns the rules being guarded (U4 one scale, U7 construction rules).
- **Stop conditions:** stop if masking the cursor makes a real surface fail and the only fix is a visual redesign beyond adding a focus ring from existing tokens.
- **Execution profile:** tests-only change unless the stricter check proves a real field lacks a ring; then add the ring with `M.scale.focusRing` and refresh snapshot goldens.

## Product Contract

### Summary

Two guards from the one-surface work can pass while the rule they guard is broken. Tighten both and keep a planted-violation test for each in the suite.

### Problem Frame

`tests/test_components.py::test_old_type_and_spacing_blocks_stay_gone` only matches dot access (`M.font`) and only walks `shell-plugin/` and `shells/`, so `M["font"]` or a read in `tests/` or `scripts/` QML/JS slips through. `tests/qml/lib/tst_accessible.qml` counts any pixel change on focus as a visible focus indicator, and a focused text input draws a cursor, so a text field with no ring passes.

### Requirements

Static metrics guard
- R1. The guard flags bracket reads of the removed blocks through the metrics alias, with either quote style and optional inner whitespace (`M["font"]`, `M['spacing']`, `M[ "font" ]`).
- R2. The guard scans QML and JS under `tests/` and `scripts/` as well as `shell-plugin/` and `shells/`.
- R7. The metrics.js definition check flags `var`, `let`, `const` and `function` declarations of `font` or `spacing`.
- R3. A test feeds the guard planted violations (dot and bracket, single and double quote) and a clean file, and asserts it reports exactly the violations.

Focus-visible check
- R4. For a control whose focused item draws a text cursor, the cursor's pixels do not count as a focus change.
- R5. A fixture test shows a ring-less text field fails the focus audit and the same field with a ring passes.
- R6. Every real text field in the Panel and settings window still passes, with a ring added where it is missing.

### Scope Boundaries

- Not changing the scan's control discovery (`tests/qml/harness/A11yScan.qml`) or naming rules.
- Not adding new guarded identifiers beyond `font` and `spacing`.
- Considered and not built: masking selection highlight or placeholder changes. No current field changes those on focus alone; revisit if a field does.

## Planning Contract

### Key Technical Decisions

- KTD1. Bracket access is matched with a regex on the alias, `<alias>\[\s*["'](font|spacing)["']\s*\]`, on both the comment-stripped and raw text, same as the existing dot check. (session-settled: user-directed — chosen over dot-access only: the current guard misses bracket reads)
- KTD2. Scan roots become `shell-plugin/`, `shells/`, `tests/`, `scripts/`. (session-settled: user-directed — chosen over plugin+shells only: test and script QML/JS can also read the old blocks) The per-file check moves into a module-level helper that takes file paths and returns violations, so the planted-violation test calls the same code the real guard runs.
- KTD3. The cursor is excluded by masking, not by toggling `cursorVisible`. After focus, take the window's active focus item; if it has a `cursorRectangle`, map that rect to the scene, inflate it by 2 px for antialiasing, and skip those pixels in `changed()`. Masking does not depend on Qt's cursor blink or on writing a property the control binds; it also covers a wrapper control whose inner input holds focus. (session-settled: user-directed — chosen over counting any pixel change: a ring-less field passes today)
- KTD4. Planted violations live as fixtures inside the existing tests (temp files for the Python guard, fixture items in `tst_accessible.qml`), so the proof runs in CI every time. (session-settled: user-directed — chosen over an untested guard: a blind guard cannot pass)

- KTD5. For an editable control, the diff region is the inflated rect of its nearest ancestor that draws a border (`border.width > 0`), falling back to the control's own rect. A border change on that frame counts as a focus indicator. `RunCard.qml`'s answer field insets its input by `M.scale.space.sm` (8 px) inside its bordered frame, past the 3 px padding, so the current region misses its accent border and it passes today only through the cursor.
- KTD6. `tests/qml/lib/tst_metrics.qml` deliberately asserts the removed blocks are absent (`compare(M.font, undefined)`). Rewrite those two checks as `"font" in M` / `"spacing" in M` being false, so the widened guard needs no allowlist and still flags every real read.

## Implementation Units

### U1. Widen the static metrics guard

**Goal:** R1, R2, R3.
**Requirements:** R1, R2, R3, R7; KTD1, KTD2, KTD4, KTD6.
**Dependencies:** none.
**Files:** `tests/test_components.py`, `tests/qml/lib/tst_metrics.qml`.
**Approach:**
1. Extract the per-file alias lookup and read check into a helper returning `(path, alias, form)` violations.
2. Add the bracket pattern (KTD1, with a leading word boundary like the dot check) beside the dot pattern.
3. Extend the walked roots (KTD2); keep the file-count and alias-seen floors, raised to the new totals.
4. Rewrite the two absence assertions in `tst_metrics.qml` (KTD6).
5. Widen the metrics.js definition check (R7) and run it through a helper the planted test can call.
**Patterns to follow:** the existing `code()` plus raw-text double search in the same test.
**Test scenarios:**
- Planted file importing metrics.js `as M` with `M["font"]` is reported.
- Planted file with `Metrics['spacing']` under alias `Metrics` is reported.
- Planted file with `M[ "font" ]` (inner spaces) is reported.
- Planted file with `M.font` still reported (no regression).
- Planted file aliasing metrics.js as `M` with `XM["font"]` is not reported.
- Planted metrics.js text with `const spacing = {}`, `let font = 1` or `function font() {}` is reported by the definition check; the real metrics.js is not.
- Planted file reading `M.fontSize(...)` and `M["fontSize"]` is not reported.
- A file that never imports metrics.js but has `x["font"]` is not reported.
- The real scan over all four roots reports nothing and walks more files than before.
**Verification:** the new test fails if the bracket pattern or the extra roots are removed.

### U2. Mask the text cursor in the focus audit

**Goal:** R4, R5.
**Requirements:** R4, R5; KTD3, KTD4, KTD5.
**Dependencies:** none.
**Files:** `tests/qml/lib/tst_accessible.qml`.
**Approach:**
1. In `audit()`, after focus, read the active focus item and compute the masked cursor rect when it has `cursorRectangle`.
2. Pass the mask to `changed()`, which skips pixels inside it, and use the KTD5 region for editable controls.
3. Add fixture text fields: one plain `TextInput` with a name and no ring, and one inset by `M.scale.space.sm` inside a frame whose border changes on focus (the RunCard geometry).
**Test scenarios:**
- Ring-less fixture field: audit reports "no visible focus".
- Ringed fixture field: audit reports nothing.
- Mask disabled (the old behavior): with `cursorVisible` asserted true and a non-empty `cursorRectangle` first, `changed()` without the mask returns true for the ring-less field, so the test documents why the mask exists without depending on blink timing.
**Verification:** removing the mask makes the ring-less fixture test fail.

### U3. Bring real text fields up to the stricter check

**Goal:** R6.
**Requirements:** R6.
**Dependencies:** U2.
**Files:** any of `shell-plugin/components/RateNote.qml`, `RunCard.qml`, `Composer.qml`, `InputControl.qml`, `SearchControl.qml`, `AgentsView.qml`, `MemoryView.qml` the stricter audit flags; matching goldens under the snapshot store.
**Approach:** run the QML accessibility suite after U2. A field whose frame border already changes on focus passes under KTD5 and needs no change. For each field still flagged, add a ring using `M.scale.focusRing` and the accent token, matching `SearchControl.qml`. If none are flagged, this unit makes no change.
**Test expectation:** covered by the existing `test_panel_*` and `test_settings_*` audits in `tst_accessible.qml`.
**Verification:** all accessibility tests pass; any changed surface has refreshed goldens checked in light and dark.

## Verification Contract

- Unit: `python3 -m unittest discover -s tests` (test_replay and test_scenarios may fail locally when the desktop is in use; that is known).
- QML: the `qml` job in `.github/workflows/test.yml`, with `/usr/lib/qt6/bin/qmltestrunner`.
- Snapshots, only if U3 changes a surface: `scripts/ui/snap.py update` then `check`, reviewed in light and dark.
- Never launch quickshell against the live session.

## Definition of Done

- R1-R6 hold, and each new guard has a planted-violation test that fails when the guard is weakened.
- Unit and QML suites pass as CI runs them.
- No abandoned experiment code left in the diff.
