---
title: Wisp Skydive-style control - Plan
type: feat
date: 2026-12-25
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-plan-bootstrap
execution: code
---

# Wisp Skydive-style control - Plan

## Goal Capsule

- **Objective:** an Omarchy user asks for an everyday desktop task and Wisp finishes it, tells the truth about the result, and can be corrected while it works.
- **Means:** extend act loop v3 with mechanisms from TerpPilot, OpenSky and DeskDive (KTD1, KTD2).
- **Authority:** this plan; then `AGENTS.md`; then `docs/IPC_CONTRACT.md`; then the click contract in `docs/ACCURACY.md`; then `docs/plans/2026-12-15-2300-feat-wisp-freefall-uplift-plan.md` for v3 internals.
- **Stop conditions:**
  - A hard stop, a name-floor ask or a click-contract refusal runs without asking.
  - Adapted source lands without its license notice (KTD7).
  - v2 beats v3 by the R7 margin. An inconclusive result is not a stop: `engine` stays `v2`, and the next comparison follows U6's rerun rules.
  - Fewer than 40% of the first 20 owner-labelled turns on the chosen engine are right first time. Stop and re-plan.
- **Execution profile:** one PR per unit, in phase order. Phase 1 comes before the v1.0 tag. Phase 2 opens only through the gate in Definition of Done.
- **Tail ownership:** the owner runs live gauntlets, labels turns and approves the default flip.

---

## Product Contract

### Summary

Wisp's main goal becomes Skydive-style control on Omarchy: do the task, prove it, then be fast and steerable. Phase 1 finds out why tasks fail, makes v3 reliable and measures it against v2. Phase 2 shortens the wait. Phase 3 adds pause, resume and mid-task correction. Connectors, home and the macOS build move behind these phases.

### Problem Frame

Wisp does not finish enough tasks. The last owner tally was 9 of 35 turns right first time (26%), and it predates many fixes (`ROADMAP.md`, Unit 0.5). The v1 gate needs at least 60% over at least 50 turns. The v3 loop from the Freefall uplift is merged, but `wisp/config.py` still defaults to `v2`, and nothing compares the two.

Nobody has measured which failure dominates. The November gauntlet notes mix refused clicks, blocked tools, harness faults and false claims (`docs/research/2026-11-02-gauntlet-reruns.md`). Proof fixes false claims. It does not fix a refused click.

Skydive has no Linux client. OpenSky is the closest open rival on Hyprland, and its own Linux guide says it cannot reliably detect when the user starts typing.

### Key Decisions

- **Skydive-style control is the main goal.** (session-settled: user-approved — chosen over the area order in `ROADMAP.md`: the owner judged that Wisp neither gets things done nor helps well enough today.) Governs R1, R12.
- **Reliability before speed, speed before steering.** Correcting a loop that fails its first try adds little. Governs R1, R8, R10.

### Requirements

R1 to R5 bind v3. v2 is the control arm and changes only under KTD9. While v2 is the default, Phase 1 stays open.

**Reliable**

- R1. Wisp reports a task as done only when a named check holds now and did not hold when the task began.
- R2. When the work ran but no check can prove it, Wisp says that it could not confirm the result.
- R3. When the requested state already held and Wisp did nothing, Wisp says so.
- R4. Wisp never sends a coordinate click that was planned before the latest screen-changing action.
- R5. Wisp stops after three consecutive actions that change neither the target area, the focus nor the window title, even when the actions differ.
- R6. The gauntlet compares v2 and v3 on the same cases, models and repeat count, and reports false "done" claims for each.
- R7. v3 becomes the default only when, over at least 5 interleaved repeats of every held-out case, its mean pass rate is at least 10 points above v2's, it wins at least 4 more cases than it loses, and its false-done rate is not higher. The result must also hold when runs that include a `would_refuse` click count as failures.
- R14. v3 does not become the default while it reports "unproven" on more than one in four of the held-out runs that passed their case check. This applies on top of R7. The report also gives the rate per app. Any v3 false "done" in a terminal case also blocks the default.

**Fast**

- R8. A complete short command runs before the normal end-of-speech wait, and later words cancel it if it has not been sent.
- R9. Wisp skips a new full screenshot when the screen, focus and title have not changed since the last one it sent.

**Steerable**

- R10. Real mouse or keyboard input pauses a running task, and only an explicit user action resumes it.
- R11. Speech during a running task can stop it, correct it or replace it, and a correction keeps the original goal.
- R12. One Esc press stops a running or paused task from any app.

**Safety**

- R13. Hard stops, confirmations, redaction and private mode behave the same in every new path.

### Acceptance Examples

- AE1. **Covers R1.** The goal is "add Ada to the list". "Ada" was already visible at the start. The check `shows "Ada"` alone is refused.
- AE2. **Covers R2.** Wisp presses Save and the window shows no sign of it. Wisp repeats the same ending. The result is "unproven", not "done".
- AE3. **Covers R4.** One reply contains a scroll and then a coordinate click. The scroll runs and the click is skipped.
- AE4. **Covers R10.** The user moves the mouse mid-task. Held keys are released and input stops. The task waits, and no timer resumes it.
- AE5. **Covers R11.** During "open the second result" the user says "no, the third one". The running task continues with that correction.
- AE7. **Covers R1.** Wisp types a command and never presses Enter. The typed text is on screen, but it does not prove that the command ran.
- AE6. **Covers R8.** The user says "scroll down" and then, before dispatch, "to the comments". Only the full request runs.

### Scope Boundaries

**Deferred for later**

- Continuous live video and always-on realtime voice. They raise cost and send more of the screen out.
- An MCP server that lets other agents drive the desktop.
- Connectors, home and the macOS build, until Phase 3 lands.
- Pointer speed, custom instructions and the assistant-class privacy docs (rest of roadmap Units 1b.3 and 1b.4).
- Removing the v2 loop. Cut it after v3 has been the default for one release and nothing has needed the fallback.

**Outside this plan**

- New walkthrough or lesson features.
- DeskDive input backends. Its Hyprland module is read-only metadata.
- Running OpenSky, TerpPilot or DeskDive as a sidecar.

