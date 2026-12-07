---
title: Marketplace Security Blockers - Plan
type: fix
date: 2026-12-06
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Marketplace Security Blockers - Plan

## Goal Capsule

- **Objective:** A model reply can no longer freeze or exhaust the Quickshell overlay with oversized drawing geometry, and a spoken answer can no longer approve a prompt the user never heard, so the Omarchy marketplace listing can be resubmitted.
- **Means:** bound geometry at every layer it crosses (KTD1, KTD2, KTD3) and bind a busy-turn voice answer to the prompt that was live when recording started (KTD4).
- **Authority:** the two reviewer findings in the marketplace submission thread, then this plan's R-IDs, then KTDs.
- **Execution profile:** two independent tracks (geometry U1-U3, voice answer U4); each unit lands with its tests.
- **Stop conditions:** a bound that would break existing drawing or beacon tests for on-screen input; a change to the broker or `choice` command contract beyond what U4 names.
- **Finishing:** the implementing agent opens the PR; the owner resubmits the listing.

---

## Product Contract

### Summary

Clamp or reject every model-supplied drawing and point value (coordinate, size, radius, count) in the daemon, and independently clamp geometry and cap generated dash segments and canvas size in the shell plugin. Capture the pending prompt's ID and options when a busy-turn voice capture starts, and discard the spoken answer when that prompt has ended or been replaced.

### Problem Frame

Two reviewer findings block the listing. First, a short tag such as `[HL:0,0,1000000000000,1]` passes `wisp/points.py` (only positivity is checked), is published by `wisp/stage_speak.py`, accepted by `shell-plugin/lib/cursor.js` `drawings()`, and expanded by `shell-plugin/lib/ink.js` `dashed()` into one dash per 22 px of perimeter before any clipping, so one reply can drive billions of iterations and a screen-sized-or-larger Canvas in the Quickshell process. A `[POINTS:[...]]` JSON list can also carry `1e400` (parsed as infinity), which `int()` turns into an uncaught `OverflowError`. Second, a press during a busy turn stores only `mini="choice"` (`wispd`, the busy-turn interjection branch of the listen handler); `_voice_answer` later reads whichever prompt is pending after transcription and submits the earlier speech against it, so a "yes" meant for an expired `ask_user` can approve a T2 confirmation that replaced it.

### Requirements

**Geometry bounds**

- R1. The daemon drops a drawing or point tag whose field is non-finite or exceeds a fixed screenshot-pixel maximum, and never raises on such input.
- R2. Published logical drawings and points stay within the monitor layout's logical bounds plus a small margin (fixed maxima when the layout is unreadable), and ring radius and highlight width/height never exceed the layout extent.
- R3. A turn never publishes more than `MAX_DRAWINGS` drawings or `MAX_POINTS` points, including across streamed sentences.
- R4. The shell plugin independently clamps drawing geometry to fixed maxima, caps dash segments generated per mark, and caps each mark's canvas size, so a hostile `state.drawings` cannot stall the overlay even if the daemon is bypassed.
- R5. On-screen drawings and points render unchanged.

**Voice answer binding**

- R6. A busy-turn voice capture binds to the prompt ID and options pending when recording started.
- R7. When that prompt has ended, or a different prompt (or the same ID with different options) is pending at release, the spoken answer is discarded: no `offer`, no action row, and the replacement prompt waits for an explicit user action.
- R8. A spoken stop still interrupts the running turn after a discarded answer.

### Key Decisions

- **Clamp at both the daemon and the plugin.** The reviewer asked for the plugin to cap segments and canvas independently; the daemon bound alone would leave the overlay exposed to any other writer of the state file. Governs R2, R4.

### Scope Boundaries

