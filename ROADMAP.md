# Wisp roadmap

**Artifact:** live board on `master` (Compound Engineering plan style).  
**Last synced:** 2026-12-25 from `master`.  
**Version on branch:** `1.0.0` in `pyproject.toml`; latest published prerelease `v1.0.0-rc.4`; GitHub **Latest** stable tag remains `v0.9.0` (RCs are prereleases).

## Goal capsule

- **Objective:** Ship **stable v1.0** on **Linux (Omarchy/Hyprland)** as a resident voice companion (answer, point, teach, dictate, background agents, guarded computer use). Skydive-style control that finishes tasks is the main goal. Then grow retention features without regressing the v1 gate. Deliver **experimental** **macOS** (Apple Silicon `.dmg`) and **Windows** (probe seams) artifacts without claiming full desktop parity.
- **Means:** Evidence-driven gates (`wispd eval`, clean-box `doctor`/`onboard`, owner-labelled turns), child CE plans in `docs/plans/` for unit detail, separate PRs with tests planned up front.
- **Stop conditions:** Re-plan if `wispd eval` after 50 labels names a different weakest turn kind than act; stop proxy/billing work if `docs/TRUST.md` cannot list every proxy host before code; do not tag `v1.0.0` until the verification contract below passes.
- **Execution profile:** Linux-first; `rs/` frozen; no decision model on routing; OpenRouter is the default hosted engine (BYOK); local models opt-in via `[local] enabled`.

## Product target

The Linux voice companion for any window and any user. Hold a key or double-tap Control, ask about the focused window, and Wisp answers from that window's text while pointing and drawing on the correct monitor. It teaches multi-step tasks, writes screen-aware dictation, and runs background agents whose results arrive as files. A stock install needs an OpenRouter key and a microphone. HeyClicky (macOS/Windows) is a **reference for placement and behaviour**, not for copying prompts or visuals.

### Fixed decisions

| Decision | Status | Choice |
|---|---|---|
| Hosted brain | Decided | OpenRouter default (`[brain] default`); coding agents via OpenCode (optional Codex/Claude Code) |
| Routing | Decided | `router = act` with regex `[brain] fast_path` in front; **no** Jev/pplx decision service on the routing path |
| Rust core | Decided | `rs/wispd/` frozen parity; Python `wispd` is the shipping daemon |
| Computer use | Decided | Comes first (Phase 0b, before v1.0); grounding chain `control,a11y,vlm,uitars` (saved configs may still name `jev`) |
| v1 gate | Decided | `wispd eval` over owner labels (`[eval] since = "2026-11-03"`, ≥50 turns, ≥60% right first time) |
| Domain | Pending | `wisp.observer` is the intended primary domain — **not yet shipped** (no verified DNS/HTTPS/bootstrap receipt) |
| Trial proxy | Deferred | Off until eval gate passes; BYOK stays default |

## Platform matrix

| Platform | Status | Deliverable | Doc |
|---|---|---|---|
| **Linux** · Omarchy / Hyprland | **Full app** | `wispd`, Quickshell plugin, settings window, systemd user unit, release archives | [`docs/LINUX.md`](docs/LINUX.md), [`docs/INSTALL.md`](docs/INSTALL.md) |
| **Linux** · other desktops | Stretch | wlroots, then GNOME/KDE, then X11 — after v1 | [`docs/research/2026-10-31-multi-os-prep.md`](docs/research/2026-10-31-multi-os-prep.md) |
| **macOS** · Apple Silicon | **Experimental** | arm64 `.dmg` from `mac-dmg` release job; adapters in `wisp/platform.py` | [`docs/MACOS.md`](docs/MACOS.md) |
| **Windows** | **Experimental** | Loopback IPC + command probes only; no installer or companion ship target for v1 | [`docs/WINDOWS.md`](docs/WINDOWS.md) |

## Area sequence (post-companion)

Each area has a CE child plan; land as separate PRs. "Lean HC" = HeyClicky placement/behaviour with Wisp's look.

