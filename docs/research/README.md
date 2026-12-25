# Research notes

Historical spikes and measurements. These files are **not** kept in sync with
`master`; they record what was tried, measured, or decided at a point in time.
For current direction, read [`ROADMAP.md`](../../ROADMAP.md).

## Index

### Competitors & landscape (2026-10 – 2026-12)

| File | Topic |
|---|---|
| [`2026-12-18-skydive-and-opensky.md`](2026-12-18-skydive-and-opensky.md) | OpenAI Skydive (Dec 2026), OSS wave (Freefall, OpenSky, DeskDive, TerpPilot, …), reuse rule, Wisp takeaways |
| [`2026-12-15-wisp-deep-dive-pre-freefall.md`](2026-12-15-wisp-deep-dive-pre-freefall.md) | Wisp architecture snapshot before the Freefall uplift |
| [`2026-12-15-freefall-deep-dive-and-borrow-matrix.md`](2026-12-15-freefall-deep-dive-and-borrow-matrix.md) | Freefall v0.2.0 borrow matrix (`BM<N>` rows for uplift plan U1–U20) |
| [`2026-12-openrouter-sdk-spike.md`](2026-12-openrouter-sdk-spike.md) | OpenRouter official SDK spike (U20 transport) |
| [`2026-10-25-wisp-state.md`](2026-10-25-wisp-state.md) | Repo state snapshot |
| [`2026-10-25-clacky-teardown.md`](2026-10-25-clacky-teardown.md) | Clacky cursor buddy reference |
| [`2026-10-25-clicky-verify.md`](2026-10-25-clicky-verify.md) | HeyClicky behaviour verification |
| [`2026-10-25-agent-native.md`](2026-10-25-agent-native.md) | Agent-native desktop patterns |
| [`heyclicky-features.md`](heyclicky-features.md) | Feature parity checklist |

### Spikes (2026-10 – 2026-11)

| File | Topic |
|---|---|
| [`2026-10-28-acp-launch-spike.md`](2026-10-28-acp-launch-spike.md) | ACP / OpenCode launch |
| [`2026-10-28-lfm-local-spike.md`](2026-10-28-lfm-local-spike.md) | Local LFM-VL grounding |
| [`2026-10-31-multi-os-prep.md`](2026-10-31-multi-os-prep.md) | macOS/Windows prep (parked until v1) |
| [`2026-11-05-click-observation-spike.md`](2026-11-05-click-observation-spike.md) | Click observation |
| [`2026-11-05-voice-provider-evaluation.md`](2026-11-05-voice-provider-evaluation.md) | TTS provider eval |
| [`2026-11-29-screenshot-time.md`](2026-11-29-screenshot-time.md) | Screenshot latency (U2 close-the-gap) |

### Gauntlet & accuracy

| File | Topic |
|---|---|
| [`2026-11-02-gauntlet-reruns.md`](2026-11-02-gauntlet-reruns.md) | Gauntlet tuning reruns |
| [`2026-11-08-gauntlet-hermetic.md`](2026-11-08-gauntlet-hermetic.md) | Hermetic gauntlet environment |
| [`2026-11-gauntlet-results.md`](2026-11-gauntlet-results.md) | Aggregated gauntlet results |
| [`2026-12-skydive-control-bakeoff.md`](2026-12-skydive-control-bakeoff.md) | Act engine v2 against v3: runbook, not run yet |

### App skills & CUA tooling

| File | Topic |
|---|---|
| [`app-skill-format.md`](app-skill-format.md) | `SKILL.md` frontmatter contract |
| [`app-skill-targets.md`](app-skill-targets.md) | App skill coverage targets |
| [`cua-bench-eval.md`](cua-bench-eval.md) | CUA benchmark notes |
| [`cua-browser-tools.md`](cua-browser-tools.md) | Browser tool catalog |
| [`cua-recording-verify.md`](cua-recording-verify.md) | Recording verification |
| [`cua-sessions-cursor.md`](cua-sessions-cursor.md) | Cursor / session notes |
| [`cua-tool-catalog.md`](cua-tool-catalog.md) | Tool catalog research |
| [`cube-parallel-arena.md`](cube-parallel-arena.md) | Parallel training arena (retired stack) |
| [`skill-corpus-sources.md`](skill-corpus-sources.md) | Skill corpus provenance |

### Evidence & gates

| File | Topic |
|---|---|
| [`2026-10-16-rea-evidence-and-reconstruction-gate.md`](2026-10-16-rea-evidence-and-reconstruction-gate.md) | Evidence/reconstruction gate |

**Notes:**

- [`heyclicky-features.md`](heyclicky-features.md) describes a third-party product for parity analysis only; Wisp does not copy third-party prompt text into the repo.
- Uplift implementation plan: [`../plans/2026-12-15-2300-feat-wisp-freefall-uplift-plan.md`](../plans/2026-12-15-2300-feat-wisp-freefall-uplift-plan.md) (landed on `feat/freefall-uplift` / PR #483).