---

## Planning Contract

### What Wisp takes from each project

Read at TerpPilot `bab9fb3`, OpenSky `1740d9e` and DeskDive `6a9a532`.

| Source | Mechanism | Where it lives | Wisp today | Unit |
|---|---|---|---|---|
| TerpPilot, Apache-2.0 | Proof before done, with a before-state comparison | `src/pilot.py:525` (`holds`), `src/pilot.py:2300-2360` | Refuses done after a no-change step, but takes the model's word for the rest | U3 |
| TerpPilot, Apache-2.0 | Short command runs early | `mac/Sources/TerpPilot/Assistant.swift:285-325` | `wisp/instant.py` matches only after speech ends | U7 |
| TerpPilot, Apache-2.0 | Benchmark that scores the window, never the claim | TerpPilot `docs/BENCHMARK.md` | The gauntlet has cases and arms, but no engine arm | U1 |
| OpenSky, MIT | A click after any change needs a fresh view | `app/controls/guard.js:57` (`upToNextLook`) | v3 marks a click or detected change as stale, not a scroll or typing | U4 |
| OpenSky, MIT | Only recognized words interrupt, not noise | `PRODUCT.md` VOICE-13 | Barge-in interrupts the turn | U10 |
| OpenSky, MIT | A result is judged near the action | `PRODUCT.md` ACT-15 | One score for the whole frame | U5 |
| DeskDive, MIT or Apache-2.0 | Changed-region signature | `src/frame.rs:135-300` | `wisp/settle.py` averages a 5% scale capture | U5 |
| DeskDive, MIT or Apache-2.0 | Pause after three ineffective actions | `src/control/gate.rs:15-89` | `wisp/actloop/repeat.py` needs identical commands | U5 |
| DeskDive, MIT or Apache-2.0 | Physical device test by kernel path | `src/desktop/wayland/physical.rs:27` | `wisp/realinput.py` matches device names | U9 |

### Key Technical Decisions

- KTD1. **Extend v3; do not add a fourth loop or merge a foreign one.** v3 already has streaming commands, re-verified elements, replan watch and stale-pointer checks. v2 is the control arm; KTD9 is the only change allowed to it.
- KTD2. **Checks are part of the `done` command.** The model names one to three checks with `done`. Code evaluates them against the first observed state and a fresh read. The kinds are `shows`, `gone`, `value`, `selected`, `off` and `changed`. Text that Wisp typed cannot satisfy `shows` or `value` until a later submit or activate action changes the screen. `selected` alone cannot prove a goal that opens, runs, loads or goes somewhere.
- KTD3. **Each kind has one source.** `shows` and `gone` read the window text from `wisp/window_text.py`, because `wisp/elements.py` lists only actionable roles. `value` and `selected` find the element again by role, name and path, because row numbers change on every read. `changed` means the target area of the last action, from U5. A pixel change alone proves only a goal about the view itself, such as scroll, expand or zoom. It never proves send, save, submit, delete or any other outcome. When nothing ran, a check must also name something from the goal. Code cannot judge every irrelevant `shows` check: U1's false-done count measures what is left, and R7 blocks the default if it rises.
- KTD4. **A partial read cannot prove `gone`.** This covers a read that hit its time limit or its size limit.
- KTD5. **Takeover is a pause state inside the loop, not a cancel.** Pausing releases held input, bumps the send generation and voids pending approvals. Resuming takes a fresh observation before any command.
- KTD6. **Correction words are matched by code, not a model.** Stop words win, then correction words, then replacement. This follows the roadmap's rule against a decision model on routing.
- KTD7. **Reuse code directly wherever it fits, with credit.** (session-settled: user-directed — chosen over the ideas-only rule in the December 18 research note: the owner allows anything to be reused, pulled in or cut out for Wisp.) Prefer a direct port over a rewrite when the source is Python or is self-contained. Each adapted file names its source and commit. `THIRD_PARTY_NOTICES.md` carries the license text, and Apache-2.0 files state that they were changed. Prompt text may be adapted under the same rule.
- KTD8. **No new Python dependency.** The signature works on the raw `grim` output that `wisp/settle.py` already parses.
- KTD9. **v2 gets the same coordinate fix as v3.** (session-settled: user-approved — chosen over leaving v2 frozen: v2 is what people use today, and v3 could otherwise win only because it alone got the fix.) Gemini, Gemma and Qwen3-VL point on a 0 to 1000 scale. #494 fixed this in v3. v2 gets the same conversion and no other change.
- KTD10. **The isolated session matches the real desktop's accessibility setting.** The owner's desktop reports accessibility as enabled, and Chromium appears in its accessibility tree. In the isolated session Chromium exposed nothing, so v3 had nothing to check. Turn the setting on in the private session. A live check on 2026-12-25 then showed that the setting alone is not enough: Chromium 159 lists its window but no page elements unless it starts with `--force-renderer-accessibility`, and the owner's Chromium does not have that flag. The owner chose on 2026-12-26 to let Wisp's setup add it (U18).
- KTD11. **Reading a terminal with OCR was built and rejected.** `foot` is absent from the accessibility tree on the owner's real desktop too, so U16 tried OCR (reading text from a picture). It is not merged, for two reasons:
  - Review proved false "done" results: an install that was still running, a crash, a rejected `git push`, an error in another language, and an error that had scrolled away. Success cannot be judged from the words on screen, because there is always another wording.
  - On the owner's desktop, bars and notification layers are always mapped over the terminal area, so the overlap rule would refuse every reading.
  - The sound source is the shell, which knows each command's exit status. The owner chose that add-on on 2026-12-26 (KTD12, U16).
