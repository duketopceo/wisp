---
title: Wisp Rust Core, Single Engine, GUI - Plan
type: feat
date: 2026-12-29
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Wisp Rust Core, Single Engine, GUI - Plan

## Goal Capsule

- **Objective:** a Linux user on Omarchy hands Wisp an everyday desktop task from a GUI app and gets an honest, verified result. Browser tasks obey the same proof rules. macOS and duplicate engines are gone.
- **Means:** a Rust authority core owns policy, action planning, and completion proofs (KTD1). Engine v3 is the only engine (KTD2). A themed Quickshell GUI app is the primary surface (KTD3). The browser extension stays first-class (KTD4).
- **Authority:** this plan; then `AGENTS.md`; then `docs/IPC_CONTRACT.md`; then `docs/research/2026-12-29-wisp-oss-comparison-and-build-direction.md`.
- **Stop conditions:**
  - Any false "done" on a gated case halts release.
  - A Rust policy vector diverges from the frozen policy vectors in U1.
  - Held-out accuracy stays under 60%, or opensky beats Wisp on the same cases.
  - The browser extension e2e lane or its proof tests fail.
  - Any new feature lands in `shell-plugin/` while the freeze holds.
- **Execution profile:** one PR per unit, in phase order. Phase 0 closes before any rewrite PR opens.
- **Tail ownership:** the owner supplies labelled tasks, runs live gauntlets, and approves the release gate.

---

## Product Contract

### Summary

Wisp becomes one Linux product: a Rust core, one engine, a themed GUI app, and a kept browser extension. The shell plugin stays frozen. macOS is removed.

### Problem Frame

Three things block a credible v1.

- Policy and proof logic live in Python while `rs/wispd` duplicates part of it. Parity tests guard drift instead of removing it.
- Engine v2 and v3 both ship. The bakeoff in `docs/research/2026-12-skydive-control-bakeoff.md` was never run.
- The only surface is a frozen Omarchy bar plugin plus settings pages. There is no standalone GUI app or theme.

The eval gate is 26% against a 60% target. The completion-proof bug class is real: PR #506 showed typing echoes and parent text reads can fake proof.

### Requirements

- **R1 — Rust authority core.** One Rust binary owns policy, guards, action planning, completion proofs, and trace writing. Python holds no policy copy after cutover.
- **R2 — Single engine.** Engine v3 is the only engine. Engine v2 is deleted after its baseline is recorded.
- **R3 — GUI app.** Wisp ships a standalone Linux GUI app for Omarchy with Command, Run, Receipts, and Settings views.
- **R4 — Theme.** The GUI uses one token-based theme with passing contrast and updated snapshot scenes.
- **R5 — Browser extension kept.** The extension remains supported. Browser actions and browser completion proofs route through the Rust core.
- **R6 — macOS dropped.** No darwin build targets, release artifacts, packaging checks, or macOS install docs remain.
- **R7 — Plugin freeze.** `shell-plugin/` receives no feature work while frozen. Security and CI compatibility fixes only.
- **R8 — Own libraries.** Wisp maintains its own action-policy crate, element table, scene harness, and bar/app bridge.
- **R9 — No model-trusted done.** A turn is complete only when a deterministic proof passes. Model claims never count as proof.
- **R10 — Evaluation gate.** A held-out owner-labelled task set decides release. Wisp must reach 60% with zero false "done", and beat opensky on the same cases.
- **R11 — Trace and census.** Every turn writes a replayable trace. A failure census classifies misses before the rewrite.
- **R12 — One IPC boundary.** Surfaces talk to the core through a versioned protocol. No surface imports engine internals.

### Actors

- **Owner:** labels tasks, runs gauntlets, approves release.
- **Linux user:** asks for tasks from the GUI app or the frozen bar entry.
- **Browser user:** uses the extension side panel on the same core.
- **Evaluator:** runs the held-out set and compares Wisp with opensky.

### Flows

1. User types or speaks a task in the GUI app. The app sends it over IPC to the core.
2. The core plans actions. Each action is bound to a fresh observation.
3. Policy checks run in Rust before any side-effect action.
4. The action runs. A proof reads real state, never command echo.
5. The core writes the receipt and trace. The app shows the receipt.
6. Failure produces an honest not-done state with the failing proof named.

