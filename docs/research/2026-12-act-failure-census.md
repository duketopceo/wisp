# U0 act failure census

Source runs: isolated `gauntlet-20261229-072651` and live
`gauntlet-20261229-090007`, commit
`5fe539677c7ba3a5a2ec171337998d3e6ce90632`, dated 2026-12-29.
Task file: `docs/dev-tasks/gauntlet.jsonl` (SHA-256
`159a69329a9dbc23f310efca115fbcbe2bb4d96ca5c65d380e1692fc2463f94e`).
Brain model: `openrouter:google/gemini-3.5-flash-lite`; upstream not pinned.
Scored rows: 180 (17 isolated held-out cases plus 1 live case, 2 arms, 5
repeats). Failures: 40. Unscored walkthrough and second-attempt rows are
excluded, matching the report.

## Failure classes

| Class | Count |
|---|---:|
| Stopped: gauntlet refused super/alt chords | 11 |
| Incomplete: aborted at max steps | 6 |
| Acted, but the check failed | 6 |
| Stopped: no sandbox window | 5 |
| Incomplete: aborted at max turns | 4 |
| Incomplete: unproven | 4 |
| Stopped: user cancelled | 2 |
| Incomplete: repeated `type_text` skip | 1 |
| Stopped: sandbox focused-window check | 1 |

By arm: v2 had 16 failures (6 max steps, 5 wrong claim, 4 no sandbox window,
1 cancelled). v3 had 24 (11 refused chords, 4 max turns, 4 unproven, 1 wrong
claim, 1 repeated skip, 1 focused-window refusal, 1 no sandbox window, 1
cancelled).

## Reading

- The largest v3 loss is harness policy: super/alt chords are refused because
  they reach the compositor. That hit `windows-move-other-monitor` 5/5 and
  `files-go-up`, `windows-resize`, and the live menu case.
- v2's five false done claims were all `browser-downloads-settings`: it said
  the downloads page opened while the check failed. v3 made one false done
  claim, on `files-open-deep-folder`.
- v3's 34 unproven passes are concentrated in browser (24/26) and files
  (10/17), not terminal (0/23). It often succeeds without proving completion.
- No scored terminal case produced a v3 false done.

The complete per-run census with result strings and evidence paths is
[`2026-12-act-failure-census.jsonl`](2026-12-act-failure-census.jsonl).
Evidence paths reference the run host; live evidence was deleted for privacy.