- KTD12. **The shell reports success, not the command.** Wisp asks for one report just before it submits a line. The shell answers with that command's exit statuses and a hash of its text. Without a request the shell writes nothing; it only deletes an old answer when the next command starts. The report never holds the command or its output.
- KTD13. **An exit status proves that a command worked, not that it was the right command.** So `ran` proves a task only when the whole request matches one of a fixed list of request forms, and the command is the one that form asks for. A form is a full sentence with slots, such as "delete NAME", "copy NAME to NAME" or "count the lines in NAME". Every word of the request must belong to the form: a leftover word means "unproven". Slots keep their role, so the source and the target cannot be swapped, and a place such as "from the backup folder" can only be part of a path. For any other program, the request must give the command itself ("run git status"), and the command must be exactly that. Commands that only print their own arguments never count. The first version matched words instead of whole requests; review showed that it confirmed `rm -r backup report.txt` for "delete report.txt from the backup folder". The forms are written from what programs do, never from benchmark cases. In a terminal, after v3 submits a line, only `ran` can prove the task: an error message can repeat the very words that `shows` looks for.
- KTD14. **Both setup steps are opt-in and reversible.** One command turns them on, off, or shows their state. Without them v3 works as before and says "unproven". The benchmark runs with both on and records that, so its result holds for a set-up machine only. The default can change only together with an onboarding offer of both steps; that offer is its own unit after the verdict.
### High-Level Technical Design

This is directional guidance, not an implementation specification.

```mermaid
stateDiagram-v2
    [*] --> Observe
    Observe --> Act: commands stream in
    Act --> Observe: screen changed
    Act --> Prove: done with checks
    Act --> Stopped: three ineffective actions
    Observe --> Done: no steps ran and the check already holds
    Prove --> Done: check is new and holds
    Prove --> Observe: check fails, is missing, or was already true after steps ran
    Prove --> Unproven: same ending twice, no proof
    Act --> Paused: real mouse or key input
    Paused --> Observe: user resumes
    Act --> Observe: spoken correction
    Paused --> Stopped: stop, Esc or ten minutes paused
    Act --> Stopped: stop or Esc
```

Directional grammar for the ending:

```text
done shows "Ada" , #13 selected "Added the order."
done gone "Draft" "The draft is deleted."
done "Nothing to check."          -> asks once for a check, then unproven
```

### Assumptions

- The one-in-four limit in R14 is a starting value that this plan proposes. The owner can change it before the full run, not after.
- Phase 1 lands before the v1.0 tag. The owner confirmed this on 2026-12-25.
- The gauntlet's isolated Hyprland session still runs on the owner's machine.
- TerpPilot's published scores are its own tests on one PC. They justify trying the mechanism, not a target for Wisp.

### Sequencing

U12 lands first, because U3 and U5 adapt credited code. U1 and U13 come next. U13's counts then set the order of U2 to U5. Their dependencies still hold: U5 follows U4, and U3 follows U2 and U5. U6 closes Phase 1.

U14, U15 and U16 were added after the first live runs on 2026-12-25. Their dependencies are already merged and their code does not overlap, so they can be built at the same time. U17 was added the same day, after the live check of U15. On 2026-12-26 the owner chose the shell add-on (U16) and the browser flag (U18). U6's full run starts only when U14 to U18 are merged.

---

## Implementation Units

| U-ID | Title | Key files | Depends on |
|---|---|---|---|
| U12 | Roadmap and research update | `ROADMAP.md`, `docs/research/` | none |
| U1 | Engine arms in the gauntlet | `scripts/gauntlet.py`, `wisp/gauntlet.py` | none |
| U13 | Failure census | `docs/research/` | U1 |
| U2 | Selected and checked state on elements | `wisp/elements.py` | none |
| U3 | Proof before done | `wisp/actloop/proof.py`, `wisp/window_text.py` | U2, U5, U12 |
| U4 | Stale clicks after scroll and typing | `wisp/actloop/turn.py` | none |
| U5 | Changed regions and no-progress stop | `wisp/settle.py`, `wisp/actloop/progress.py` | U4, U12 |
| U14 | Click coordinates in v2 | `wisp/act.py`, `wisp/grounding.py` | none |
| U15 | A faithful, steady test session | `scripts/isolated_session.py`, `scripts/gauntlet/remote.sh` | U1 |
| U16 | Proof in terminals from the shell | `wisp/shell_proof.py`, `wisp/actloop/proof.py` | U3, U15 |
| U18 | Page elements in Chromium | `wisp/browser_proof.py`, `scripts/gauntlet/sandbox.py` | U15, U16, U17 |
| U17 | v3 can read text and use its own actions in the benchmark | `wisp/elementtree.py`, `wisp/gauntlet.py` | U2, U3 |
| U6 | v2 against v3, then the default | `wisp/config.py`, `docs/research/` | U1, U3, U4, U5, U14, U15, U16, U17, U18 |
| U7 | Early short commands | `wisp/stt_stream.py`, `wispd` | U6 |
| U8 | Change-triggered screenshots | `wisp/actloop/turn.py`, `wisp/stage_capture.py` | U5, U6 |
| U9 | Takeover pause and resume | `wisp/realinput.py`, `wisp/actloop/turn.py` | U6 |
| U10 | Mid-task correction | `wisp/steer.py`, `wispd` | U9 |
| U11 | Esc stops a paused task | `wisp/keys.py` | U9 |

### Phase 1 - Reliable (before v1.0)

### U12. Roadmap and research update

- **Goal:** make the documents match the new goal.
- **Requirements:** R13
- **Files:** `ROADMAP.md`, `README.md`, `docs/research/2026-12-18-skydive-and-opensky.md`, `docs/research/README.md`
- **Approach:** place Phase 1 inside the v1.0 gate and Phases 2 and 3 directly after it. Move Units 1.1 to 1.3 and Unit 2.1 behind them. Mark Units 1b.1 and 1b.2 as covered by this plan. Keep pointer speed and custom instructions from Unit 1b.3, and all of Unit 1b.4, as deferred rows after Phase 3. Add Phase 1 to the v1.0 gate checklist. Add TerpPilot to the research note, and replace its ideas-only rule with KTD7. Update the matching line in `ROADMAP.md` Phase 1b. Keep the roadmap format that Tallyline syncs.
- **Test expectation:** none -- documentation only.
- **Verification:** docs lint passes, and the roadmap links this plan.

