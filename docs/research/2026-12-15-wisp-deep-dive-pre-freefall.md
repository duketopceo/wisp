# Wisp deep dive (before the Freefall upgrade)

Date: 2026-12-15. Phase 1 of the "Wisp upgrade from Freefall" planning run (`ce-plan`).
Read from `master` at `33220e5e` (#462). Research only; nothing in the code changed.
Phase 2 (Freefall deep dive) and the PR plan come next.

## One-paragraph picture

Wisp is a ~60.7k-LOC, zero-runtime-dependency Python daemon (`wispd`, threads,
no asyncio) behind a versioned Unix-socket IPC contract, with ~13.5k LOC of
Quickshell QML surfaces for Omarchy, a Chrome MV3 browser lane, and ~80k LOC of
tests (5,554 test methods). Most OS work is done by spawning tools (`pw-record`,
`grim`, `hyprctl`, `wtype`, `ydotool`, `cua-driver`). The turn is: capture →
STT → regex fast path → one act loop (tool calls, caps, nudges, verify) →
grounding chain → tools → speak. It is Hyprland-specific below a thin
`platform.py` seam. The v1 gate is far off: 26% right first time on 35 owner
labels against a 60% / 50-label gate.

## Scale

| Area | Path | Size |
|---|---|---|
| Daemon + library | `wisp/` | ~275 files, ~60.7k LOC |
| CLI entry | `wispd` | ~1.7k LOC |
| Frozen Rust daemon | `rs/wispd/` | ~6k LOC, 1 crate |
| Shell surfaces (Quickshell QML/JS) | `shell-plugin/`, `shells/settings/` | ~13.5k LOC |
| Browser lane | `browser-extension/` | TS, WXT, vitest, Playwright |
| Tests | `tests/` | ~80k LOC, 297 files |
| Docs | `docs/` | ~100 files, ~70 dated plans |

## Runtime architecture

- **Daemon**: `wispd daemon` under a systemd user unit (`scripts/units/wispd.service`,
  Type=notify, 60 s watchdog, UMask 0077). A thread per IPC connection, a worker
  thread per turn with a cancel token (`wisp/cancel.py`), plus background writer,
  level sampler, TTS, ACP runtime and wake-word threads.
- **IPC** (`wisp/ipc.py`, spec `docs/IPC_CONTRACT.md` v2): AF_UNIX socket at
  `$XDG_RUNTIME_DIR/wisp/wispd.sock`, one JSON line in and one out per connection,
  ~25 commands, and a `subscribe` push stream (`state`, `health`, `tasks`, `events`).
  `SO_PEERCRED` with deny-by-default "marked peers": spawned agents get read
  commands plus `agent_tool` only.
- **State** (`wisp/state.py`): single-writer `StateBus`, seq-numbered snapshots,
  stale-turn writes dropped, atomic `state.json` plus push.
- **Surfaces**: Quickshell plugin (`shell-plugin/`: `WispService.qml` client,
  `Companion.qml`, `Panel.qml`, `BarWidget.qml`, `ComposerWindow.qml`), settings
  window, TUI (`wisp/tui.py`), large CLI (`wisp/cli/`). Shells depend only on the
  IPC contract. That contract is implementation-neutral, so a new core can keep
  the shells unchanged.
- **Browser lane**: `browser-extension/` plus native messaging (`wisp/tools/browser_nm.py`), off by default.

## The turn pipeline

1. **Capture** (`wisp/stage_capture.py`): `pw-record`, silence detection, mic
   failover. STT is whisper.cpp, the local "wordink" engine, or OpenAI-compatible
   hosted STT (Groq by default), with streaming and hallucination-tail trim. The
   screenshot at press time goes through `grim`, is normalized to logical px with
   a 100 px grid overlay and encoded as JPEG. Blank-frame check, then AT-SPI text fallback.
2. **Route** (`stage_route.py`, `route.py`, `turn_router.py`): no decision model.
   A regex fast path (`[brain] fast_path`) answers some turns with no model call,
   and everything else goes to the act loop.
3. **Act loop** (`wisp/act.py`, 1,678 LOC; `run_act_loop` alone is ~660 lines):
   - tool-call loop with caps on steps, errors, parse misses, seconds, USD and 3 retained images;
   - nudges (empty reply, continue, retry another way);
   - verify-before-done on a fresh screenshot;
   - text-action parser fallback for models without tool calls.
4. **Models** (`wisp/brain.py`): raw `urllib`, no SDK and no connection reuse.
   Provider chain is OpenRouter (default `google/gemini-2.5-flash`), Ollama or llama.cpp,
   with budget gate and cost accounting.
5. **Grounding** (`wisp/grounding.py`, 1,396 LOC): chain `control → a11y (AT-SPI) → VLM point → UI-TARS`.
6. **Tools** (`wisp/tools/`): tiered safe, interactive, mutating, shell. Pointer
   backends are `cua > hyprcursor > ydotool > wlrctl > guide`. `[pointer] mode`
   is `guide` (ghost cursor only, the default), `drive` or `auto`. `cua.py` wraps
   the external `cua-driver` binary.
7. **Safety**:
   - `policy.py`: tiers T0-T3, hard-stop and always-human list, plan preview.
   - `cua_safety.py`: kill file, denylist, rate limit, dry run, `cua.jsonl` audit, sensitive surfaces.
   - `confirm.py`: confirm cards.
   - `agent_policy.py`: fail-closed agent permissions.
   - `framing.py`: untrusted text is fenced as data.
   - `redact.py`, `private.py`, `safe_shell.py`.
   - There is no countdown-style confirm.
8. **Speak** (`stage_speak.py`, `speech.py`, `tts_groq.py`): sentence-streamed TTS
   (Groq Orpheus, else espeak). `[POINT]` tags drive beacons and ink, timed to speech.
9. **Agents** (`agents.py` 1.7k, `acp.py`, `acp_runtime.py`): OpenCode over ACP
   as long-lived coding sessions with an MCP bridge, plus routines and a suggestion
   feed. These are coding helpers, not background computer use.
10. **Other**: walkthroughs (`walkthrough_run.py` 1.2k), dictation, memory/recall (sqlite-vec), ~89 app skills.

## Platform coupling

`wisp/platform.py` maps capabilities to argv for hyprland, gnome, kde or x11.
Only Hyprland is supported (`docs/LINUX.md`), and macOS and Windows are
command-construction seams with no verified pipeline. Hyprland is wired in
deeply:

- About 30 modules call `hyprctl` or `wisp/hypr.py`, which speaks the socket and builds Lua `hl.dsp.*` dispatches.
- Coordinates are logical Hyprland px end to end.
- Click observation is inferred from pointer position plus `grim` frame diffs, because Hyprland has no pointer-button event.

## Rust status

- `rs/wispd/` is a frozen, unused parity copy of the IPC daemon:
  - synchronous, with `ureq`, `serde`, `toml` and `rusqlite` and no tokio, audio or Wayland crates;
  - shipped in the release tarball as `bin/wispd-rs`, but nothing launches it;
  - CI builds it and runs `rs/wispd/tests/parity.rs`.
- It has drifted from Python: it still defaults to the removed Jev router, and has no `subscribe`, `interrupt`, ACP agents or walkthroughs.
- Decision trail:
  - KTD12 in `docs/plans/2026-10-03-1455-feat-wisp-backend-core-plan.md` froze it because keeping parity "doubles every unit".
  - `ROADMAP.md` says "frozen" and parks multi-OS and Rust "until the Omarchy v1 gate passes".
- Prior analysis (`docs/research/2026-10-31-multi-os-prep.md`) weighed three options:
  - A: keep Python;
  - B: full Rust rewrite, judged to "freeze product work for months";
  - C (preferred): Python brain plus a small native Rust helper for hotkeys, capture, input, overlay and authenticated IPC.

## Measured state

- **v1 gate**: 9/35 right first time (26%). Most labels predate recent fixes.
  Owner gates are still open: gauntlet rerun, refusal live-check, label walk, fresh-box onboard and doctor.
- **Gauntlet**: noisy, on 7-12 case sets. The best run was 55% held-out and 76% tuning (2026-11-11).
- **Click probe** (9 targets): gemini-2.5-flash 2-3/9 with 102-193 px median miss.
  llama-4-maverick got 4-6/9. Local qwen2.5vl:3b got 6-7/9 but took ~30 s per click on CPU.
  **Grounding is the main accuracy gap.**
- **Tool-call reliability**: llama-4-maverick returned 152 of 257 replies as text only, which is why the default moved to gemini-2.5-flash.
- **Latency**: only fake-model baselines exist (`docs/baselines/latency-harness.json`).
  Real traces show `shot_normalize` p50 488 ms and act `llm_call` p50 762 ms (p90 1.8 s).
  #445 cut ~2.5 s per turn on a 3440×1440 screen.

## Rules a redesign must not regress

- **Verify-before-done**: a done claim after a screen-changing step needs a fresh
  screenshot. An empty reply is nudged once, then STALLED, which counts as failure.
  Source: `docs/solutions/logic-errors/act-loop-done-claims-judged-from-a-stale-screenshot.md`.
- **Click contract**: a model point needs live element evidence (control, a11y,
  DOM) or the click returns REFUSED, never a false CLICKED. Raw coordinates are
  allowed only for a verbatim human "click x,y", and never for routines.
  Source: `docs/ACCURACY.md`.
- **Fail-closed set**: no buy, send or delete without asking. Also the credential
  scrub for spawned agents (#155), the IPC read/mutate split, the sensitive-window
  skip (#158) and the no-PII CI guard.
- **Hermetic tests**: replay tests must isolate real-input watching
  (`docs/solutions/test-failures/replay-and-scenario-tests-fail-when-a-person-uses-the-desktop.md`).
- **Copy keys** are guarded by `tests/test_copy.py`, not goldens.

## Pain points (where an upgrade pays)

- **`wisp/act.py`**: one 660-line loop with layered nudge heuristics. This is the core to redesign.
- **Test-shaped indirection**: `pipeline.py` re-exports everything so `mock.patch` targets keep working.
- **Mode sprawl**: guide, drive, auto and teach modes, three confirm paths, four grounding fallbacks.
- **Per-action process spawns and blocking HTTP**: about 25 threads, with no event loop.
- **Legacy residue**: Jev router remnants, "dim" names in `docs/LINUX.md` and plans, a roadmap larger than what has shipped.

## Keep

- `docs/IPC_CONTRACT.md` and the marked-peer security model.
- The Quickshell surfaces.
- The replay, eval, label and gauntlet tooling and the latency-budget gate.
- Framing and the untrusted-data discipline.
- The audit log.
- The verified install and update flow.

## Competitors in context

- **HeyClicky** (heyclicky.com): closed, paid ($0 / $20 / $100 a month), macOS and Windows,
  from Humansongs, Inc.; `farzaa/clicky` was the open seed. It is already Wisp's stated
  behavioral reference (`ROADMAP.md`, `docs/research/heyclicky-features.md`).
  It is the meta product in this space.
- **Freefall** (`walidboulanouar/freefall`): MIT, about 8.0k stars, v0.2.0 on
  2026-12-15. It is pitched as the open alternative to OpenAI Skydive and does not
  mention HeyClicky. It is macOS only today, with Windows and Linux "in preview" per its
  release notes. The Wisp repo never mentions it. It is the open-source peer
  closest to Wisp, and the source to borrow from.
- **Other prior art already studied in-repo**: Clacky (`Raynan00/clacky`), omarchy-voice,
  hey-jarvis, UI-TARS desktop (`docs/plans/2026-10-27-feat-wisp-beat-competitors-plan.md`).

## Open questions for the plan

1. **Does the v1 label gate block the upgrade, or does the upgrade replace it?**
   It is 26% against a 60% target today.
2. **How much Rust?** One option is the prior "option C": a native Rust helper for
   capture, input, hotkey and IPC beside a Python brain. The other is a full Rust
   core that keeps the IPC contract and the QML shells.
3. **Freefall Linux preview overlap**: does Freefall's Linux preview target Hyprland or wlroots?
   If it does, does Wisp port its code, or contribute upstream and differentiate?
4. **`duketopceo/omarchy-wisp`**: is it a successor to, or a stale duplicate of, the
   generated mirror `duketopceo/wisp-plugin`? Nothing in the main repo references it.
5. **License direction**: Wisp is AGPL-3.0 and Freefall is MIT. Importing MIT
   code into AGPL is fine with attribution in `THIRD_PARTY_NOTICES.md`; the reverse
   (contributing upstream) means writing MIT code.
