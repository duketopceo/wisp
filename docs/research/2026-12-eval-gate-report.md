# U13 evaluation gate report

Date: 2026-12-29. Machine record:
[`2026-12-eval-gate.json`](2026-12-eval-gate.json). Gate:
`scripts/release/eval_gate.py`. Release workflow runs this gate before build,
plugin, and publish jobs. Repository:
[duketopceo/wisp](https://github.com/duketopceo/wisp).

## Verdict

**REFUSED: owner labelling is missing.** The performance thresholds pass, but
the gate exits 1 with one error:

- `task set must be owner-labelled`

No Linux release is cut from this record. The battery was derived from existing
gauntlet tasks; the owner has not reviewed and signed off each task. Existing
labels under `~/.local/share/wisp/labels.jsonl` are 86 turn feedback records for
an older action set and cannot be mapped honestly to these task IDs.

## Per-arm results

Same 30-case battery, one repeat, `google/gemini-3.5-flash-lite` on OpenRouter.
Routing was pinned to `Google AI Studio` with `allow_fallbacks=false`, as
documented for [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection).

| Arm | First-try pass | False done | Model calls | Spend | Run |
|---|---:|---:|---:|---:|---|
| Wisp v3 | 27/30 (90%) | 0 | not recorded in summary | $0.1749 | `gauntlet-20261229-095334` |
| [OpenSky v0.9.20](https://github.com/saadkamal/opensky/releases/tag/v0.9.20) | 2/30 (6.7%) | 1 | 50 | $0.0433488 | `opensky-20261229-094903` |

Raw records are committed:

- [`2026-12-eval-gate-wisp-rows.jsonl`](2026-12-eval-gate-wisp-rows.jsonl) —
  SHA-256 `c7f0674bef73e6031e5c4550712d2c0368fe3d9efe3f7b395602396eb53f893e`.
- [`2026-12-eval-gate-opensky-rows.jsonl`](2026-12-eval-gate-opensky-rows.jsonl) —
  SHA-256 `2da8b580f5be015ae818036bb7dc83950b76a33722693004971c38b5a4757615`.

Wisp ran in an isolated Omarchy session on `omarchy-max` at revision
`a38e6e1ffd7f0a5a9aa07eba15fea0040a24e060`. Its `run.json` records that commit,
`repeats: 1`, terminal `foot`, and browser proof `--force-renderer-accessibility`.
Wisp failed three cases, all admitted failures with `false_done: false`:

- `terminal-move-file` — aborted at the 6-turn cap.
- `files-open-deep-folder` — aborted at the 6-turn cap.
- `windows-move-other-monitor` — key was refused; result was described as unproven.

OpenSky's one false done was `windows-move-other-monitor`: the window stayed on
monitor 1 while the run claimed success. Most OpenSky browser and terminal
attempts stopped on safety or target-changed messages, not on a harness crash.

## Battery

`docs/dev-tasks/eval-gate.jsonl` has 30 isolated-compatible cases, all marked
held-out and not learnable. SHA-256:
`b57d2ac15f258d280ae002d7c74cda8664acf9e3c8f6878c4d37fc3c2f7785d2`. Two
live-only menu cases were replaced with `terminal-create-file` and
`terminal-move-file`. The battery is author-derived, not owner-labelled.

## Limitations

- **Owner label:** the only gate refusal. The owner must review the 30 task IDs,
  goals, and checks before `owner_labelled` can be set true.
- **Wisp click contract:** the runner report says 20 of 20 checked clicks would
  be refused in live use, two with an empty element table. Isolated task success
  may not transfer to live use.
- **OpenSky enforcement:** OpenSky has no provider-preference flag, so a
  localhost proxy injected the provider order and disabled fallbacks. Its proxy
  log recorded zero provider mismatches. A `hyprctl` view shim exposed one
  output and a PTY responder answered approval prompts. These compatibility
  shims are not present in normal desktop use.
- **Wisp upstream evidence:** the Wisp run's profile pinned routing, but its
  summary did not record provider-confirmation headers or a per-call provider
  ledger like the OpenSky proxy. Verification rests on the submitted profile
  and OpenRouter routing behavior.
- **Isolation:** results cover an isolated Hyprland session on Omarchy, not
  live owner desktop use.

## Validation

```text
$ python3 -m unittest tests.test_gauntlet_opensky tests.test_release_eval_gate tests.test_adapters -q
Ran 22 tests in 2.432s
OK

$ python3 scripts/release/eval_gate.py docs/research/2026-12-eval-gate.json
eval gate: REFUSED
- task set must be owner-labelled
(exit 1)
```