- Not built: a user-facing notice when a stale spoken answer is dropped. The card stays up and the user answers it by click or a fresh press; a notice adds UI with no safety value. Evidence of user confusion in testing would change this.
- Not built: clamping teaching-step radii in `wisp/step_kinds.py`; those marks pass through `Cursor.drawings()` and are covered by R4.
- Out of scope: the other findings in the thread, already fixed in #250-#255, and the agent-policy unittest-runner finding, which is a separate change.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Reject at parse, clamp after mapping.** `_parse_drawing` and the point paths reject any value whose magnitude exceeds a fixed screenshot-pixel cap (65536) or is non-finite, so absurd tags are dropped like other malformed tags. `drawings_to_logical` and the point mappers then clamp anchors into the logical bbox plus margin and cap sizes at the bbox extent; with no monitors, a fixed logical cap (16384) applies. (session-settled: user-directed — chosen over relying only on the existing 16-mark cap: the cap does not bound per-mark geometry.) Governs R1, R2.
- KTD2. **stage_speak enforces counts at the publish choke point.** `_split`/`_fire` in the answer route and `_speak_result` truncate accumulated `pts`/`drws` to `MAX_POINTS`/`MAX_DRAWINGS` and route marks through the clamped mappers, so streamed sentences cannot grow the list past the cap. (session-settled: user-directed — chosen over relying only on the existing 16-mark cap: the cap does not bound per-mark geometry.) Governs R3.
- KTD3. **Plugin bounds are fixed safety ceilings, not a per-screen clip.** `state.drawings` carries compositor-global logical coordinates that DrawLayer draws untranslated into a window on one monitor, so clipping to the layer's own size would pin other-monitor marks to its edge. `Cursor.drawings` therefore clamps coordinates to a fixed range (±32768) and sizes against an exported canvas cap of 4096 px per side: ring/dring/handle `r` at most half the cap minus the stroke padding DrawLayer adds, hl/region `w`/`h` at most the cap minus that padding, so the cap never truncates a mark Cursor lets through. `Ink.dashed` caps dashes per mark (a few hundred) by lengthening the dash period when a path is longer than the cap allows. DrawLayer caps each Canvas width and height at the exported cap. Governs R4, R5.
- KTD4. **Snapshot the prompt on the recorder, verify at release, offer with the snapshot ID.** When the busy-turn branch starts a `choice` mini capture, it stores `broker.pending()` (ID and options) on the recorder record so it lives and dies with that capture. `_voice_answer` receives it, re-reads `broker.pending()` after transcription, and discards unless ID and options match. It maps speech onto the snapshot options and calls `offer` with the snapshot ID, so `PromptBroker.offer`'s existing `stale_prompt` check closes the window between that comparison and the offer. A capture that started with no pending prompt stays `stop`. (session-settled: user-directed — chosen over mapping the speech to whatever prompt is pending after transcription: that is the reported authorization bug.) Governs R6, R7, R8.

### Assumptions

- Prompt IDs are fresh per prompt (`cancel.new_prompt_id()`, used by `confirm.park_prompt` and `agent_ask`), so an ID match identifies the same card; the options comparison is a second guard.
- `state.drawings` reaches DrawLayer untranslated (WispService copies it from the state file), so the plugin cannot know the layout bbox; the daemon's layout clamp (KTD1) is the screen-bounds layer and the plugin's fixed ceilings are the backstop.

---

## Implementation Units

### U1. Daemon geometry bounds in points.py

- **Goal:** reject non-finite and absurd tag values and clamp mapped geometry to the monitor layout.
- **Requirements:** R1, R2, R5; KTD1.
- **Dependencies:** none.
- **Files:** `wisp/points.py`, `tests/test_points.py`.
- **Approach:**
  1. Add module constants for the screenshot-pixel cap, the no-layout logical cap and the on-screen margin.
  2. In `_parse_drawing` and `_add`, reject values outside the cap; in `_add`, reject non-finite floats and catch `OverflowError` and `RecursionError` alongside the existing exceptions in the `[POINTS:...]` path.
  3. Add one helper that clamps a logical point into the layout bbox plus margin (fixed cap when there are no monitors) and apply it in `to_logical`, `canvas_to_logical` and `drawings_to_logical`.
  4. In `drawings_to_logical`, cap ring `r` and HL `w`/`h` at the bbox extent and clip an HL rect to the bbox, dropping one that ends up empty.