### U1. Engine arms in the gauntlet

- **Goal:** produce comparable v2 and v3 scores.
- **Requirements:** R6
- **Files:** `scripts/gauntlet.py`, `wisp/gauntlet.py`, `docs/dev-tasks/profiles/`, `wisp/tools/system.py`, `tests/test_gauntlet_driver.py`, `tests/test_gauntlet_repeats.py`
- **Approach:** add two profiles that differ only in `[act] engine`. Keep the live click contract: `wisp/tools/system.py` skips the "no element at model-chosen coordinates" refusal in isolated and gauntlet runs, so either remove that exemption for both arms or record `would_refuse` for each click it let through. Record whether the element table was empty. Interleave the arms. Add a false-done column: Wisp claimed success and the case check failed. Record the effective engine in each row.
- **Test scenarios:**
  - Two profiles that differ in engine give two arms with the same case list.
  - A claimed success with a failed case check counts as one false done.
  - An honest failure does not count as a false done.
  - A click that live use would refuse is refused or recorded as `would_refuse`.
  - A case that only one arm ran is listed as not scored.
- **Verification:** a dry run reports both arms and the new column.

### U13. Failure census

- **Goal:** learn which failure costs the most tasks before building the fix.
- **Requirements:** R6
- **Dependencies:** U1
- **Files:** `docs/research/2026-12-act-failure-census.md` (new)
- **Approach:** the owner runs v2 and v3 once per case with the live click contract. Label each failed run, and each failed owner turn that still has a trace, as one of: false claim, refused or wrong click, wrong model action, missing tool or key, or harness fault. Order U2 to U5 by the counts. If false claims are not one of the two largest classes, plan a fix for the largest class before U3.
- **Test expectation:** none -- this is measurement.
- **Verification:** every failed run has one label and a trace link, and the note states the resulting unit order.

### U2. Selected and checked state on elements

- **Goal:** let code see whether a tab, checkbox or row is on.
- **Requirements:** R1
- **Files:** `wisp/elements.py`, `tests/test_elements.py`, `tests/test_element_actions.py`
- **Approach:** add one optional state field to `ElementRow`, read from the AT-SPI selected, checked and pressed states. Leave it empty when the role has no such state. Render it only when present.
- **Test scenarios:**
  - A checked checkbox renders as on, and an unchecked one as off.
  - A push button with no state renders as it does today.
  - A sensitive field still renders its redacted value.
  - A node whose state read fails gives an empty state, not off.
- **Verification:** existing element tests pass, and the table grows only on stateful rows.

### U3. Proof before done

- **Goal:** replace trust in the model's claim with a check.
- **Requirements:** R1, R2, R3, R13
- **Dependencies:** U2, U5, U12
- **Files:** `wisp/actloop/proof.py` (new), `wisp/actloop/turn.py`, `wisp/actloop/watch.py`, `wisp/actloop/prompt.py`, `wisp/commands.py`, `wisp/window_text.py`, `wisp/devrun.py`, `wisp/session.py`, `wisp/learn.py`, `wisp/devlog.py`, `wisp/stage_speak.py`, `wisp/trajectories.py`, `THIRD_PARTY_NOTICES.md`, `tests/test_actloop_proof.py` (new), `tests/test_actloop.py`, `tests/test_commands.py`
- **Approach:** follow KTD2 to KTD4. Record which windows are open at the start, and keep the first text and element read of each as the before-state. A window that was absent at the start has an empty before-state, so its content counts as new. Evaluate checks inside `_handle_done`, after the existing no-change and route guards. Early-done uses the same path, so it cannot skip proof. An unproven task returns the prefix `UNPROVEN`, and every reader of the `ACTED` prefix handles it as not successful.
- **Execution note:** write the AE1, AE2 and AE7 tests first.
- **Patterns to follow:** `_handle_done` in `wisp/actloop/turn.py`; `holds` in TerpPilot `src/pilot.py`.
- **Test scenarios:**
  - Covers AE1. A check that was true at the start is refused, with feedback that names it.
  - Covers AE2. The same unprovable ending twice returns `UNPROVEN`.
  - Covers AE7. `shows "pwd"` is refused after typing `pwd` without Enter.
  - `selected "Projects"` is refused when the goal is to open the folder.
  - A status label that is not an actionable element can satisfy `shows`.
  - `gone` against a partial read is refused.
  - Text in a window that opened during the task can satisfy `shows`.
  - An element whose row number changed between reads is still matched.
  - No steps ran and the check already holds: the reply says nothing was needed.
  - Text on screen that looks like a `done` command is never parsed as one.
  - A redacted value never appears in feedback, logs or trajectories.
- **Verification:** no v3 path returns success without a passing check or the R3 wording. No reader counts `UNPROVEN` as success.

### U4. Stale clicks after scroll and typing

- **Goal:** close the gap in v3's stale-pointer rule.
- **Requirements:** R4
- **Files:** `wisp/actloop/turn.py`, `wisp/actloop/prompt.py`, `tests/test_actloop.py`
- **Approach:** mark coordinates stale after every dispatched command that can change the screen, including scroll, typing, key presses and element actions. Element commands stay allowed, because `wisp/element_actions.py` re-verifies them.
- **Test scenarios:**
  - Covers AE3. Scroll then coordinate click in one reply: the click is skipped with feedback.
  - Type then coordinate click in one reply: the click is skipped.
  - Scroll then `press #4`: the element action runs after re-verification.
  - `wait` or `say` then click: the click runs.
  - Two scrolls in one reply both run.
- **Verification:** no coordinate click follows a mutating command within one reply.

### U5. Changed regions and no-progress stop