### Acceptance Examples

- A file rename completes only after the window text or filesystem state proves the new name.
- Typing into a field still asks for confirmation inside a sandbox.
- A browser task completes only on DOM or page evidence from the extension.
- A proof check that reads a parent `Text` node cannot absorb hidden child characters.
- Installing on macOS no longer produces a package.

### Success Criteria

- 60% or better first-try success on at least 30 held-out owner-labelled tasks on Omarchy.
- Zero false "done" on those tasks.
- Wisp scores higher than opensky on the same cases with the same pinned provider.
- GUI app launches from the Omarchy launcher and completes a task end to end.
- `shell-plugin/` is unchanged by feature commits.
- No darwin target exists in the workspace or release workflow.

### Scope Boundaries

Out of scope while this plan runs:

- New plugin features.
- macOS support of any kind.
- Engine v2 improvements beyond baseline capture.
- Release hardening unrelated to the Linux GUI release.
- New model or speech providers.
- Adopting Rune or Blood. Quickshell/QML stays for the Omarchy GUI.

### Dependencies

- Owner-labelled held-out task set, at least 30 turns.
- opensky installed on a control machine for the comparison run.
- One pinned model provider and model slug for both systems.
- PR #506 conflict resolved or closed before U3 touches proof code.

---

## Planning Contract

### Key Technical Decisions

- **KTD1 — Rust owns authority.** Create a Cargo workspace under `rs/` with `wisp-policy`, `wisp-proof`, `wisp-engine`, `wisp-ipc`, and `wispd`. Python becomes a thin adapter during migration, then exits the runtime path.
- **KTD2 — v3 only.** Capture a v2 baseline once on the held-out set, store the report, then delete v2 code and config.
- **KTD3 — Quickshell GUI app.** New `apps/wisp-gui/` app using Quickshell/QML. Reuse components from `shells/settings` and `shell-plugin/components` without editing the plugin. Theme lives in `apps/wisp-gui/theme/tokens.json`, generated into QML.
- **KTD4 — Browser stays first-class.** The native messaging host moves into `wispd`. Extension protocol stays versioned. Browser proofs use DOM evidence only.
- **KTD5 — Own libraries.** `rs/wisp-policy` (rules and gates), `rs/wisp-element-table` (stable element identity), `tests/qml/harness` + `scripts/ui/snap.py` (scene harness), `rs/wisp-ipc` (bar and app bridge).
- **KTD6 — Evaluation before claims.** The held-out set is fixed before runs. Artifacts live outside the agent's write scope. Both systems use the same pinned provider.
- **KTD7 — Honest receipts.** Every "done" carries a proof record naming the observation, the check, and the evidence. A missing proof renders as not done.

### Assumptions

- Quickshell is available on the target Omarchy install.
- The existing QML snapshot harness can render new app scenes.
- Browser extension builds stay in CI throughout the freeze.

### Sequencing

Phase 0 closes loose ends. Phase 1 builds the Rust core. Phase 2 cuts to one engine. Phase 3 ships the GUI app and theme. Phase 4 wires the browser extension into the core. Phase 5 removes macOS and locks the plugin freeze. Phase 6 runs the gate and releases.

---

## Implementation Units