- **Patterns to follow:** `_scale_of`'s finite-positive guard; `logical_bbox` for the layout extent.
- **Test scenarios:**
  - `[HL:0,0,1000000000000,1]` yields no drawing mark and the tag is stripped from the text.
  - `[RING:10,10,99999999]` and `[ARROW:0,0,-99999999,5]` are dropped.
  - `[POINTS:[{"x":1e400,"y":5}]]` and a NaN-producing value yield no point and raise nothing.
  - `[POINTS:` followed by 100000 `[` and then `]]` yields no point, raises nothing, and the tag is stripped.
  - On a 1920x1080 scale-1 layout, an HL at (1800,1000) sized 500x500 maps to a rect clipped to the screen edge.
  - A ring with r larger than the layout maps to r equal to the layout's larger extent.
  - An arrow endpoint far outside the layout is clamped to within the margin.
  - With no monitors, a large in-cap value is clamped to the fixed logical cap.
  - Existing on-screen ring/arrow/HL and point cases return identical values.
- **Verification:** the new and existing `test_points` cases pass.

### U2. Per-turn count caps in stage_speak.py

- **Goal:** a turn's published lists never exceed the per-turn caps, and every published mark goes through the U1 mappers.
- **Requirements:** R2, R3; KTD2.
- **Dependencies:** U1.
- **Files:** `wisp/stage_speak.py`, `tests/test_stage_speak.py`.
- **Approach:** in the answer route's `_fire`, extend `pts`/`drws` only up to `MAX_POINTS`/`MAX_DRAWINGS`; apply the same caps to the non-voice `all_pts`/`all_drws` and to `_speak_result`'s points.
- **Patterns to follow:** the existing `_publish_points` and sentence-fire tests in `tests/test_stage_speak.py`.
- **Test scenarios:**
  - A streamed reply whose sentences together carry more than 16 drawing tags publishes at most 16 drawings.
  - A reply carrying an oversized HL publishes a clipped rect in the `speaking` transition, with voice on and with voice off.
  - `_speak_result` with more than `MAX_POINTS` point tags publishes at most `MAX_POINTS` points.
- **Verification:** `test_stage_speak` passes, including the existing sentence-growth tests.

### U3. Plugin geometry clamp, dash cap and canvas cap

- **Goal:** the overlay stays responsive whatever `state.drawings` holds.
- **Requirements:** R4, R5; KTD3.
- **Dependencies:** none (independent of U1-U2).
- **Files:** `shell-plugin/lib/cursor.js`, `shell-plugin/lib/ink.js`, `shell-plugin/components/DrawLayer.qml`, `tests/qml/lib/tst_cursor.qml`, `tests/qml/lib/tst_ink.qml`, `tests/qml/lib/tst_draw_pen.qml`.
- **Approach:**
  1. `Cursor.drawings` clamps coordinates and sizes to the KTD3 ceilings; its signature is unchanged.
  2. `Ink.dashed` measures the polyline first and, when the dash count would exceed the cap, scales `DASH_PX`/`GAP_PX` for that mark so the count stays under it.
  3. Export the canvas cap; DrawLayer caps each Canvas `width`/`height` at it.