- **Goal:** know where the screen changed, and stop when nothing useful happens.
- **Requirements:** R5
- **Dependencies:** U4, U12
- **Files:** `wisp/settle.py`, `wisp/actloop/progress.py` (new), `wisp/actloop/turn.py`, `tests/test_settle.py`, `tests/test_actloop_progress.py` (new)
- **Approach:** build a coarse grid signature and return the changed rectangle. Combine it with focus and title from the compositor. Judge a click by the area around its target, and a scroll by its pane. Take a before and after sample for every screen-changing command, including scroll, typing and keys, which v3 does not sample today. Count ineffective actions across different commands. Keep `repeat.Tracker` for its earlier warning. Keep the public behavior of `frame_diff` for the walkthrough callers.
- **Test scenarios:**
  - A small change in one corner returns a rectangle there, where today's average misses it.
  - A blinking caret does not count as progress.
  - A clock change far from the click does not count as progress.
  - Three scrolls at the end of a page stop the task.
  - Three different ineffective actions stop the task with a plain reason.
  - A title change with identical pixels counts as progress.
  - An unavailable capture is unknown: it neither adds to nor resets the count.
- **Verification:** walkthrough and click-watch tests pass unchanged. The signature adds less than 50 ms per check on the owner's display.

### U14. Click coordinates in v2

- **Goal:** a v2 click lands where the model aimed.
- **Requirements:** R6, R7. Implements KTD9.
- **Dependencies:** none
- **Files:** `wisp/act.py`, `wisp/grounding.py`, `wisp/actloop/turn.py`, `tests/test_act_units.py` (new), `tests/test_actloop_units.py`, `CHANGELOG.md`
- **Approach:** move v3's point conversion to `wisp/grounding.py` and use it in both engines. For the models that `model_wants_norm1000` names, v2's prompt and screenshot captions state the 0 to 1000 scale, and raw points in `click`, `move` and any other tool that takes screen points are converted before the safety gate. Arguments marked `@logical` are already real positions and pass through. `ground` returns a desktop position, not an image position, so for these models its result is shown as `x,y@logical`, which passes back unchanged. Positions in `CLICKED`, `MOVED` and `GUIDE` results are removed only from the text sent to the model, as v3 does; the overlay still reads the originals. Coordinates that the user said or typed are real pixels and are never converted. Element-id mode (`dom_page`) and models that use pixels do not change.
- **Execution note:** write the failing tests first. Leave v2's loop, limits and other prompt text alone.
- **Test scenarios:**
  - A Gemini brain on a 5168x1440 image sends `346,120`; the tool gets the matching pixel, about `1788,173`.
  - `ground` followed by a click on the position it returned lands exactly there.
  - The user asks to click at `500,300`, and the model sends `500,300`: it is not converted.
  - A guide-mode click still draws its marker in the right place.
  - `1776,183@logical` is not converted.
  - A point above 1000 is refused with the reason, and nothing is clicked.
  - A pixel-based model gets today's prompt and today's clicks, byte for byte.
  - `dom_page` mode is unchanged.
  - No screenshot yet: a raw point is refused.
- **Verification:** the v2 suites and replays pass. One live pass over the tuning cases shows no v2 click refused because of the scale.

### U15. A faithful, steady test session

- **Goal:** the hidden session shows Wisp what a real desktop shows, and starts cleanly.
- **Requirements:** R6. Implements KTD10.
- **Dependencies:** U1
- **Files:** `scripts/isolated_session.py`, `scripts/gauntlet/remote.sh`, `scripts/gauntlet.py`, `docs/ISOLATED_SESSION.md`, `tests/test_isolated_session.py`, `tests/test_gauntlet_repeats.py`
- **Approach:**
  - Confirm the cause first: read `org.a11y.Status` in the private session. Then enable it on the private bus before any sandbox app starts, because Chromium checks at startup, and confirm that it took effect. The accessibility service may save this setting to the user's desktop settings, and the private session shares the owner's home. Give the private session its own settings store (`GSETTINGS_BACKEND=memory` or a private config directory), and prove that the owner's value is the same before and after.
  - Wait for each monitor to reach its requested size, up to a short limit, instead of reading it once. Three starts in a row failed on this and the next three passed.
  - The nested window opens on the live workspace for a moment, which moves the owner's focus and cursor. The input check already takes its baseline after hiding, so only a window rule can prevent the jump. The rule must match only this session's window and be removed on stop and on a failed start. If Hyprland cannot do this, document the jump and start the session once per run. The input check itself does not change.
  - Use the desktop's default terminal, with its font and colours copied into the sandbox. Today the sandbox prefers other terminals over `foot`. Record the terminal and font in the research note.
  - When no case ran, `remote.sh` says so and copies nothing. Today it copies the previous run.
- **Test scenarios:**
  - Accessibility reads as off after start: start turns it on. If it cannot, start fails with the reason.
  - A monitor reports the wrong size twice, then the right one: start succeeds. If it never does, start fails as today.
  - The owner's accessibility setting is the same before and after a start, a stop and a failed start.
  - The window rule is gone after a stop and after a failed start, and never matches another window.
  - The default terminal is `foot`: the sandbox opens `foot`.
  - The gauntlet exits before any case: no run is copied and the exit code is kept.
- **Verification:** ten starts in a row succeed on the test machine. The file manager lists elements. The sandbox browser lists page elements once U18 adds its flag. The live cursor and focused window are the same before and after a start, or `docs/ISOLATED_SESSION.md` states what still moves.

### U16. Proof in terminals from the shell