| U-ID | Title | Primary files | Depends on |
|---|---|---|---|
| U0 | Close prerequisites and capture baselines | `docs/research/2026-12-act-failure-census.md`, `docs/research/2026-12-skydive-control-bakeoff.md` | — |
| U1 | Scaffold Rust workspace and policy crate | `rs/Cargo.toml`, `rs/wisp-policy/` | U0 |
| U2 | Freeze policy vectors and route Python through core | `wisp/gauntlet.py`, `wisp/policy.py`, `wisp/ipc.py`, `tests/test_gauntlet_policy.py` | U1 |
| U3 | Move proofs and trace into Rust | `rs/wisp-proof/`, `wisp/actloop/proof.py`, `wisp/trace.py`, `wisp/browser_proof.py` | U1 |
| U4 | Move the v3 engine loop into Rust | `rs/wisp-engine/`, `wisp/actloop/`, `wisp/act.py` | U3 |
| U5 | Build the element table crate | `rs/wisp-element-table/` | U3 |
| U6 | Delete engine v2 after baseline | `wisp/config.py`, `wisp/act.py` | U4, U0 |
| U7 | Build theme tokens and QML components | `apps/wisp-gui/theme/`, `tests/qml/harness/scenes.json` | — |
| U8 | Build the standalone GUI app | `apps/wisp-gui/` | U4, U7 |
| U9 | Add receipts and trace views | `apps/wisp-gui/`, `rs/wisp-ipc/` | U3, U8 |
| U10 | Move browser host to core and keep extension | `rs/wispd/src/`, `browser-extension/` | U4 |
| U11 | Drop macOS | `.github/workflows/release.yml`, `docs/` | U6 |
| U12 | Enforce plugin freeze | `shell-plugin/FROZEN.md`, `scripts/check-plugin-freeze.py` | — |
| U13 | Run evaluation gate and cut Linux release | `docs/research/`, `.github/workflows/release.yml` | U6, U8, U10, U11 |

### U0 — Close prerequisites and capture baselines

- **Goal:** known failures and v2 behavior are recorded before code moves.
- **Requirements:** R10, R11.
- **Files:** `docs/research/2026-12-act-failure-census.md`, `docs/research/2026-12-skydive-control-bakeoff.md`, `docs/plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md`.
- **Approach:** Resolve or close PR #506. Run the v2 baseline and one v3 run on the owner set. Write the failure census from traces into miss classes. Freeze the held-out set hash.
- **Test Scenarios:** baseline report lists per-task outcome and false-done count; census covers every miss.
- **Verification:** report files exist with run date, model slug, provider, and task-set hash.

### U1 — Scaffold Rust workspace and policy crate

- **Goal:** a Cargo workspace holds the authority crates, starting with policy.
- **Requirements:** R1, R8.
- **Files:** `rs/Cargo.toml`, `rs/wisp-policy/src/lib.rs`, `rs/wisp-policy/src/gauntlet.rs`, `rs/wispd/Cargo.toml`.
- **Approach:** Convert `rs/wispd` into one workspace member. Port hard-decline, always-confirm, target floor, and sandbox rules from `wisp/gauntlet.py` and `wisp/policy.py`. Expose a serializable decision type.
- **Test Scenarios:** always-confirm targets never pre-approve; sandbox typing still asks; hard decline blocks; target floor triggers.
- **Verification:** `cargo test -p wisp-policy`.

### U2 — Freeze policy vectors and route Python through core

- **Goal:** one rule source, with Python calling the core during migration.
- **Requirements:** R1, R9.
- **Files:** `wisp/gauntlet.py`, `wisp/policy.py`, `wisp/ipc.py`, `tests/test_gauntlet_policy.py`, `tests/test_policy.py`, `tests/test_policy_floor.py`, `rs/wisp-policy/tests/vectors.json`.
- **Approach:** Generate JSON vectors from existing tests. Python asks `wispd` for decisions. Delete local rule copies after vectors pass.
- **Test Scenarios:** all vector cases match; a decision request works with the core running; Python raises when the core is unreachable instead of allowing.
- **Verification:** `cargo test -p wisp-policy` and `python3 -m unittest tests.test_gauntlet_policy tests.test_policy tests.test_policy_floor`.

### U3 — Move proofs and trace into Rust

- **Goal:** completion proof and trace records live in the core.
- **Requirements:** R1, R9, R11.
- **Files:** `rs/wisp-proof/src/lib.rs`, `wisp/actloop/proof.py`, `wisp/trace.py`, `wisp/browser_proof.py`, `tests/test_actloop_proof.py`.
- **Approach:** Port proof checks first. Bind each proof to an observation snapshot id. Reject command echo as evidence. Reject parent-node reads that expose hidden children. Write trace JSONL from Rust.
- **Test Scenarios:** echo-only typing fails proof; hidden child text fails read proof; browser proof requires DOM evidence; valid filesystem change passes.
- **Verification:** `cargo test -p wisp-proof` and `python3 -m unittest tests.test_actloop_proof tests.test_browser_proof`.

### U4 — Move the v3 engine loop into Rust

