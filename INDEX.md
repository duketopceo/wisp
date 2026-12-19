# Wisp — repository index

**Wisp** is a resident voice companion for **Linux (Omarchy/Hyprland)**: push-to-talk → speech → routing → answer, teach, dictate, or guarded computer use, with one shared state bus for every surface.

**Docs:** start at [`docs/README.md`](docs/README.md) · **Direction:** [`ROADMAP.md`](ROADMAP.md)

## Entry points

| Path | Role |
|---|---|
| `wispd` | Python CLI + daemon (`wisp/cli/` registry) |
| `wisp/` | Pipeline, tools, brain, policy, voice, learn |
| `rs/wispd/` | Rust parity core (frozen contract; same socket + state) |
| `shell-plugin/` | Omarchy Quickshell plugin (bar, overlay, Panel) |
| `shells/settings/` | Settings window (`wispd settings`) |

Top-level CLI groups (full tree: `wispd --help`): `daemon`, `status`, `stop`, `interrupt`, `trigger`, `watch`, `choice`, `doctor`, `health`, `latency`, `spend`, `binds`, `onboard`, `cua`, `task`, `memory`, `suggest`, `label`, `context`, `train`, `review`, `learn`, `skills`, `recipes`, `trace`, `eval`, `config`, `theme`, `batch`, `connect`, `sync`, `inventory`, `tui`, `completion`.

## Pipeline modules (`wisp/`)

| Module | Role |
|---|---|
| `pipeline.py` | Orchestrator: `run_listen`, cancel/error paths |
| `stage_capture.py` | Mic, STT, screenshot/window context |
| `stage_route.py` | Fast path + `router=act` (no decision-model hop) |
| `stage_execute.py` | Tools, act loop, agents, dictation |
| `stage_speak.py` | Stream + speak answers, close turn |
| `stage_ctx.py` | Per-turn context between stages |
| `act.py` | Bounded tool loop (`[agents] act_max_steps`, error caps) |
| `dictate.py` | Screen-aware dictation profiles |
| `config.py` | `config.toml` parser, paths, defaults |
| `ipc.py` | Unix-socket NDJSON server/client |
| `state.py` | `state.json` atomic writer / StateBus |
| `framing.py` | Outside-text fences for model prompts |
| `brain.py` | `[brain.*]` provider chain |
| `agents.py` | Background tasks + ACP runtime |
| `grounding.py` | Click target chain (`[ground] providers`) |
| `cua.py` / `cua_safety.py` | Computer-use driver + policy |
| `learn.py` / `trace.py` | Labels, eval, `trace.jsonl` |
| `tools/` | Desktop, system, social, MCP toolbelt |
| `cli/` | Command implementations |

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/PIPELINE_STAGES.md`](docs/PIPELINE_STAGES.md).

## Contracts

| Doc | Topic |
|---|---|
| [`docs/IPC_CONTRACT.md`](docs/IPC_CONTRACT.md) | Socket + `state.json` v1 |
| [`docs/CONFIG.md`](docs/CONFIG.md) | Every config key (test-enforced) |
| [`docs/CUA.md`](docs/CUA.md) | Pointer backends, safety, grounding |
| [`docs/TRUST.md`](docs/TRUST.md) | Outside hosts and keys (generated) |
| [`docs/INSTALL.md`](docs/INSTALL.md) | Install, update, agent runbook |

## Plans & history

| Location | Contents |
|---|---|
| [`docs/plans/`](docs/plans/) | CE plans (`ce-unified-plan/v1`) |
| [`docs/research/`](docs/research/README.md) | Spikes and measurements (historical) |
| [`docs/solutions/`](docs/solutions/) | Postmortems |
| [`docs/archive/`](docs/archive/) | Retired notes |

Plan crosswalk: [`ROADMAP.md`](ROADMAP.md). Unified backlog plan: `docs/plans/2026-10-04-0100-feat-wisp-unified-plan.md`.

## Runtime layout (on disk, not in git)

`~/.config/wisp/` · `config.toml`, `.env`, `mcp.json`  
`~/.local/share/wisp/` · session, labels, tasks, memory, skills  
`$XDG_RUNTIME_DIR/wisp/` · `state.json`, `wispd.sock`  
Daemon unit: `systemctl --user wispd` → `~/.local/opt/wisp/wispd`

## Platform

| OS | Doc | Stance |
|---|---|---|
| Linux / Hyprland | [`docs/LINUX.md`](docs/LINUX.md) | Full app |
| macOS arm64 | [`docs/MACOS.md`](docs/MACOS.md) | Experimental + `.dmg` job |
| Windows | [`docs/WINDOWS.md`](docs/WINDOWS.md) | Experimental probes only |

Design spec: [`DESIGN-v2.md`](DESIGN-v2.md).