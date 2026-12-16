# Freefall deep dive and borrow matrix

Date: 2026-12-15. Phase 2 of the "Wisp upgrade from Freefall" planning run.
Companion to `docs/research/2026-12-15-wisp-deep-dive-pre-freefall.md`.
Source: `walidboulanouar/freefall` v0.2.0 (MIT, "Copyright (c) 2026 Freefall
contributors"), read-only. None of its code was run. Paths below are Freefall-repo-relative.

## One-paragraph picture

Freefall is a Python asyncio "brain" (~23k LOC, `src/freefall`, httpx, no vendor
SDKs) plus one thin native client per OS:

- macOS: Swift (`app/`, ~8k LOC);
- Linux and Windows: a Rust workspace (`clients/`, ~12k LOC).

They talk over one loopback WebSocket per session. The contract is a JSON Schema
(`protocol/freefall-protocol.v1.json`), and four implementations test against it.

The model writes a plain-text command DSL, one line per action. Lines are parsed
and dispatched while the model is still streaming, so there are no tool calls.
Grounding prefers numbered accessibility elements (`press #12`) over pixels.

The loop settles on a changed frame. A cheap separate "decider" model checks
`done`, `risk` and `needs_replan`.

It is about a month old. Its git history is batch-imported (38 commits, with drops
of up to +38k lines). The Linux client is a headless preview, and its Wayland paths
have never run on real hardware.

## Architecture

| Piece | Path | Notes |
|---|---|---|
| Brain | `src/freefall/` | asyncio; `brain/loop.py` 1,856 LOC, `server/session.py` 1,385, `safety/gate.py` 766 |
| Protocol | `protocol/freefall-protocol.v1.json` | JSON Schema 2020-12, `additionalProperties:false`, `x-events` / `x-direction` / examples; binary frames for JPEG and PCM |
| Rust core | `clients/core/` | OS-neutral session, command-line parser (`lines.rs`), event planner (`plan.rs`), safety (`safety.rs`), privacy (`privacy.rs`), 4 backend traits (`backend.rs`: Capture, Accessibility, Input, ProcessProbe), fakes |
| Linux client | `clients/linux/` | X11 (x11rb: Composite, Damage, XTest, XInput2), Wayland via xdg-desktop-portal over zbus (ScreenCast, RemoteDesktop, GlobalShortcuts), AT-SPI, optional PipeWire. No Hyprland or wlroots code, no overlay, no audio, no hotkey |
| Rust gate | `clients/brain/gate/` | Port of the Python safety-gate rules, with a parity test against generated Python cases |
| CI | `.github/workflows/ci.yml` | 3-OS Python and Rust, clippy `-D warnings`, Xvfb Linux e2e, gitleaks, pip-audit, cargo-deny, zizmor, actions pinned by SHA, exact-pinned deps |

## Agent loop (`src/freefall/brain/loop.py`)

- **Input to the model** each turn:
  - the task and the last 5 transcript lines;
  - one screenshot and the cursor position;
  - an AX element table, up to 150 lines of `#N role "name" = "value" @cx,cy`;
  - held modifiers, the last 12 commands and the last 6 feedback strings;
  - "Turn k of N".
- **Output**: a text DSL.
  - Actions: `click X Y`, `type "…"`, `press KEY`, `scroll`, `drag`, `hold` / `release`, `wait`, `inspect` (zoom crop).
  - Elements: `press #N`, `type #N "…"`, `focus #N`.
  - Other: `open`, `point "desc"`, `say`, `note`, `task`, `done "summary"`, plus overlay ink verbs.
  - At most 6 commands per turn. A rejected line costs one line, not the turn.
- **Grounding**:
  1. Element id. The client re-reads the element right before acting and refuses
     with `stale_target`, `off_target_element` or `element_disabled`. Tables are
     tied to `frame_seq`, with up to 300 ms to wait for the matching table.
  2. Pixel fallback with a per-provider coordinate space (0-1000 for Gemini and
     Qwen). `_snap` moves a pixel click onto the element under it.
  3. An optional pointer-model lane (`point/dexter.py`, a 0.8B model).
  4. Live mode's `find`: AX text scoring first, then a VLM. Raw coordinates are
     accepted only near a `find` hit.
- **Settle and verify**:
  - `_settle`: wait up to 1.5 s for a changed frame. If a click or Return changed
    nothing, the model is told so and its `done` is refused.
  - `_verify_done`: the decider's `step_done` at p<0.5 keeps the loop going.
  - `_early_done`: at p≥0.8 the next turn is skipped.
  - Repeat detection: the same lines with no change give feedback, and a third time gives `stuck`.
  - Replan watcher: unexpected screen changes ask `needs_replan` and can interrupt mid-stream.
  - Caps: 6 turns, 120 s, 600 tokens.
- **Decider** (`decide/`): five typed questions (`addressed_to_agent`, `target`,
  `step_done`, `risk`, `needs_replan`). Backends:
  - the OpenAI Decisions API;
  - structured JSON on any provider;
  - Nemotron on vLLM;
  - offline heuristics (`decide/local.py`).
- **Instant commands** (`instant.py`): a no-model regex grammar for open, scroll,
  tabs, zoom, press, "again" and browser verbs. A `_TASKY` guard sends compound
  requests to the model. It takes about 1 ms and still goes through the gate.
- **Routines** (`tasks/routines.py`): recorded as role+label steps, never as
  coordinates or model-typed text. Replay goes through the full gate, and
  unmatched steps hand off to the planner.
- **Warm planner**: the provider process starts when the session opens. Simulated
  first action dropped from 2,453 ms to 917 ms.

## Safety (`src/freefall/safety/gate.py`, clients)

- **Order of checks**:
  1. Regex hard-deny (shell text, with obfuscation undone).
  2. Always-confirm key combos.
  3. The decider's risk score, with a timeout and a heuristic fallback. A broken or NaN score means ask.
  4. A deterministic **name floor**: the target element's or dialog's text ("Delete", "Pay", "Submit") forces a confirm whatever the score.
  5. A fast path for plain named text fields, excluding about 400 sensitive-field stems in 15 languages.
- **Countdown**: `confirm.request` becomes a ConfirmPill with Cancel and Now.
  **A timeout means NO.** Hover pauses the timer, and a headless client denies by default.
- **Stop**:
  - Esc twice within 1 s; on Wayland, a GlobalShortcuts portal binding.
  - User input tagged versus agent input; real input interrupts Drive.
  - `stopping()` is rechecked after the last await before every send.
  - A generation counter makes queued work post nothing.
  - Held keys are released at the press point, even on crash.
  - The client refuses to run without a stop path.
- **Modes**:
  - Dry-run is the CLI default.
  - Guide refuses acting lines in both brain and client.
  - Drive is real input.
  - Background acts on elements only on Linux (AT-SPI `DoAction`, `InsertText`, `grab_focus`), refuses coordinates and never moves the pointer.
  - Private uses one app's windows only, binding by pid and /proc start time.
  - Live is a realtime model with `act` / `find` / `check` / `say` / `task` tools.
- **Where it is weaker than Wisp**:
  - Only 4 confirm categories, and confirmations can be turned off entirely.
  - No kill file, denylist, rate limit or sensitive-window skip.
  - No click contract: a pixel click is gated only by the risk score.
  - Plain JSONL audit, which stores typed text.
  - No cost or spend display.

## Measured evidence

- `BENCHMARKS.md` covers latency only, using stub models (300 ms STT, 1,200 ms to
  first token) and a simulated app. **There are no grounding or task-accuracy
  numbers, and `tested_models.json` is empty.**
- Its p50s are useful as targets:
  - click action 2,460 ms, and 1,296 ms with a warm planner;
  - endpointing 520-540 ms;
  - a fan-noise escape that cuts a 3 s no-end down to 820 ms.
- The method is worth copying: a deterministic offline harness with injected
  latency, so regressions show up without a model.

## Borrow matrix

Verdicts:
- **Port**: lift the idea and the code shape (Python into Python, Rust into Rust).
- **Adapt**: take the idea and build it Wisp's way.
- **Skip**: Wisp is already better, or it doesn't fit.

| # | Freefall piece | Source | Wisp today | Verdict | Wisp weak point it hits |
|---|---|---|---|---|---|
| 1 | Element-id grounding: numbered AT-SPI table, `press #N` / `type #N`, re-verify before acting, `stale_target` | `elements.py`, `clients/linux/src/atspi.rs`, `clients/core/src/privacy.rs` | `wisp/grounding.py` chain (control, a11y, VLM, UI-TARS) gets 2-3/9 on the probe | **Port** | Click accuracy |
| 2 | Pixel snap to the element under the point; per-provider coordinate space (0-1000) | `brain/loop.py` `_snap`, `commands.py` | VLM points 100-190 px off | **Port** | Click accuracy |
| 3 | Text command DSL parsed per line while streaming, instead of tool calls | `brain/commands.py`, `LineParser`, `clients/core/src/lines.rs` | Tool calls plus a text-action fallback; maverick gave 152/257 replies as text only | **Adapt**. Keep tool calls where they work and make the DSL the default for the act loop | Tool-call reliability, latency |
| 4 | Settle on a changed frame; "no change after click" feedback refuses `done`; repeat detection leading to `stuck` | `loop.py` `_settle`, `_after_repeat` | Verify-before-done exists, but inside a 660-line loop full of nudges | **Port** into a rewritten act loop | Act-loop sprawl, false success |
| 5 | Decider: small typed judgments (`step_done`, `risk`, `needs_replan`, `addressed_to_agent`) on a cheap model, with an offline fallback | `src/freefall/decide/` | Jev router removed; no typed judge on the hot path | **Adapt**. Through OpenRouter, with a fail-closed fallback | False success, latency |
| 6 | Early-done and the replan watcher | `loop.py` `_early_done`, `_replan_watch` | None | **Adapt** after #4 and #5 | Latency |
| 7 | Countdown pill: timeout means NO, hover pauses, Cancel and Now | `app/.../BuddyModel.swift`, `UI/BuddyViews.swift` | `wisp/confirm.py` cards | **Adapt** in QML | UX, safety |
| 8 | Deterministic name and dialog floor above the risk score; sensitive-field stems | `safety/gate.py` `floor()`, `SENSITIVE_FIELD` | Tiers T0-T3 plus a hard-stop list | **Port** the floor and stems into `wisp/policy.py` | Safety |
| 9 | Stop recheck after the last await; generation counter; release held keys at the press point and on crash | `server/dispatch.py`, `clients/core/src/safety.rs` | Cancel token, `realinput.py` | **Port** | Safety |
| 10 | Mode set: Background (AT-SPI only, no pointer), Private (pid plus start time), Dry-run, Guide refusing in both layers | `clients/linux/src/{input,atspi}.rs`, `clients/core/src/privacy.rs` | `guide` / `drive` / `auto` pointer modes | **Adapt**. Background and Private are new for Wisp | UX, privacy |
| 11 | Instant no-model grammar with a `_TASKY` guard | `src/freefall/instant.py` | Regex fast path (`[brain] fast_path`) | **Adapt**. Merge the verbs and the guard into Wisp's fast path | Latency |
| 12 | Routines as role+label steps with a word index, replayed through the gate | `tasks/routines.py` | `wisp/routines.py` (JSON), #240 SKILL.md migration | **Adapt** | Reliability |
| 13 | Warm provider at session open; streaming timing split (`StreamTiming`) | `server/session.py`, `providers/_http.py` | Raw `urllib`, no reuse | **Port**. Use a pooled client and warm it on key-down | Latency |
| 14 | JSON-Schema protocol with `additionalProperties:false` and conformance tests per language | `protocol/` | `docs/IPC_CONTRACT.md` is prose plus fixtures | **Adapt**. Generate a schema for the v2 contract and test the Python, QML and Rust sides | Drift (Rust copy already drifted) |
| 15 | Rust native-client shape: `backend.rs` traits plus fakes, `plan.rs`, `safety.rs`, `pixels.rs` / jpeg-encoder | `clients/core/`, `clients/linux/src/pixels.rs` | Frozen `rs/wispd` (an IPC copy) | **Port** the skeleton for a new Rust helper. Replace its backends with Hyprland ones | Process spawns, latency |
| 16 | Offline latency bench with stub models and a fake app; committed JSON rendered to markdown | `scripts/bench_speed.py`, `benchmarks/` | Fake-only latency harness, replay budgets | **Adapt** | Measurement |
| 17 | Onboarding gate that Skip cannot pass; disclosure naming the routed model ("OpenRouter (Google model)"); `doctor --ping` | `FreefallCore/Onboarding.swift`, `Disclosure.swift`, `cli.py` | `wispd onboard` / `doctor` | **Adapt** (copy and checks) | Trust, onboarding |
| 18 | Untrusted project-local config boundary | `config.py` `CWD_CONFIG_UNTRUSTED` | Not applicable yet | **Adapt** if per-project config lands | Safety |
| 19 | Local STT options (Parakeet ONNX, SHA-pinned) plus a silence gate before cloud STT; VAD noise escape | `audio/local_speech.py`, `audio/utterance.py`, `audio/vad.py` | whisper.cpp, Groq, wordink, hallucination trim | **Adapt** the silence gate and noise escape; evaluate Parakeet under #128 | STT hallucination, latency |
| 20 | CI security stage: gitleaks, zizmor, cargo-deny, actions pinned by SHA, exact pins | `.github/workflows/ci.yml`, `clients/deny.toml` | Dependabot, tests | **Port** | Supply chain |
| 21 | Wayland capture and input through xdg portals (dialog every session) | `clients/linux/src/portal*.rs` | grim, hyprctl, cua-driver with no dialogs | **Skip** on Hyprland. Keep it only as a fallback for other desktops | — |
| 22 | WebSocket loopback transport with no auth | `protocol/` | AF_UNIX plus `SO_PEERCRED` marked peers | **Skip**. Wisp's is stronger | — |
| 23 | Live mode (realtime model) | `live/` | Hands-free mode, wake word | **Later**. Unmeasured upstream | — |

## What Freefall does not solve for Wisp

- **Grounding accuracy**: there is no measurement. Element ids only help where
  AT-SPI exposes the app (GTK, Qt, browsers with a11y on). Electron and canvas apps
  still need pixels, so Wisp's VLM and UI-TARS lanes stay.
- **Hyprland specifics**: focus, monitors, workspaces, pointer position, binds and
  the click-observation inference all stay Wisp's own (`wisp/hypr.py`).
- **Voice UX on Linux**: Freefall's Linux client has no audio, hotkey or overlay.
  Wisp's Quickshell surfaces are ahead.
- **Act-loop sprawl**: Freefall's `loop.py` is 1,856 LOC. Port its *mechanisms*
  as separate small modules, not the file.

## Licensing

- Freefall is MIT and Wisp is AGPL-3.0, so importing MIT code is fine.
- Keep the MIT notice in any copied file and add an entry to `THIRD_PARTY_NOTICES.md`.
- Windows `keys.rs` derives from `aievolutionpl/Voice-control-agent`, whose license was not checked. Wisp does not need it.
- Freefall's Rust deps pass a permissive-only `cargo-deny`. It accepts three zbus RUSTSEC "unmaintained" notices.

## Proposed PR shape (for the plan, not settled)

1. **Element lane**:
   - an AT-SPI element table with ids;
   - re-verify before acting and `stale_target`;
   - snap to element (rows 1-2).
2. **Act loop v3**:
   - the DSL lane;
   - settle, no-change feedback, repeat and stuck detection;
   - `act.py` split into small modules (rows 3-4).
3. **Decider**: typed `step_done` / `risk` / `needs_replan`, then early-done (rows 5-6).
4. **Safety uplift**:
   - name floor and sensitive stems;
   - stop recheck and generation counter;
   - countdown pill where a timeout means NO (rows 7-9).
5. **Modes**: Background (AT-SPI only) and Private (rows 10, 15).
6. **Latency**:
   - warm pooled client;
   - instant-grammar merge;
   - silence gate and VAD escape;
   - offline bench (rows 11, 13, 16, 19).
7. **Contract and CI**: the IPC JSON Schema with conformance tests and the CI security stage (rows 14, 20).
8. **Rust native helper** (`rs/` unfrozen as a new crate on the `clients/core` skeleton):
   - Hyprland capture, input and IPC backends;
   - the Python brain stays (row 15). This is the "option C" from `docs/research/2026-10-31-multi-os-prep.md`.
