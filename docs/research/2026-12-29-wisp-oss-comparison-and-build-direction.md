# Wisp against the Skydive-era open-source repos, and the build direction

Date: 2026-12-29. Working memo for the repo-direction reset. It restates facts already
recorded in `docs/research/2026-12-18-skydive-and-opensky.md`,
`docs/research/2026-12-15-freefall-deep-dive-and-borrow-matrix.md`, and
`docs/research/2026-12-skydive-control-bakeoff.md`. Nothing here was measured by the
author; every repo fact was read from the linked public source on 2026-12-29.

## 1. Where Wisp stands

Observable state on `master` at `3b2cc876`:

- Phase 0b control plan is almost merged (U1–U6, U12, U14, U15). Two units are open:
  engine arms (U13 failure census never produced) and the bakeoff itself.
- Bakeoff has not run. Its verdict gates the default engine (`wisp/config.py`
  still defaults to `v2`). The bakeoff note says "Status: not run yet"
  (`docs/research/2026-12-skydive-control-bakeoff.md`).
- The v1.0.0 gate is unmet: the owner-label eval sits far below the 60% bar.
  GitHub's latest stable release is `v0.9.0`; `v1.0.0-rc.5` is the newest
  prerelease.
- Wisp is AGPL-3.0 from this release cycle onward (README License section). Any
  third-party MIT/Apache code must stay compatible and attributed in
  `THIRD_PARTY_NOTICES.md`.

What Wisp has that none of the open-source wave ships as a complete package:

- A native Omarchy/Hyprland shell presence (`shell-plugin/`, Quickshell/QML bar
  widget, panel, composer, shader assets) rather than an Electron window.
- A local daemon (`wispd`, Python) with a Rust parity slice (`rs/wispd`) that
  mirrors the Python daemon's core logic.
- A browser extension with e2e tests, a macOS shell app, and a scene/golden
  snapshot harness for QML UI changes (`tests/qml/harness/scenes.json`).
- A live-owner gauntlet: repeated runs on real cases, verdict script
  (`scripts/gauntlet_verdict.py`), isolated session runner
  (`scripts/isolated_session.py`).
- Policy gate and confirmation flow with a pre-approved-window model.

What each open-source peer has that Wisp should not pretend to match yet:

