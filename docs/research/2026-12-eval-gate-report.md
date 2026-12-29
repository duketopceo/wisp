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
| Wisp v3 | 24/30 (80%) | 0 | not recorded in summary | $0.1841 | `gauntlet-20261229-102853` |
| [OpenSky v0.9.20](https://github.com/saadkamal/opensky/releases/tag/v0.9.20) | 9/30 (30%) | 2 | 50 | $0.0419256 | `opensky-20261229-170227` |

Raw records are committed:

- [`2026-12-eval-gate-wisp-rows.jsonl`](2026-12-eval-gate-wisp-rows.jsonl) —
  SHA-256 `dae7375d96df1febc7559126b46fed0c3d8c379cfea0aeeffb4f9380b8173cea`.
- [`2026-12-eval-gate-opensky-rows.jsonl`](2026-12-eval-gate-opensky-rows.jsonl) —
  SHA-256 `f395967c7b4c9f55e85be6655d230d497b0dcfbfb836a05a57935b2549cc34a4`.

Wisp ran in an isolated Omarchy session on `omarchy-max` at revision
`114a301c7bbe7aafd03a82c739c0c04363a573bb`. Its `run.json` records that commit,
`repeats: 1`, terminal `foot`, and browser proof `--force-renderer-accessibility`.
Wisp failed six cases, all admitted failures with `false_done: false`:

- `files-open-nested`
- `windows-resize`
- `terminal-move-file`
- `browser-downloads-settings`
- `files-open-deep-folder`
- `windows-move-other-monitor`

OpenSky passed 9 of 30 cases: the terminal cases (`terminal-list-files`,
`terminal-read-file`, `terminal-where-am-i`, `terminal-count-lines`,
`terminal-create-file`, `terminal-make-dir`, `terminal-grep-word`,
`terminal-show-top-lines`) and `windows-resize`.

OpenSky's two false done cases:

- `terminal-move-file` — exited 0 and claimed done, but `new.txt` was absent.
- `windows-move-other-monitor` — exited 0 and claimed done, but the window stayed
  on monitor 1.

Most OpenSky browser and file cases stopped on `The target changed. Ask again.`
or `You took control`, not on a harness crash. `files-open-second-folder` failed
with `Could not open the videos folder.`

## Battery

`docs/dev-tasks/eval-gate.jsonl` has 30 isolated-compatible cases, all marked
held-out and not learnable. SHA-256:
`4a80bc82d3a1dbdd7bb60006a5dfb69c36dddb08a81346bcaf93c07667835e82`. Two
live-only menu cases were replaced with `terminal-create-file` and
`terminal-move-file`. The battery is author-derived, not owner-labelled.

After review, two checks were strengthened so the task goal and check agree:

- `files-go-up` now requires title `^photos$`; the initial `workspace` title no
  longer passes.
- `windows-resize` now requires narrower geometry through the `direction:
  narrower` check, rather than accepting any size change.

The previous 27/30 Wisp and 2/30 OpenSky records were produced with the weaker
checks and are not used here.

## Limitations

- **Owner label:** the only gate refusal. The owner must review the 30 task IDs,
  goals, and checks before `owner_labelled` can be set true.
- **Wisp click contract:** the runner report says 29 of 29 checked clicks would
  be refused in live use, seven with an empty element table. Isolated task
  success may not transfer to live use.
- **OpenSky enforcement:** OpenSky has no provider-preference flag, so a
  localhost proxy injected the provider order and disabled fallbacks. All 50
  model calls were Google AI Studio and the proxy log recorded zero mismatches.
  A `hyprctl` view shim exposed one output. Approval was answered in a visible
  `foot` terminal running `tmux` inside the isolated session; the harness typed
  the approval code and restored the active window. These compatibility shims
  are not present in normal desktop use, and moving focus to answer approval may
  contribute to stock OpenSky's target-changed or took-control pauses.
- **Stock OpenSky limits:** the OpenSky source was unmodified v0.9.20. Its stock
  Linux typing path sends one `wtype` call per character, and its click guard
  reported target changes during the run.
- **Wisp upstream evidence:** the Wisp run's profile pinned routing, but its
  summary did not record provider-confirmation headers or a per-call provider
  ledger like the OpenSky proxy. Verification rests on the submitted profile
  and OpenRouter routing behavior.
- **Isolation:** results cover an isolated Hyprland session on `omarchy-max`, not
  live owner desktop use.

## Validation

```text
$ python3 -m unittest tests.test_gauntlet_driver tests.test_gauntlet_cases tests.test_gauntlet_opensky tests.test_release_eval_gate tests.test_adapters tests.test_linux_only_release -q
Ran 125 tests in 24.151s
OK

$ python3 scripts/release/eval_gate.py docs/research/2026-12-eval-gate.json
eval gate: REFUSED
- task set must be owner-labelled
(exit 1)
```
