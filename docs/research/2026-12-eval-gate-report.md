# U13 evaluation gate report

Date: 2026-12-29. Machine record:
[`2026-12-eval-gate.json`](2026-12-eval-gate.json). Gate:
`scripts/release/eval_gate.py`. Release workflow now runs this gate before
build, plugin, and publish jobs.

## Verdict

**REFUSED.** The gate exits 1 and the recorded reasons are:

- Provider routing is not pinned to an upstream host.
- The 30-case battery is author-derived, not owner-labelled.
- No 30-case current-master Wisp run is recorded.
- No 30-case OpenSky baseline is recorded.
- Wisp 0/0 did not beat OpenSky 0/0.

## Battery

`docs/dev-tasks/eval-gate.jsonl` has 30 runnable gauntlet cases, frozen
2026-12-29. SHA-256:
`30f6930a6a922ccc6b00b10a94ec14b482003036da7158e564acd99c5b690d9b`.
All are marked held-out and learnable false; skill seeds were removed. It was
derived from existing cases, not labelled task-by-task by the owner. Existing
owner labels under `~/.local/share/wisp/labels.jsonl` are 86 Sep-Nov records
for an older action set and cannot honestly be mapped to this battery.

## What is missing

- OpenSky baseline: inspected CLI at `bin/opensky-cli.js` (Node, OpenRouter
  key, default `openai/gpt-6.1-terra`, `--model` override). Dependencies were
  not installed and no isolated run was executed.
- Current-master Wisp run: not run. `menu-launcher-close` is live-only and
  must not run unattended. The isolated session is the required venue for the
  other 29 cases.
- Upstream provider pin: OpenRouter model slugs do not pin quantization or
  host.

## Validation

`python3 scripts/release/eval_gate.py docs/research/2026-12-eval-gate.json`
returned exit 1 with the refusal reasons above. Unit tests:
`python3 -m unittest tests.test_release_eval_gate -q` passed 8 tests.

So no Linux release is cut from this gate.