- **Goal:** v3 can confirm a terminal command that succeeded, and never confirms one that failed.
- **Requirements:** R1, R2, R13, R14. Implements KTD12, KTD13 and KTD14.
- **Dependencies:** U3, U15
- **Files:** `assets/shell/wisp-proof.bash`, `wisp/shell_proof.py`, `wisp/actloop/proof.py`, `wisp/actloop/goal_words.py`, `wisp/actloop/prompt.py`, `wisp/actloop/turn.py`, `wisp/commands.py`, `wisp/cli/registry.py` and a new handler beside it, `wispd` (only if the installer must ship the asset), `scripts/gauntlet/rsh`, `scripts/gauntlet/sandbox.py`, `scripts/gauntlet.py`, `docs/CONFIG.md`, `CHANGELOG.md`, `tests/test_shell_proof.py`, `tests/test_actloop_proof.py`, `tests/test_gauntlet_terminal.py`
- **Approach:**
  1. **Ask.** Before v3 submits a line to a terminal window, with Enter or with a line break in the typed text, it finds the shell. The window's process must have exactly one child terminal device, of any kind, and that device's front process must be a bash waiting at its prompt with the hook loaded. Otherwise there is no request: several tabs, an editor, `ssh`, `tmux` or another shell. The request holds a random id, in a directory under `$XDG_RUNTIME_DIR` that only the user can read. Typed text with more than one line gets no request.
  2. **Answer.** `PS0` marks the request as started, because bash expands it only when it has really read a command. It also deletes any older answer. The first entry of `PROMPT_COMMAND` finishes the request at the next prompt. The answer holds the id, the exit status of every part of a pipeline, and the hash of the command text.
     - The hook needs bash 5.1 or later and makes `PROMPT_COMMAND` an array with itself first. As a string, the next entry loses `PIPESTATUS`.
     - The text comes from `history 1` with `HISTTIMEFORMAT` cleared, and counts only if the history number moved since the last prompt. With history off, or a line that history skipped, the answer has no hash.
     - The hook says so when a program in the line is a function, or an alias for anything but one simple command, because those can hide a failure.
  3. **Check.** Add `ran` to the check grammar and the model's instructions: `done ran "<command>"`. It holds only when the answer matches the request, every status is 0, the hash equals the text v3 typed, and no function or complex alias took part. Commands with `;`, `||`, `&` or a line break never count, because their status can hide a failure. Then KTD13 applies.
  4. **Doubt.** A missing, late, stale, unreadable or mismatched answer is "unproven". A command that is still running is refused with that reason, so v3 can wait and check again.
  5. **Setup.** `wispd proof on shell` adds one marked line to `~/.bashrc` that loads the hook, `off` removes exactly that line, and `status` shows it. Other shells are refused with a clear message. A `.bashrc` that is a link is edited at its target, and a failed write leaves the old file whole.
  6. **Benchmark.** The scripted shell is a Python program, so it announces itself with the same loaded-hook marker as bash. It answers requests in the same format, through the same reader. `run.json` records that shell proof was on.
- **Test scenarios:**
  - A real bash runs `mkdir a`, `false`, `false | true`, `true | false`, a missing command and an empty Enter: only the first is proven.
  - The same command typed twice, with the second failing: not proven.
  - A command still running, killed or replaced by `exec`: not proven.
  - `cmd; true`, `cmd || true` and `cmd &`: not proven.
  - The user had half a command on the line before v3 typed: the hash differs, so not proven.
  - `echo done` for "delete the draft": not proven. `mkdir reports` for "make a folder called reports": proven.
  - `rm a.txt` or `rm b.txt` for "read a.txt": not proven. `cat a.txt` for "count the lines in a.txt": not proven. `head -n 2 a.txt` for "show the first 3 lines of a.txt": not proven.
  - `mkdir reports` fails because it exists, and the screen shows "reports": `done shows "reports"` is not proven.
  - With `HISTCONTROL=ignorespace`, `set +o history` or a comment line, an older matching history entry is never taken as the answer.
  - `alias mk='false; true'` and a function named `mkdir`: not proven. `alias ls='ls --color'`: proven.
  - An idle bash in one tab and a focused `zsh` or `ssh` in another: no request.
  - The user runs a command after v3's: the old answer is gone.
  - No request: the hook writes no file. The command text is in no file or log.
  - `$?`, `PIPESTATUS` and an existing `PROMPT_COMMAND`, as a string or an array, behave as before.
  - `on` twice adds one line, `off` restores the file byte for byte, and other lines are untouched.
  - v2 and a machine without the hook behave as today.
- **Verification:** in the hidden session, v3 confirms the tuning terminal case or gives the KTD13 reason, and a failing command is never confirmed. A real `foot` with the hook and starship gives the same results.

### U17. v3 can read text and use its own actions in the benchmark

- **Goal:** v3 reads window text through the accessibility tree, and benchmark runs do not refuse the actions that only v3 has.
- **Requirements:** R1, R2, R6
- **Dependencies:** U2, U3
- **Files:** `wisp/elementtree.py`, `wisp/gauntlet.py`, `tests/test_elements.py`, `tests/test_actloop_proof_guards.py`, `tests/test_gauntlet_mode.py`, `CHANGELOG.md`
- **Why:** an accessibility element has its own `get_text` with no arguments, which hid the call that reads text. Every read failed silently, so v3 could not confirm anything, on any desktop. The benchmark's allow-list was written before v3 and refused `press_el`, `type_el` and `focus_el`.
- **Approach:**
  - Call the text interface directly. Make the test stand-ins behave like the real library, so the old call fails in tests.
  - Add the three actions to the benchmark's allow-list, behind the same sandbox-window gate as typing. Nothing changes for live v3 use.
  - Only v3's checks use the text that can now be read. v2 and every other caller keep their present source. Secret fields are never read.
- **Test scenarios:**
  - An element with its own `get_text`: its text is read.
  - A read that fails: the text is marked partial.
  - Each of the three actions in a benchmark run: allowed on a sandbox window, refused on any other window. Live v3 use does not change. Other dev runs refuse them, as they refuse typing.
- **Verification:** in the hidden session, the file manager's text is read. A browser started with the accessibility flag also gives its page text.

### U18. Page elements in Chromium

- **Goal:** v3 can read web pages and confirm results on them.
- **Requirements:** R1, R2, R6, R14. Implements KTD10 and KTD14.
- **Dependencies:** U15, U16 (shares the `wispd proof` command), U17
- **Files:** `wisp/browser_proof.py`, the `wispd proof` handler from U16, `scripts/gauntlet/sandbox.py`, `scripts/gauntlet.py`, `docs/CONFIG.md`, `docs/ISOLATED_SESSION.md`, `CHANGELOG.md`, `tests/test_browser_proof.py`, `tests/test_gauntlet_driver.py`
- **Approach:**
  1. `wispd proof on browser` adds `--force-renderer-accessibility` to `chromium-flags.conf` in the user's config directory. `off` removes it only if Wisp added it. `status` says whether it is set and that the browser must be restarted. Wisp never restarts the browser.
  2. The command's output and the docs state the cost: Chromium does extra work for every page, and any program of the same user that uses accessibility can read page text.
  3. The sandbox browser starts with the same flag, from the same constant, on both arms. `run.json` records it.