- **Goal:** engine v3 runs inside the core.
- **Requirements:** R1, R2, R9, R12.
- **Files:** `rs/wisp-engine/src/lib.rs`, `wisp/actloop/turn.py`, `wisp/act.py`, `wisp/ipc.py`.
- **Approach:** Port the turn loop in slices: observation, planning call, guard check, action dispatch, proof, receipt. Model and speech calls stay behind an adapter port. One IPC request starts a turn and streams events.
- **Test Scenarios:** a scripted task completes with receipt; guard denial stops before action; lost observation forces re-observe.
- **Verification:** `cargo test -p wisp-engine` plus the gauntlet driver suite.

### U5 — Build the element table crate

- **Goal:** actions target stable elements instead of raw coordinates.
- **Requirements:** R8, R10.
- **Files:** `rs/wisp-element-table/src/lib.rs`, `rs/wisp-element-table/tests/fixtures.json`.
- **Approach:** Derive element identity from role, label, window, and bounds. Store last-good targets with observation age. Refuse stale targets.
- **Test Scenarios:** same element survives layout shift; changed label is a new target; stale observation refuses action.
- **Verification:** `cargo test -p wisp-element-table`.

### U6 — Delete engine v2 after baseline

- **Goal:** one engine exists in code and config.
- **Requirements:** R2.
- **Files:** `wisp/config.py`, `wisp/act.py`, v2-only modules reported by `rg "engine.*v2"`.
- **Approach:** Remove the engine selector. Keep the recorded baseline report. Delete dead v2 branches and tests.
- **Test Scenarios:** config has no engine key; startup always uses v3; no v2 symbol remains.
- **Verification:** `rg -n "DEFAULT_ENGINE|engine.?=.?\"v2\"" wisp` returns nothing; unit suite passes.

### U7 — Build theme tokens and QML components

- **Goal:** one theme drives every Wisp surface in the new app.
- **Requirements:** R4, R8.
- **Files:** `apps/wisp-gui/theme/tokens.json`, `apps/wisp-gui/theme/Theme.qml`, `scripts/ui/snap.py`, `tests/qml/harness/scenes.json`.
- **Approach:** Define color, type, spacing, radius, and state tokens. Generate `Theme.qml` from JSON via a checked-in script. Add new snapshot scenes.
- **Test Scenarios:** contrast check passes for text and states; snapshot scenes render at target viewport; no hardcoded colors in app QML.
- **Verification:** `python scripts/ui/snap.py update --only <Scene>__<variant>` then snapshot test passes; a11y scan passes.

### U8 — Build the standalone GUI app

- **Goal:** Wisp installs and runs as a Linux GUI app.
- **Requirements:** R3, R4, R12.
- **Files:** `apps/wisp-gui/shell.qml`, `apps/wisp-gui/pages/Command.qml`, `apps/wisp-gui/pages/Run.qml`, `apps/wisp-gui/pages/Settings.qml`, `apps/wisp-gui/wisp-gui.desktop`.
- **Approach:** Build a Quickshell app with Command, Run, and Settings. Talk to the core only through `wisp-ipc`. Ship a desktop entry and user service. Leave `shell-plugin/` untouched.
- **Test Scenarios:** app launches from desktop entry; task submits from Command; Run shows live step and stops on cancel; Settings reads core config.
- **Verification:** QML snapshot suite, a manual launch smoke on Omarchy, and an end-to-end task receipt.

### U9 — Add receipts and trace views

- **Goal:** users see why a result counts as done.
- **Requirements:** R4, R9, R11.
- **Files:** `apps/wisp-gui/pages/Receipts.qml`, `rs/wisp-ipc/src/lib.rs`, `rs/wisp-proof/src/lib.rs`.
- **Approach:** List past turns with proof outcome and evidence excerpt. Open a turn to see its trace steps. Render not-done states without success styling.
- **Test Scenarios:** completed turn shows proof evidence; failed turn shows named failing check; missing trace shows an error state.
- **Verification:** snapshot scenes for receipt states; IPC contract test passes.

### U10 — Move browser host to core and keep extension

