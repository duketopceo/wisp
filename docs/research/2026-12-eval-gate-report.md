# U13 evaluation gate report

Date: 2026-12-29. Machine record:
[`2026-12-eval-gate.json`](2026-12-eval-gate.json). Gate:
`scripts/release/eval_gate.py`. Release workflow runs this gate before build,
plugin, and publish jobs. Repository:
[duketopceo/wisp](https://github.com/duketopceo/wisp).

## Verdict

**PASSED: owner review complete.** The performance thresholds pass, and the
owner approved all 30 task definitions as owner-labelled on 2026-12-29. The
gate exits 0:

```text
eval gate: PASSED Wisp 24/30 vs opensky 9/30; false done 0
```

Release packaging may proceed from this record. The battery was derived from
existing gauntlet tasks. The owner reviewed the 30-task packet directly; existing
labels under `~/.local/share/wisp/labels.jsonl` are 86 turn feedback records for
an older action set and were not mapped to these task IDs.

## Per-arm results

Same 30-case battery, one repeat, `google/gemini-3.5-flash-lite` on OpenRouter.
Routing was pinned to `Google AI Studio` with `allow_fallbacks=false`, as
documented for [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection).

| Arm | First-try pass | False done | Model calls | Spend | Run |
|---|---:|---:|---:|---:|---|
| Wisp v3 | 24/30 (80%) | 0 | not recorded in report | $0.1479 | `gauntlet-20261229-173056` |
| [OpenSky v0.9.20](https://github.com/saadkamal/opensky/releases/tag/v0.9.20) | 9/30 (30%) | 1 | 51 | $0.0430857 | `opensky-20261229-175139` |

Raw records are committed:

- [`2026-12-eval-gate-wisp-rows.jsonl`](2026-12-eval-gate-wisp-rows.jsonl) —
  SHA-256 `17ca4d72139a2de9a05bf0569db306d0f7708b653de6b1b8cb97e733664d2a23`.
- [`2026-12-eval-gate-opensky-rows.jsonl`](2026-12-eval-gate-opensky-rows.jsonl) —
  SHA-256 `40c140e7dc160ce92e5a9ebe57dc73261a0da024e4a7ccddf3fb823bf50ab6a6`.

Both row sets contain 30 unique cases, `n: 1`, `rep: 1`, and match the battery's
per-case `case_sha256` values. OpenSky rows record provider `Google AI Studio`
on every model call and zero proxy mismatches.

Wisp ran in an isolated Omarchy session on `omarchy-max` at revision
`384eaadd846f102b7f5e9847bc2819a2642b5ff1`. Its `run.json` records that commit,
`repeats: 1`, terminal `foot`, and browser proof `--force-renderer-accessibility`.
Wisp failed six cases, all admitted failures with `false_done: false`:

- `browser-settings-page`
- `browser-downloads-settings`
- `files-open-deep-folder`
- `files-rename-folder`
- `windows-focus-browser`
- `windows-move-other-monitor`

The new `terminal-count-words` task passed, and `windows-resize` passed with the
narrower-geometry check. Wisp's click contract reports 26 of 26 checked clicks
would be refused in live use, seven with an empty element table and zero
unknown.

OpenSky ran on the same isolated desktop with harness revision
`be11622e` (a settle-wait fix in the OpenSky-only runner). It passed 9 of 30
cases: all nine terminal cases (`terminal-list-files`, `terminal-read-file`,
`terminal-where-am-i`, `terminal-count-lines`, `terminal-create-file`,
`terminal-count-words`, `terminal-make-dir`, `terminal-grep-word`,
`terminal-show-top-lines`).

OpenSky's one false done case was `windows-move-other-monitor`: it exited 0 and
claimed done while the window stayed on monitor 1. Most browser and file cases
paused on `The target changed. Ask again.` or `You took control`, not on a
harness crash. `files-open-second-folder` failed with `Could not open the videos
folder.`, and `windows-resize` failed with `Unsupported shortcut`.

## Battery

`docs/dev-tasks/eval-gate.jsonl` has 30 isolated-compatible cases, all marked
held-out and not learnable. SHA-256:
`16281728cf0f9f796078961c5f29de9a6682d84b229207d9352e7d742e0233f3`. Two
live-only menu cases were replaced with `terminal-create-file` and
`terminal-move-file`; after review `terminal-move-file` became
`terminal-count-words`, because the isolated terminal allowlist refuses `mv`
and `rename`. The battery is author-derived; the owner reviewed and approved all
30 task definitions as owner-labelled on 2026-12-29.

After review, two checks were strengthened so the task goal and check agree:

- `files-go-up` now requires title `^photos$`; the initial `workspace` title no
  longer passes.
- `windows-resize` now requires narrower geometry through the `direction:
  narrower` check, rather than accepting any size change.

Earlier pre-fix records are not used here.

## Limitations

- **Wisp click contract:** the runner report says 26 of 26 checked clicks would
  be refused in live use, seven with an empty element table. Isolated task
  success may not transfer to live use.
- **OpenSky enforcement:** OpenSky has no provider-preference flag, so a
  localhost proxy injected the provider order and disabled fallbacks. All 51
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
  report did not record provider-confirmation headers or a per-call provider
  ledger like the OpenSky proxy. Verification rests on the submitted profile
  and OpenRouter routing behavior.
- **Isolation:** results cover an isolated Hyprland session on `omarchy-max`, not
  live owner desktop use. An earlier OpenSky rerun was discarded because stale
  eval windows on the shared isolated workspace split the tiling. The recorded
  run followed clearing those stale windows and moving an unrelated
  isolated-session browser to another workspace; the harness does not auto-clean
  unrelated windows.

## Validation

```text
$ python3 -m unittest tests.test_gauntlet_driver tests.test_gauntlet_cases tests.test_gauntlet_opensky tests.test_release_eval_gate tests.test_adapters tests.test_gauntlet_terminal tests.test_linux_only_release -q
Ran 149 tests in 20.730s
OK

$ python3 scripts/release/eval_gate.py docs/research/2026-12-eval-gate.json
eval gate: PASSED Wisp 24/30 vs opensky 9/30; false done 0
(exit 0)
```
