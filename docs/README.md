# Wisp documentation

Canonical navigation for the public repo. Product direction lives in
[`ROADMAP.md`](../ROADMAP.md) at the repository root.

## Start here

| Document | Audience | What it covers |
|---|---|---|
| [`README.md`](../README.md) | Everyone | What Wisp is, install one-liner, surfaces, commands, privacy summary |
| [`ROADMAP.md`](../ROADMAP.md) | Contributors & reviewers | Phased plan, v1 gate, Linux / macOS / Windows stance |
| [`../INDEX.md`](../INDEX.md) | Contributors | Repo map: modules, runtime paths, CLI groups |
| [`INSTALL.md`](INSTALL.md) | Users & agents | Release install, `wispd install`, secrets, per-OS notes, [agent runbook](INSTALL.md#let-your-coding-agent-do-it) |
| [`TRUST.md`](TRUST.md) | Users | Every outside host, key holder, and control (generated; run `python3 scripts/gen_trust.py`) |

## Architecture & contracts

| Document | What it covers |
|---|---|
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Turn anatomy, data spine, invariants (framing, scratch roots, job index) |
| [`PIPELINE_STAGES.md`](PIPELINE_STAGES.md) | `stage_{capture,route,execute,speak}.py`, walkthrough kinds, background writer |
| [`IPC_CONTRACT.md`](IPC_CONTRACT.md) | Unix socket, `state.json`, additive versioning |
| [`CONFIG.md`](CONFIG.md) | Every `config.toml` section and key (must stay complete; enforced by tests) |
| [`CUA.md`](CUA.md) | Computer use: backends, safety, grounding, audit |
| [`BROWSER_LANE.md`](BROWSER_LANE.md) | Optional browser extension + native host |
| [`ISOLATED_SESSION.md`](ISOLATED_SESSION.md) | Hermetic Hyprland session for gauntlet and probes |
| [`EMBED.md`](EMBED.md) | Embedding Wisp status in other bar surfaces |

## Platform support

| Platform | Document | Stance |
|---|---|---|
| Linux (Omarchy / Hyprland) | [`LINUX.md`](LINUX.md) | Full app: daemon, Quickshell plugin, settings window, releases |
| macOS (Apple Silicon) | [`MACOS.md`](MACOS.md) | **Experimental** adapters + arm64 `.dmg` release job (not feature parity) |
| Windows | [`WINDOWS.md`](WINDOWS.md) | **Experimental** probe seams only (not a supported desktop port) |

## Operations & quality

| Document | What it covers |
|---|---|
| [`OPS.md`](OPS.md) | Daemon lifecycle, logs, common failures |
| [`RELEASING.md`](RELEASING.md) | Tags, artifacts, bootstrap, checksums |
| [`HOSTING.md`](HOSTING.md) | `site/`, `site-app/`, `site-3d/` builds and domains |
| [`DEV_MODE.md`](DEV_MODE.md) | `wispd dev`, task lists, A/B arms, drift |
| [`ACCURACY.md`](ACCURACY.md) | Eval gate, grounding bake-offs, label store |
| [`EVAL-DATA.md`](EVAL-DATA.md) | Fixtures and replay corpus |
| [`SCENARIOS.md`](SCENARIOS.md) | Scenario index for integration tests |
| [`MEDIA.md`](MEDIA.md) | README snapshots and demo recording harness |
| [`PRIVACY.md`](PRIVACY.md) | Listening modes, local data, opt-in reporting |
| [`COSTS.md`](COSTS.md) | Spend ledger and caps |
| [`GROWTH.md`](GROWTH.md) | Public growth snapshot (no PII) |

## Plans, research, and runbooks

| Location | Contents |
|---|---|
| [`plans/`](plans/) | Compound Engineering plans (`artifact_contract: ce-unified-plan/v1`). Child plans own unit detail; [`ROADMAP.md`](../ROADMAP.md) sequences them. |
| [`plans/units/`](plans/units/) | Historical per-unit plans (U2–U10 adapters, packaging, etc.) |
| [`research/`](research/README.md) | Spikes, competitor notes, gauntlet results (read-only history) |
| [`runbooks/`](runbooks/) | Operator procedures (e.g. [`label-gate.md`](runbooks/label-gate.md)) |
| [`solutions/`](solutions/) | Postmortems: logic errors, test failures, UI bugs |
| [`design/`](design/) | Design research corpus (references for `DESIGN-v2.md`) |
| [`qa/`](qa/) | Shipping checklists |
| [`archive/`](archive/) | Retired handoffs, brainstorms, and migration notes |
| [`outreach/`](outreach/omarchy.md) | Sourced marketplace drafts (linted by `tests/test_outreach_docs.py`) |

## Design

| Document | Role |
|---|---|
| [`../DESIGN-v2.md`](../DESIGN-v2.md) | Canonical UI spec: tokens, surfaces, motion, icons |
| [`../DESIGN.md`](../DESIGN.md) | Legacy v1 token YAML (still referenced by `site-3d/light`) |

## Governance

| Document | Role |
|---|---|
| [`../CONTRIBUTING.md`](../CONTRIBUTING.md) | Setup, tests, PR flow, DCO |
| [`../SECURITY.md`](../SECURITY.md) | Reporting vulnerabilities |
| [`../CODE_OF_CONDUCT.md`](../CODE_OF_CONDUCT.md) | Community standards |
| [`../CHANGELOG.md`](../CHANGELOG.md) | Released and unreleased user-visible changes |
| [`../AGENTS.md`](../AGENTS.md) | Rules for coding agents (install runbook, surface tests) |

## Doc lint

Active docs are checked against the live CLI and config surface:
`python -m unittest tests.test_docs_lint`. README media:
`python -m unittest tests.test_readme_media`.