| Area | Status | Notes |
|---|---|---|
| 1. Companion core | Shipped | `docs/plans/2026-11-08-1749-feat-wisp-companion-core-plan.md` (merged in #349, shipped in `v1.0.0-rc.3`) |
| 2. Hygiene & defaults | Open | `docs/plans/2026-11-08-1607-feat-wisp-linux-companion-rescope-plan.md` (direction merged in #348; units still open) |
| 3–4. Dictation + voice | Open | `docs/plans/2026-11-14-0100-feat-dictation-voice-uplift-plan.md` |
| 5, 7–8. Agents, memory, home | Open | `docs/plans/2026-11-14-0100-feat-agents-memory-home-plan.md` |
| 6, 11. Connectors + proxy spec | Open | `docs/plans/2026-11-14-0100-feat-connectors-proxy-bundle-plan.md` |
| 9. Engine / SDK | Deferred | Brainstorm after v1 |
| 10. Clicking / CUA polish | In progress | **Comes first.** `docs/plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md`; earlier work in `docs/plans/2026-11-07-1500-feat-wisp-v2-computer-use-plan.md` (partly shipped: #340 #341 #345 #347) |

Current order: Phase 0 and Phase 0b, the v1.0 tag, Phase 1b, then Phase 1 and Phase 2. Older sequencing: `docs/plans/2026-11-14-0200-feat-wisp-full-roadmap-plan.md`.

---

## Phase 0 — v1.0 verification gate (active)

**Goal:** Tag **`v1.0.0`** only after evidence, not RC momentum. Prereleases (`v1.0.0-rc.*`) do not waive this phase.

| Item | Status | Notes |
|---|---|---|
| Unit 0.1 — Owner gauntlet rerun | Open | Fresh gauntlet score on isolated Hyprland session after #307–#310 fixes |
| Unit 0.2 — Refusal / attempt behaviour (owner) | Open | Live desktop sign-off on close-the-gap U1 (#442) |
| Unit 0.3 — Latency receipt | Open | `wispd trace digest` on owner ultrawide after U2 (#445) |
| Unit 0.4 — Clean-box install | Open | `wispd onboard` and `wispd doctor` pass on clean Omarchy box (hosted keys only) |
| Unit 0.5 — Label gate (50+ @ 60%) | Open | `wispd eval` over ≥50 owner-labelled turns since 2026-11-03 (35 historical, 9 right first time / 26%) |
| Unit 0.6 — Tag stable v1.0.0 | Blocked | Requires Units 0.1–0.5 and Phase 0b |

### Unit 0.1 — Owner gauntlet rerun

- **Goal:** Fresh gauntlet score on the isolated Hyprland session after #307–#310 fixes.
- **Approach:** Run gauntlet in dev mode on isolated session; record next to `docs/research/2026-11-02-gauntlet-reruns.md`.
- **Depends on:** `docs/ISOLATED_SESSION.md`, sandbox `rsh` (`mkdir`/`touch` allowed per owner 2026-11-15).
- **Acceptance:** Result logged with date, model, and case list; no false "done" from stale screenshots (#389 rules stay on).
- **Verification:** Owner receipt in PR or issue; `wispd dev runs` artifacts attached.

### Unit 0.2 — Refusal / attempt behaviour (owner)

- **Goal:** Live desktop confirms close-the-gap U1 (#442): attempt safe work, retry, fallback; hard stops still ask.
- **Approach:** Varied real tasks across apps; compare to pre-#442 "I can't" transcripts in gate plan.
- **Depends on:** U1 merged; #392 live lookup for weather/news.
- **Acceptance:** Owner sign-off that refusal rate matches intent; hard stops (money, send, delete, credentials) still fail closed.
- **Verification:** Labelled turns + short owner note; **not** judged output alone.

### Unit 0.3 — Latency receipt

- **Goal:** Screenshot path stays within budget after U2 (#445).
- **Approach:** `wispd trace digest` on owner ultrawide; compare to `docs/research/2026-11-29-screenshot-time.md`.
- **Depends on:** #402 single encode + U2 luma fast path.
- **Acceptance:** Owner records before/after or confirms ~2.5 s improvement holds on their layout.
- **Verification:** Trace excerpt in gate thread.

### Unit 0.4 — Clean-box install

- **Goal:** `wispd onboard` and `wispd doctor` pass on a clean Omarchy box, hosted keys only.
- **Approach:** Fresh user or VM; follow `docs/INSTALL.md` release checklist.
- **Depends on:** Published Linux archive or pinned ref install.
- **Acceptance:** Both commands exit 0; plugin bind and one voice cycle.
- **Verification:** Paste doctor output; checklist in `docs/INSTALL.md`.

### Unit 0.5 — Label gate (50+ @ 60%)

- **Goal:** `wispd eval` passes `[eval] gate_rate` over ≥**50** labelled turns since **2026-11-03**.
- **Approach:** Real tasks; `wispd label walk`, bar thumbs, `wispd label set`; runbook `docs/runbooks/label-gate.md`.
- **Depends on:** U3 (#448); judge output **never** counts as owner label.
- **Acceptance:** `wispd eval` reports PASS for rate and count.
- **Verification:** `wispd eval --json` pasted at tag time.

### Unit 0.6 — Tag stable v1.0.0

- **Goal:** Git tag `v1.0.0` after 0.1–0.5 and Phase 0b.
- **Approach:** `docs/RELEASING.md`; GitHub release notes from `CHANGELOG.md`.
- **Depends on:** All owner gates above.
- **Acceptance:** Release workflow green; Linux artifacts + Omarchy plugin.
- **Verification:** Tag + install receipt on clean box.

**Current tally (historical, 2026-11-03):** 35 labelled turns, 9 right first time (26%). Most labels predate recent fixes — understates current rate. **Need ≥15 more owner labels** at gate threshold.

### v1.0 gate checklist

- [ ] Phase 0b (reliable control) is complete, and the engine choice is recorded.
- [ ] `wispd eval` ≥60% over ≥50 labelled turns (owner labels only).
- [ ] `wispd onboard` and `wispd doctor` pass clean-box (hosted keys only).
- [ ] Tag **`v1.0.0`**.

---

## Phase 0b — Reliable control (v1.0 gate)

**Goal:** Wisp finishes tasks, and says so only when the screen shows it. This phase blocks the v1.0 tag.

**Plan:** [`docs/plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md`](docs/plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md). The plan's unit IDs are in the notes. The failure census sets the order of Units 0b.3 to 0b.6.

| Item | Status | Notes |
|---|---|---|
| Unit 0b.1 — Engine arms in the gauntlet | Open | Plan U1; same cases and models on `v2` and `v3`, with a false-done count |
| Unit 0b.2 — Failure census | Open | Plan U13; owner runs both engines once per case |
| Unit 0b.3 — Selected and checked state on elements | Open | Plan U2 |
| Unit 0b.4 — Proof before done | Open | Plan U3; depends on Units 0b.3 and 0b.6 |
| Unit 0b.5 — Stale clicks after scroll and typing | Open | Plan U4 |
| Unit 0b.6 — Changed regions and no-progress stop | Open | Plan U5; depends on Unit 0b.5 |
| Unit 0b.7 — Engine choice | Open | Plan U6; `v3` becomes the default only if it passes the plan's R7 |

---

## Phase 1b — Skydive-class interaction parity (post-v1)

**Entry gate:** `wispd eval` at 60% or more over at least 50 labelled turns on the chosen engine. `wispd eval` filters by date, not engine, so use a controlled window: set `[eval] since` to a UTC time after the last engine change, do not change `[act] engine` during it, and restart it if you do.

**Plan:** [`docs/plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md`](docs/plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md), Phases 2 and 3. It starts right after the v1.0 gate, before Phase 1.

**Research:** [`docs/research/2026-12-18-skydive-and-opensky.md`](docs/research/2026-12-18-skydive-and-opensky.md). MIT and Apache-2.0 code may be reused where it fits, with its license and source commit in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). Nothing is taken from closed products.

**Goal:** Match perceived responsiveness and control of closed assistants while keeping Wisp's per-turn capture, policy tiers, and Linux-first surfaces.

| Item | Status | Notes |
|---|---|---|
| Unit 1b.5 — Early short commands | Planned | Plan U7 |
| Unit 1b.2 — Change-triggered screen capture | Planned | Plan U8 |
| Unit 1b.1 — Mid-action steering and takeover pause | Planned | Plan U9, U10 and U11 |
| Unit 1b.3 — Pointer speed, custom instructions | Deferred | After Units 1b.1, 1b.2 and 1b.5; double-Esc dropped |
| Unit 1b.4 — Safety and privacy docs (assistant-class) | Deferred | After Units 1b.1, 1b.2 and 1b.5 |

### Unit 1b.5 — Early short commands

- **Goal:** A complete short command starts before the normal end-of-speech wait.
- **Plan:** U7.
- **Verification:** Owner traces show an earlier start and no double dispatch.

### Unit 1b.2 — Change-triggered screen capture

- **Goal:** Fewer redundant full screenshots when the screen, focus and title have not changed.
- **Plan:** U8.
- **Verification:** Trace shows skipped captures; no regression on gauntlet cases that need fresh pixels.

### Unit 1b.1 — Mid-action steering and takeover pause

- **Goal:** Real input pauses a running task, and speech can correct it without starting over.
- **Plan:** U9, U10 and U11.
- **Verification:** Owner pauses, corrects, resumes and stops a real task on Omarchy.

### Unit 1b.3 — Pointer speed, custom instructions

- **Goal:** User-tunable pointer motion speed, and a persistent custom instructions block.
- **Approach:** `[pointer]` speed key; `[agent]` or memory file for the instruction preamble.
- **Dropped:** double-Esc. One Esc already stops a running task, and plan U11 adds the paused case.
- **Acceptance:** Speed changes visible in guide/drive; instructions appear in `wispd context`.
- **Verification:** Config lint; manual receipt.

### Unit 1b.4 — Safety and privacy docs (assistant-class)

- **Goal:** One obvious path for reviewers: what is sent, when, and how to stop.
- **Approach:** Expand `docs/PRIVACY.md` + README trust links; optional “Skydive comparison” table; keep `docs/TRUST.md` generated.
- **Depends on:** `scripts/gen_trust.py`.
- **Acceptance:** `tests/test_trust.py` green; research note linked from `docs/README.md`.
- **Verification:** `python3 scripts/gen_trust.py --check`; docs lint.

**Follow-up:** Detailed Freefall UI/voice notes from branch `feat/freefall-uplift` feed Units 1b.1 to 1b.3; track [OpenSky linux.md](https://github.com/saadkamal/opensky/blob/main/docs/linux.md) for Hyprland competitor drift only.

---

## Phase 1 — Post-v1 product areas

These units start after Phase 1b. Execute in area order (table above). Each phase links a CE plan; units inside those plans own file-level detail.

| Item | Status | Notes |
|---|---|---|
| Unit 1.1 — Dictation + voice uplift | Open | `docs/plans/2026-11-14-0100-feat-dictation-voice-uplift-plan.md` |
| Unit 1.2 — Agents, memory, home | Open | `docs/plans/2026-11-14-0100-feat-agents-memory-home-plan.md` |
| Unit 1.3 — Connectors + proxy decision | Open | `docs/plans/2026-11-14-0100-feat-connectors-proxy-bundle-plan.md` |
| Unit 1.4 — Grounding post-training | In progress | `docs/plans/2026-11-01-1139-feat-wisp-grounding-posttrain-plan.md` (U1–U3 done in #295) |
| Unit 1.5 — UI overhaul remainder | In progress | `docs/plans/2026-10-31-1754-feat-wisp-ui-overhaul-plan.md` (U1–U5 merged; U6–U8 superseded by one-surface #422–#431; U9–U10 open) |

### Unit 1.1 — Dictation + voice uplift

- **Goal:** Screen-aware compose, correction window, talk-back voice quality.
- **Plan:** `docs/plans/2026-11-14-0100-feat-dictation-voice-uplift-plan.md`.
- **Verification:** Unit tests + 10-turn voice eval script; no regression in `tests/test_dictate.py`.

### Unit 1.2 — Agents, memory, home

- **Goal:** Named agents, run index, suggestions feed, unified home surface.
- **Plan:** `docs/plans/2026-11-14-0100-feat-agents-memory-home-plan.md`.
- **Verification:** U1–U4 tests; isolated-session overlay check for agent cards.

### Unit 1.3 — Connectors + proxy decision

- **Goal:** Gmail/Calendar/Drive/Notion/Linear slice; custom MCP registry; proxy **spec only** until TRUST complete.
- **Plan:** `docs/plans/2026-11-14-0100-feat-connectors-proxy-bundle-plan.md`.
- **Verification:** Connector tests; `python3 scripts/gen_trust.py` + `tests/test_trust.py` before billing code.

### Unit 1.4 — Grounding post-training

- **Goal:** Measurement-led click accuracy; switching default model is a **separate** decision.
- **Plan:** `docs/plans/2026-11-01-1139-feat-wisp-grounding-posttrain-plan.md` (U1–U3 done in #295).
- **Verification:** Held-out probe + `docs/ACCURACY.md` update.

### Unit 1.5 — UI overhaul remainder

- **Goal:** TUI + CLI output polish (one-surface plan **complete** #422–#431).
- **Plan:** `docs/plans/2026-10-31-1754-feat-wisp-ui-overhaul-plan.md` (U9–U10), terminal plan.
- **Verification:** Golden CLI help + `tests/test_tui_render.py`.

---

## Phase 2 — Cross-platform artifacts

| Item | Status | Notes |
|---|---|---|
| Unit 2.1 — macOS arm64 DMG (release artifact) | In progress | New work waits for Phase 1b; job fixed in #447/#449; signing credentials and live Mac checks are owner gates |
| Unit 2.2 — Windows probes → product | Deferred | No v1 release claim; `docs/WINDOWS.md` stays experimental |
| Unit 2.3 — Multi-OS parity | Parked | Revisit full ports after Linux v1 gate |

### Unit 2.1 — macOS arm64 DMG (release artifact)

- **Goal:** Signed/notarized `.dmg` on every release that runs `mac-dmg`.
- **Plan:** `docs/plans/2026-11-23-0014-feat-wisp-macos-arm64-dmg-plan.md`.
- **Status:** Job fixed in #447/#449; **owner gates:** signing credentials, live Mac permission checks.
- **Verification:** `tests/test_macos_dmg.py`, `tests/test_macos_workflow.py`; real Mac install receipt.
- **Not claimed:** Feature parity with Linux; native hotkey/companion integration.

### Unit 2.2 — Windows probes → product (deferred)

- **Goal:** No v1 release claim; keep adapters honest in docs.
- **Approach:** `WISP_OS=windows` tests only until a dedicated plan exists.
- **Verification:** `tests/test_platform.py`, `tests/test_ipc_tcp.py`; `docs/WINDOWS.md` stays **experimental**.

### Unit 2.3 — Multi-OS parity (parked)

- **Goal:** Revisit full ports after Linux v1 gate.
- **Research:** `docs/research/2026-10-31-multi-os-prep.md`.

---

## Phase 3 — Site, bootstrap, and domain (unverified)

| Item | Status | Notes |
|---|---|---|
| Public homepage + one-line bootstrap at `wisp.observer` | Blocked | **Not yet shipped.** Needs authenticated DNS, HTTPS, artifact checks, and install-command receipt (`docs/HOSTING.md`, `docs/RELEASING.md`) |

- **Not claimed:** Release checksums alone are not a signing trust root; no signed-bootstrap claim without independent signing story.

---

## Shipped (condensed)

Major milestones already on `master` (see `CHANGELOG.md` for detail):

- [x] **Core:** OpenRouter defaults, act router (Jev routing removed #284), staged pipeline W30, IPC v1, verified install/update, one-surface UI (#422–#431), framing + job memory (#387), close-the-gap U1–U3 (#442, #445, #448).
- [x] **Surfaces:** Bar mark + live pill, companion overlay (pill, bubble, cursor buddy), Panel + settings window, embed contract (`docs/EMBED.md`).
- [x] **Agents:** ACP/OpenCode background agents (#241), MCP bridge, fail-closed permissions.
- [x] **Voice:** Groq Orpheus TTS with espeak fallback; streaming STT + barge-in.
- [x] **Safety:** CUA policy tiers, denylist, audit log, gauntlet + isolated session (#295), drawing geometry bounds and prompt-bound spoken answers (#462).
- [x] **Quality:** Hermetic unit suite, QML snapshot goldens, docs lint (`tests/test_docs_lint.py`), TRUST generation, CI workflow tightening (#481), public docs reorganization (#482).

Full narrative history: `docs/plans/` and prior ROADMAP revisions in git history.

---

## Open decisions (resolved unless noted)

| Topic | Status | Decision |
|---|---|---|
| Gauntlet sandbox shell | Decided | **2026-11-15:** `rsh` allows `mkdir`/`touch` in sandbox only |
| Default grounding chain | Decided | **2026-11-15:** `jev` out of default providers; may return as classifier, not click finder |
| Click finder default | Decided | **2026-11-03 owner:** Hosted models for speed; local when fast enough (see gate plan research) |
| Clacky extras | Open | Recommend drop journaled organize + deferred auth for v1 |

---

## Not doing (v1)

- Local-first defaults or silent promotion of local models.
- Model training/distillation in the installable app (removed stack stays gone).
- Supported **full** Windows desktop port for v1; macOS `.dmg` is an artifact, not parity.
- A routing decision model (Jev/pplx) in front of act.
- Publishing third-party prompt text (e.g. HeyClicky) into the repo.

---

## Verification contract (repo)

```sh
python -m unittest tests.test_docs_lint tests.test_shipping_claims -q
python -m unittest discover -s tests -q   # full suite before release
python3 scripts/gen_trust.py --check      # TRUST.md matches code
```

Documentation index: [`docs/README.md`](docs/README.md).