| Repo | Stack / reach | Note (public source) |
|---|---|---|
| [freefall](https://github.com/walidboulanouar/freefall) | Python brain + Swift macOS, Rust Linux/Windows client | One-month-old; Linux client is a headless preview; Wayland paths never ran on real hardware. Wisp already absorbed the borrow matrix (PR #483). |
| [opensky](https://github.com/saadkamal/opensky) | Electron, macOS/Win/Linux, explicit Omarchy/Hyprland path (grim, wtype, wlrctl) | Closest direct competitor on Omarchy. Its [Linux doc](https://github.com/saadkamal/opensky/blob/main/docs/linux.md) documents the exact toolchain Wisp uses. |
| [DeskDive](https://github.com/lymvista/DeskDive) | Rust, Linux Wayland/Windows/macOS | Apache-2.0, ~6.9k stars on 2026-12-29. Rust core proof that a native stack can ship; stronger as a reference than as a fork target. |
| [TerpPilot](https://github.com/OnlyTerp/TerpPilot) | Python, Win11 first, early macOS | "Proof before done" is its headline idea; Wisp's shell-report and read-window proofs are the same move, with more plumbing. |
| [Doppio](https://github.com/bigai-nlco/Doppio) | Full-duplex voice | Different product surface; useful only as voice-loop reference. |
| [localdive](https://github.com/EschatiaLabs/localdive) | Early local-first agent | Early; watch, do not copy. |
| [NVIDIA/NOCA](https://github.com/NVIDIA/NOCA) | Go CLI + Python (Pydantic AI) agent, Apache-2.0 | Research framework for secure computer use. Paper: [arXiv 2612.29645](https://arxiv.org/abs/2612.29645). |

Skydive itself is closed and macOS/Windows only
([announcement](https://openai.com/index/meet-skydive/)). There is no open Skydive
to pull from; the open-source wave is what the earlier research compared against.

## 2. Direction: what to keep, what to change

### 2.1 Core stays Python, Rust stays the parity/verification core

Recommendation: do not rewrite the daemon in Rust now.

- The unsolved risk is behavior quality (eval 26% against a 60% gate), not speed.
  A rewrite spends months without touching that number.
- `rs/wispd` already holds a parity slice. Keep growing it only where the
  Python daemon is measurably wrong or too slow.
- Revisit after the bakeoff and the v1.0 gate. If the eval gap closes and the hot
  path still shows latency or flake, move the policy gate and the action planner to
  Rust behind the existing IPC contract.

### 2.2 UI: keep Quickshell/QML for Omarchy, spike Rune, do not bet on it

Recommendation: Quickshell/QML remains the shipping UI on Omarchy.

- Rune ([anomalyco/rune](https://github.com/anomalyco/rune), MIT, ~15.2k stars)
  is pre-1.0, consumed as a pinned git revision, and has no stable release channel.
  Its [`opencode-rune`](https://github.com/anomalyco/opencode-rune) client is an
  anomaly-ecosystem tool, not an Omarchy dependency.
- A Rune spike is worth one timeboxed experiment: render the composer panel from
  Rune headlessly and compare snapshots against the QML scenes. If it cannot match
  the existing panel's focus and shell integration, drop it without regret.
- Blood (`anomalyco/blood`, MIT) is pre-alpha with no registry. Do not write Wisp
  code in it; treat Rune's component model as the only usable piece.

### 2.3 Adopt NOCA's authority split, not its code

NOCA separates proposal from authority: the model proposes actions and completion
claims, a runtime outside the model decides what takes effect and when a task is
done ([paper](https://arxiv.org/html/2612.29645)). That matches the existing
deterministic-first rules in `AGENTS.md` §8.

Take these ideas, as design inputs:

1. Runtime authority over completion. Wisp's shell-report and read-window proofs
   read the result from the terminal or window itself, not from the model's
   claim. The gap is any path where a model's "done" is accepted without such
   a check.
2. Observation-bound GUI actions: bind each action to the frame or snapshot the
   model actually saw, and refuse on mismatch. Wisp's elementtable frame_seq is
   this idea; the read-window work (PR #506) needs it finished.
3. Sandboxed target: NOCA runs the agent inside an OpenShell sandbox. Wisp's
   pre-approved-window model is the analogue. CodeRabbit's finding on PR #506 is
   exactly an authority leak here: element presses inside any sandbox window were
   preapproved without running the confirmation policy. Treat that as blocking.

NOCA is Apache-2.0 and Wisp is AGPL-3.0, so code borrowing is license-compatible
one way; still prefer reimplementation over copy for a moving v0.0.x target.

### 2.4 Build our own libraries only at real seams

Rule: a library exists when Wisp owns the primitive and no upstream does it right.

Candidates, in priority order:

1. Action-policy core (proposal vs authority). In-tree. It is Wisp's differentiator.
2. Observation-bound element table / read window. In-tree.
3. QML scene/golden harness. Already in-tree; extend for any Rune spike.
4. Omarchy bar plugin bridge. Keep inside `shell-plugin/`; upstream Quickshell
   and Omarchy APIs move, so pin the plugin format, not a fork.

Do not build a renderer, a text stack, or a browser driver. Rune, Quickshell,
and Chromium already cover those.

## 3. Swarm review of stale code (when scheduled)

Scope should be the code that predates the Phase 0b control plan. Suggested units:

- `wisp/` engine v2 paths not touched since the v3 work landed.
- `rs/wispd` parity slice against the Python daemon (drift check).
- `shell-plugin/` QML for dead bindings and copy-table drift (`wisp/copy.py`
  versus `scripts/assets/gen_copy.py`).
- `browser-extension/` background and reconnect logic, given the restart-consent
  e2e flake.
- `test*` helpers that duplicate fixtures removed in U1–U6.

Split by directory, one reviewer per unit, with a mechanics reviewer for the gate.

## 4. UI/UX redesign direction

- One surface stays. The bar widget, panel, and composer are one system
  (`DESIGN-v2.md` is the spec).
- Redesign starts from the scene harness, not mockups. Every scene change lands
  with a golden update (`python scripts/ui/snap.py update --only <Scene>__<variant>`).
- User-visible strings come from `wisp/copy.py`; regenerate via
  `scripts/assets/gen_copy.py`.
- Order: audit existing scenes for dead controls first, then hierarchy and
  contrast, then motion. No new surface until the existing one is clean.

## 5. Base to build from

A branch is a clean base when all of these are true:

1. Phase 0b merged, including the bakeoff verdict recorded in
   `docs/research/2026-12-skydive-control-bakeoff.md`.
2. No open PR with a failing check; dependabot either green or closed.
3. PR #506's policy gap closed: element press gated like typing.
4. Engine default set from the bakeoff outcome, not from history.
5. `ROADMAP.md` resynced to `master`.
6. One A1-class doc parent (`docs/plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md`)
   reflecting what actually merged.

What would change this memo: the bakeoff failing on both arms, or evidence that the
Python daemon is the bottleneck to the v1 gate.