- **Goal:** browser tasks use the same engine and proofs.
- **Requirements:** R5, R9.
- **Files:** `rs/wispd/src/browser_host.rs`, `wisp/tools/browser_nm.py`, `browser-extension/src/native.ts`, `browser-extension/src/protocol.ts`, `browser-extension/e2e/lane.test.mjs`.
- **Approach:** Move native messaging host into `wispd`. Version the protocol handshake. Route browser tasks through `wisp-engine`. Keep consent survival across restart.
- **Test Scenarios:** extension connects to core host; task completes on DOM proof; consent survives restart; protocol mismatch returns a clear error.
- **Verification:** `cd browser-extension && npm run verify` and `python3 -m unittest tests.test_browser_proof tests.test_browser_nm`.

### U11 — Drop macOS

- **Goal:** macOS is no longer built, tested, or documented as supported.
- **Requirements:** R6.
- **Files:** `.github/workflows/release.yml`, `README.md`, `docs/`, packaging scripts under `scripts/`.
- **Approach:** Remove darwin matrix entries and macOS packaging checks. Delete macOS install instructions. Keep shared code platform-neutral where cheap.
- **Test Scenarios:** release workflow has Linux jobs only; no darwin target in Cargo config; docs have no macOS install path.
- **Verification:** `rg -n "darwin|macos" .github rs scripts docs` shows only historical research notes.

### U12 — Enforce plugin freeze

- **Goal:** the plugin cannot drift while frozen.
- **Requirements:** R7.
- **Files:** `shell-plugin/FROZEN.md`, `scripts/check-plugin-freeze.py`, `.github/workflows/test.yml`, `scripts/check-script-failures.py` if a registry is needed.
- **Approach:** Add a marker file naming the freeze and unfreeze condition. Add a check that fails a PR touching `shell-plugin/` unless it carries the `plugin-security-fix` label or the freeze is lifted.
- **Test Scenarios:** feature edit fails the check; security-labeled edit passes; marker removal disables the check.
- **Verification:** run `python3 scripts/check-plugin-freeze.py` against staged paths in both states.

### U13 — Run evaluation gate and cut Linux release

- **Goal:** one honest Linux release passes the gate.
- **Requirements:** R10, R11.
- **Files:** `docs/research/2026-12-eval-gate-report.md`, `.github/workflows/release.yml`, `scripts/bootstrap/install.py`.
- **Approach:** Run the held-out set on Wisp and opensky with the same pinned provider. Record per-task success and false-done counts. Fail the release when either stop condition trips. Publish a Linux artifact and installer only.
- **Test Scenarios:** report includes task hash and provider; release refuses below 60% or on any false done; installer works on a clean Omarchy machine.
- **Verification:** report committed, release workflow green, installer smoke passes.

---

## Verification Contract

- **Rust:** `cargo test --workspace` from `rs/`.
- **Policy and proof Python adapters:** `python3 -m unittest tests.test_gauntlet_policy tests.test_policy tests.test_policy_floor tests.test_actloop_proof tests.test_browser_proof`.
- **Full Python unit suite:** `python -m unittest discover -s tests -v`.
- **Browser extension:** `cd browser-extension && npm run verify` (typecheck, vitest, build, build checks, e2e lane).
- **QML scenes:** `python scripts/ui/snap.py update --only <Scene>__<variant>` then the snapshot check in the QML workflow.
- **Plugin freeze:** `python3 scripts/check-plugin-freeze.py`.
- **Release gate:** eval report shows at least 60% first-try success, zero false done, and a win over opensky on identical cases with a pinned provider.
- **CI:** the existing `test.yml` jobs for unit, rust, qml, extension, and lint-lessons stay green on every PR.

---

## Definition of Done

- All requirements R1 through R12 are met.
- Rust core owns policy, proofs, engine, and trace. Python holds no duplicate rules on the runtime path.
- Engine v2 code is deleted.
- GUI app launches on Omarchy, uses the theme, and shows receipts.
- Browser extension passes `npm run verify` against the Rust host.
- No darwin build or release path remains.
- Plugin freeze check runs in CI.
- Eval gate report is committed and meets all three thresholds.
- Abandoned migration shims, dead v2 branches, and temporary adapters are removed before the final PR.
- No blocking question remains open.