- **Patterns to follow:** existing `nums()` finite checks in `drawings()`; the `tst_*` function-per-case style.
- **Test scenarios:**
  - `drawings([{kind:"hl",x:0,y:0,w:1e12,h:1}])` returns a record whose `w` is at most the canvas cap minus padding.
  - A ring with `r: 1e9` and a dring at `x: -1e9` come back with `r` and `x` at their ceilings.
  - A ring at the maximum allowed radius has an `Ink.bounds` box no larger than the canvas cap on either side.
  - A mark on a second monitor at x 2600 (layer 1920 wide) keeps its coordinates.
  - On-screen shapes come back identical to today's output.
  - In DrawLayer, a mark whose stroke bounds exceed the cap (fed through `extra`) gets a Canvas no larger than the cap, and an on-screen mark's Canvas size is unchanged.
  - `Ink.strokesFor` on an HL of 1e12 width (fed directly, bypassing cursor) returns at most the dash cap in strokes.
  - `Ink.strokesFor` on a normal 200x100 HL returns the same strokes as before the change.
- **Verification:** `tst_cursor.qml`, `tst_ink.qml` and the other QML suites pass under `qmltestrunner`; `qmllint` stays clean for DrawLayer.

### U4. Bind busy-turn voice answers to the original prompt

- **Goal:** a spoken answer can only resolve the prompt that was live when its recording started.
- **Requirements:** R6, R7, R8; KTD4.
- **Dependencies:** none.
- **Files:** `wispd`, `tests/test_wispd.py`.
- **Approach:**
  1. In the busy-turn interjection branch, read `broker.pending()` once; when it returns a prompt, set `mini="choice"` and store the snapshot on the recorder record, otherwise use `mini="stop"`.
  2. At release, pass the record's snapshot into `_voice_answer`.
  3. In `_voice_answer`'s choice path, after transcription, compare the live `broker.pending()` with the snapshot. On any mismatch or `None`, emit a `choice_voice_stale` trace event with no transcript text and make no offer or action row. A spoken stop still interrupts; otherwise return `mapped: False` without the "didn't catch that" nudge, since the card on screen is not the one the user answered.
  4. On a match, map speech onto the snapshot options and offer with the snapshot ID.
- **Patterns to follow:** `BargeInTests` setup in `tests/test_wispd.py` (the `press()` helper with a mocked broker and `record_start`); `cancel.PromptBroker` used for real in integration-style cases.
- **Test scenarios:**
  - With a real `PromptBroker` holding prompt A (yes/no), press, then A ends and prompt B (yes/always/no) is parked before release; a transcript of "yes" makes no offer, B is still pending, and no action row is added.
  - Same setup, but A is still pending at release: "yes" offers index 1 with A's ID and A's waiter returns "yes".
  - A ends with nothing replacing it: "yes" makes no offer, speaks nothing, and returns `mapped: False`.
  - A replaced by a free-form `ask_user` prompt: the utterance is not offered as its answer.
  - A replaced by B and the transcript is "stop": the turn is interrupted via the spoken-stop path.
  - A press with no prompt pending starts a `stop` mini capture with no snapshot.
- **Verification:** new `test_wispd` cases pass alongside the existing interjection tests.

---

## Verification Contract

| Gate | Command | Applies to |
|---|---|---|
| Python unit suite (as CI) | `python3 -m unittest discover -s tests` (never `-t .`) | U1, U2, U4 |
| Compile check | `python3 -m py_compile wispd wisp/*.py wisp/tools/*.py tests/*.py` | U1, U2, U4 |
| QML suites (as the `qml` CI job) | from `tests/`: `python -m unittest -v test_ci_tools test_qml_lib test_components test_manage test_wisp_service test_assets_baked` with `/usr/lib/qt6/bin` on PATH | U3 |
| Plugin mirror lint | `python3 scripts/plugin_mirror.py --out build/mirror --version v0.0.0 --lint` | U3 |
| Lessons lint | `npm run lint:lessons` | all |

No live or paid model calls are needed; all scenarios use mocked or in-process brokers and synthetic tag text.

## Definition of Done

- Every R-ID is covered by a passing test named in its unit.
- The gates above pass locally and in CI; the Rust job is untouched.
- DrawLayer snapshot tests still match for on-screen shapes.
- No dead-end or experimental code remains in the diff.
- Committed files carry no hostnames, home paths, names or emails.