- **Test scenarios:**
  - No file, an empty file, a file without a final line break, and comments: the flag is added once and the rest is unchanged.
  - The flag was already there: `off` leaves it alone.
  - `on` then `off` restores the file byte for byte.
  - Both arms start the browser with the same arguments.
- **Verification:** in the hidden session the browser lists page elements and v3 can confirm `browser-follow-link`.

### U6. v2 against v3, then the default

- **Goal:** choose the engine from evidence.
- **Requirements:** R6, R7, R14
- **Dependencies:** U1, U3, U4, U5, U14, U15, U16, U17, U18
- **Files:** `docs/research/2026-12-skydive-control-bakeoff.md`, `scripts/gauntlet.py`, `tests/test_gauntlet_driver.py`; only if the default changes: `wisp/config.py`, `tests/test_actloop.py`, `shell-plugin/lib/settings_schema.js`, `docs/CONFIG.md`, `CHANGELOG.md`
- **Already merged (#492):** the single `DEFAULT_ENGINE` constant, the one-time move of the seeded `v2` line, the strict rate and the runbook. The settings page writes the same line, so a `v2` choice made before the move cannot be told apart from the seeded one; `docs/CONFIG.md` says so.
- **Approach:**
  1. Add the count of passed runs that ended "unproven" to the report, per arm and per app.
     Add a scoring script that combines the isolated and live runs, from the same commit, into one result for R7, R7 without the exposed cases, and R14. It replaces the snippet in the research note.
  2. Run the tuning cases once on both arms, and fix what they show.
  3. Run every held-out case in the isolated session, 5 interleaved repeats per arm, on one merged commit. Expect about 3 hours and $2, inside the $10 cumulative cap. Do not raise the cap without the owner.
     The first complete run is the verdict. Do not add repeats after reading results. Rerun a case only for a harness or provider fault, on both arms, and record it. If an engine change follows from a held-out failure, that case becomes a tuning case, a new held-out case replaces it, and the full run starts again.
  4. Run `menu-launcher-close` in the live session only at a time the owner agrees to, because it drives the real desktop and stops their Wisp. R7 needs every held-out case, so the verdict stays open until it has run.
  5. Read every claim the report lists for a check by hand. A terminal case passes only when the command does the task: `terminal-count-lines`, `terminal-grep-word` and `terminal-show-top-lines` each had a check that a wrong command could pass, so tighten them before the run.
  6. Record the date, commit, models, cases, repeats, spend, every failure and the R7 and R14 results.
  7. Change the default to v3 only when R7 and R14 are both met and the owner says yes.
- **Known exposure:** `browser-follow-contact`, `files-new-folder` and `terminal-make-dir` are held out, but ran once in a smoke test that exposed the coordinate bug. Keep them in the R7 count, and also report the result without them. If the two disagree, the result is inconclusive.
- **Test scenarios:**
  - A passed run that ended "unproven" is counted for its arm and app.
  - A failed run that ended "unproven" is not counted.
  - Two runs from different commits are refused as one comparison.
  - If the default changes: a config with no `engine` key uses v3, a user who set `v2` after the move keeps it, and the settings page shows v3.
- **Verification:** the research note shows both arms and states the R7 and R14 results in plain words. If either is not met, `v2` stays and the note names the next step.

### Phase 2 - Fast (after the Phase 1 gate)

### U7. Early short commands

- **Goal:** make "scroll down" and "open Firefox" feel immediate.
- **Requirements:** R8, R13
- **Dependencies:** U6
- **Files:** `wisp/stt_stream.py`, `wisp/instant.py`, `wispd`, `tests/test_instant.py`, `tests/test_stt_stream.py`
- **Approach:** short speech has no partial transcript today, because `wisp/stt_stream.py` waits for about 8 seconds of audio. Add an early pass: when a short silence follows less than 4 seconds of speech, transcribe the audio so far and match it with `wisp/instant.py`. Hold the match. Dispatch it on key release, or when no new speech arrives before the deadline. A provider that cannot support this keeps today's behavior.
- **Test scenarios:**
  - Covers AE6. "Scroll down" followed by "to the comments" runs only the full request.
  - "Scroll down" then silence runs once, not again on the final transcript.
  - A partial that ends in a joining word such as "and" does not run early.
  - A command that needs confirmation never runs early.
  - An unsupported provider makes no extra transcription call.
- **Verification:** traces show a shorter wait, no double dispatch and the number of extra transcription calls.

### U8. Change-triggered screenshots

- **Goal:** stop sending identical screens. This delivers roadmap Unit 1b.2.
- **Requirements:** R9
- **Dependencies:** U5, U6
- **Files:** `wisp/actloop/turn.py`, `wisp/stage_capture.py`, `wisp/trace.py`, `tests/test_actloop.py`
- **Approach:** compare the U5 signature, focus and title with those of the last frame that was sent. Skip the full capture and tell the model that the screen is unchanged. Always capture after resume, after a correction and for proof.
- **Test scenarios:**
  - An unchanged screen skips the capture and records it in the trace.
  - A title-only change captures.
  - A failed upload does not become the comparison baseline.
  - A proof read always captures.
- **Verification:** the gauntlet subset that needs fresh pixels does not regress.

### Phase 3 - Steerable (after Phase 2)

### U9. Takeover pause and resume

- **Goal:** let the user take the mouse without losing the task.
- **Requirements:** R10, R13
- **Dependencies:** U6
- **Files:** `wisp/realinput.py`, `wisp/actloop/turn.py`, `wisp/state.py`, `wisp/pointer.py`, `docs/IPC_CONTRACT.md`, `shell-plugin/WispService.qml`, `wisp/copy.py`, `tests/test_realinput.py`, `tests/test_actloop_pause.py` (new), `tests/test_contract.py`
- **Approach:** follow KTD5. Today a yield raises `Cancelled` in `wisp/pointer.py`. For v3, replace that with a pause signal; v2 keeps the cancel. Add a paused state with Resume and Stop. Watch during every v3 task that sends input, not only in `drive` and `auto` pointer modes. Exclude push-to-talk, Esc and clicks on Wisp's own Resume and Stop controls. Identify physical devices by kernel path, and fall back to today's name match when the path is unknown. Paused time does not count against the task time limit, but a paused task ends after ten minutes.
- **Test scenarios:**
  - Covers AE4. Mouse movement pauses, releases held keys and never resumes on a timer.
  - Input from Wisp's own virtual device does not pause.
  - Pressing push-to-talk, or clicking Resume, does not count as takeover.
  - A virtual device that copies a USB mouse's name does not count as physical.
  - An approval given before the pause is not valid after resume.
  - Resume takes a fresh screenshot before the first command.
  - Stop while paused ends the task.
- **Verification:** no input is sent between pause and resume. `tests/test_contract.py` passes.

### U10. Mid-task correction

- **Goal:** accept "no, the third one" without starting over. With U9, this delivers roadmap Unit 1b.1.
- **Requirements:** R11, R13
- **Dependencies:** U9
- **Files:** `wisp/steer.py` (new), `wispd`, `wisp/actloop/turn.py`, `tests/test_steer.py` (new), `tests/test_actloop.py`
- **Approach:** follow KTD6. Today, speech during `acting` is dropped unless it is a stop phrase, and speech during `deciding` cancels on key press. Change both: a key press holds the next command without cancelling, and code then classifies the words as stop, correct or replace. A correction joins the running conversation as a user message, drops unsent commands and forces a fresh observation. A replacement cancels the task and starts a new turn. Corrections pass through the same confirmation rules as a new request.
- **Test scenarios:**
  - Covers AE5. A correction keeps the original goal and drops unsent commands.
  - "Stop" ends the task, even inside a longer phrase that starts with it.
  - "Open my calendar" during a task replaces it.
  - A correction while the task is still `deciding` keeps the original goal.
  - Noise with no recognized words lets the task continue.
  - "Actually, delete it" still asks before deleting.
  - Speech that arrives as the task finishes starts a new turn.
- **Verification:** replay fixtures cover stop, correct, replace and noise.

### U11. Esc stops a paused task

- **Goal:** keep the one-press stop in the new paused state.
- **Requirements:** R12
- **Dependencies:** U9
- **Files:** `wisp/keys.py`, `README.md`, `tests/test_keys.py`
- **Approach:** a single Esc already stops a running task from any app, through the submap in `wisp/keys.py`. Extend that mapping to the paused state. Text and key injection suspend the submap until the send completes, so add a stop path that works during injection. Do not add a double press: with a one-press stop, the second press would never matter. Record this against roadmap Unit 1b.3 in U12.
- **Test scenarios:**
  - Esc stops a running task.
  - Esc stops a paused task.
  - Esc pressed while Wisp is typing stops the task.
  - Esc while Wisp is idle reaches the app.
  - The bind is removed after a stop and after a daemon restart.
- **Verification:** the owner stops a paused task from a full-screen app.

---

## Verification Contract

| Gate | Command or evidence | Applies to |
|---|---|---|
| Unit suite | `python -m unittest discover -s tests -v` | every unit |
| Rust parity | `cd rs/wispd && cargo build --locked && cargo test` | any unit that changes the IPC contract |
| Trust document | `python3 scripts/gen_trust.py --check` | any unit that changes what leaves the machine |
| Personal information | `python3 scripts/personal_info_scan.py` | every PR |
| Live comparison | owner gauntlet with the live click contract, at least 5 interleaved repeats per held-out case and arm | U6 |
| v1 gate | `wispd eval` at 60% or more over 50 or more owner labels | v1.0 tag |

Unit tests do not prove desktop success. Only the owner gauntlet and owner labels do.

## Definition of Done

- **Phase 1:** its units are merged, the research note states the R7 and R14 results, and v3 is the default because it met both.
- **Gate to Phase 2:** `wispd eval` reaches 60% right first time over at least 50 owner-labelled turns on the chosen engine. `wispd eval` filters by date, not engine, so use a controlled window: start it at a UTC time after the last engine change, do not change `[act] engine` during it, and restart it if you do.
- **Phase 2:** instant commands start sooner in owner traces, with no double dispatch.
- **Phase 3:** the owner pauses, corrects, resumes and stops a real task on Omarchy.
- **Every unit:** its test scenarios exist and pass, and its docs are updated.
- **Cleanup:** abandoned experiments are removed from the diff, and every adapted file has its credit.

## Risks & Dependencies

| Risk | Response |
|---|---|
| Silent terminal commands stay "unproven" | Accepted for now, because an honest "could not confirm" beats a false "done". The per-app rate shows the cost |
| Many apps expose little accessibility data, so proof reports "unproven" too often | Track the unproven rate per app in U6. Improve reads before loosening checks |
| Terminal tasks cannot be confirmed, so R14 fails | U16 is merged before the full run |
| A hosted model is retired during the work | Check that both models answer before the full run, and record their ids |
| The model writes weak checks | Refuse checks that were already true, and score false-done claims in U1. A new but irrelevant check can still pass, so read the disputed claims in U6 before trusting a win |
| The gauntlet passes while live clicks are refused | U1 keeps the live click contract in both arms |
| Proof adds a model turn | Ask for a missing check once only |
| The gauntlet has few held-out cases, so noise can look like a win | Use the R7 margin, and report each case won and lost |

## Sources

- TerpPilot: https://github.com/OnlyTerp/TerpPilot
- OpenSky: https://github.com/saadkamal/opensky
- DeskDive: https://github.com/lymvista/DeskDive
- Skydive help: https://learn.chatgpt.com/docs/features/skydive
- `docs/research/2026-12-18-skydive-and-opensky.md`
- `docs/research/2026-11-02-gauntlet-reruns.md`
