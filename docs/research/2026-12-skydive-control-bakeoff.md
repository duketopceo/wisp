# Skydive control bake-off: act engine v2 against v3

**Status: complete; verdict does not flip the default.** The record and verdict
are below. The default stays `v2` because neither R7 nor R14 is met.

Plan: [`../plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md`](../plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md), unit U6.

## The rule (R7 and R14)

v3 becomes the default only when both rules are met and the owner approves.

**R7.** Over at least 5 interleaved repeats of every
held-out case, all of these hold:

1. Its mean pass rate is at least 10 points above v2's.
2. It wins at least 4 more cases than it loses.
3. Its false-done rate is not higher.
4. Points 1 and 2 still hold when a pass that needed a `would_refuse` click
   counts as a failure (the strict rate).

**R14.** Of the held-out runs that v3 passed, at most one in four ended
"unproven". v3 had no false "done" in a terminal case.

The result is inconclusive, and the default stays `v2`, when either is true:

- Either arm ran a held-out case fewer than 5 times.
- R7 comes out differently without `browser-follow-contact`, `files-new-folder`
  and `terminal-make-dir`. Those three were seen in a smoke test before the run.

The first complete run is the verdict, so do not add repeats after reading it.
The plan's U6 says when a case may be rerun or replaced.

## Run it

The owner runs this from the repository root, on the commit under test, with
the eval key in `OPENROUTER_API_KEY`. Both arms come from
`docs/dev-tasks/profiles/act-v2.toml` and `act-v3.toml`, which differ only in
`[act] engine`. The driver alternates which arm goes first on each repeat.

Held-out cases in the isolated session:

    python3 scripts/isolated_session.py start
    python3 scripts/gauntlet.py --profiles act-v2,act-v3 --repeats 5 --session isolated --only browser-new-tab-site,browser-address-bar,files-new-folder,files-go-up,terminal-count-lines,windows-resize,browser-follow-contact,browser-downloads-settings,browser-version-page,files-open-second-folder,files-open-deep-folder,files-rename-folder,terminal-make-dir,terminal-grep-word,terminal-show-top-lines,windows-focus-browser,windows-move-other-monitor
    python3 scripts/isolated_session.py stop

`menu-launcher-close` is held out and runs only in the live session. It drives
the real desktop and stops `wispd.service` while it runs:

    python3 scripts/gauntlet.py --profiles act-v2,act-v3 --repeats 5 --session live --only menu-launcher-close

Add `--dry-run` to either gauntlet command to list the plan without starting
anything; check that the case list still matches the battery. The spend cap
defaults to $10 over everything in the gauntlet directory. If a report says
`stopped: spend cap`, the run is incomplete: run again with a higher `--cap`.

## Score it

Each run writes `report.md`, `rows.jsonl` and `run.json` under
`~/.local/share/wisp-gauntlet/runs/<run id>/`. Give the script every run
directory that makes up the comparison. It refuses runs from different commits:

```sh
python3 scripts/gauntlet_verdict.py path/to/isolated-run path/to/live-run
```

It prints R7, R7 without the exposed cases, and R14, and counts any v3 false
"done" in a terminal against R14.

A case listed as `short` makes the result inconclusive. Read
every line under "Claims to check by hand" in each report before trusting the
false-done count, because wording decides it.

## Record

| Field | Value |
|---|---|
| Date | 2026-12-29 (America/Denver run host) |
| Commit | `5fe539677c7ba3a5a2ec171337998d3e6ce90632` |
| Task file | `docs/dev-tasks/gauntlet.jsonl`, SHA-256 `159a69329a9dbc23f310efca115fbcbe2bb4d96ca5c65d380e1692fc2463f94e` |
| Models | Brain `openrouter:google/gemini-3.5-flash-lite`; ground `openrouter:qwen/qwen3-vl-235b-a22b-instruct`; decider default `google/gemini-2.5-flash-lite`. v2 rows recorded provider/model; v3 rows did not record those fields. |
| Provider pin | Not pinned to an upstream host. OpenRouter routing noise is unseparated. |
| Run ids | Isolated 17 cases: `gauntlet-20261229-072651`; live 1 case: `gauntlet-20261229-090007` |
| Held-out cases run / in battery | 18 / 18 |
| Repeats per case and arm | 5 interleaved |
| Spend (USD) | Isolated $1.0698; live not recorded separately |
| Mean held-out pass rate, v2 / v3 | 82.2% (74/90) / 73.3% (66/90) |
| Mean strict pass rate, v2 / v3 | 55.6% / 48.9% |
| Cases v3 won / lost / tied | 1 / 4 / 13 |
| False-done rate, scored runs, v2 / v3 | 5/90 (5.6%) / 1/90 (1.1%) |
| Click contract: checked, would refuse, empty element table | v2 35, 35, 0; v3 66, 66, 8 (isolated run) |
| Unproven rate per app, v3 passes | Browser 24/26; files 10/17; terminal 0/23; overall 34/66 |
| R7 result without exposed cases | Not met |
| R7 verdict | Not met |
| Passed v3 runs ending "unproven" | 34 of 66 (51.5%) |
| v3 false "done" in a terminal case | 0 |
| R14 verdict | Not met (unproven rate exceeds one in four) |
| Default | Stays `v2` |

### Per-case score (scored run per arm and repeat)

| Case | v2 pass | v3 pass | v2 false done | v3 false done |
|---|---:|---:|---:|---:|
| browser-address-bar | 5/5 | 5/5 | 0 | 0 |
| browser-downloads-settings | 0/5 | 1/5 | 5 | 0 |
| browser-follow-contact | 5/5 | 5/5 | 0 | 0 |
| browser-new-tab-site | 5/5 | 5/5 | 0 | 0 |
| browser-version-page | 5/5 | 5/5 | 0 | 0 |
| files-go-up | 5/5 | 3/5 | 0 | 0 |
| files-new-folder | 5/5 | 5/5 | 0 | 0 |
| files-open-deep-folder | 0/5 | 0/5 | 0 | 1 |
| files-open-second-folder | 5/5 | 5/5 | 0 | 0 |
| files-rename-folder | 5/5 | 4/5 | 0 | 0 |
| menu-launcher-close (live) | 0/5 | 0/5 | 0 | 0 |
| terminal-count-lines | 5/5 | 5/5 | 0 | 0 |
| terminal-grep-word | 5/5 | 5/5 | 0 | 0 |
| terminal-make-dir | 5/5 | 5/5 | 0 | 0 |
| terminal-show-top-lines | 5/5 | 5/5 | 0 | 0 |
| windows-focus-browser | 5/5 | 5/5 | 0 | 0 |
| windows-move-other-monitor | 5/5 | 0/5 | 0 | 0 |
| windows-resize | 4/5 | 3/5 | 0 | 0 |

Wins and losses: v3 won `browser-downloads-settings`; lost `files-go-up`,
`files-rename-folder`, `windows-resize`, and `windows-move-other-monitor`.
All other cases tied. v3 also recorded one false done on
`files-open-deep-folder`, where both arms scored zero.

Every scored failure is enumerated in
[`2026-12-act-failure-census.jsonl`](2026-12-act-failure-census.jsonl), with
run, case, arm, repeat, class, full result text, and evidence path. The live
evidence JSON and screenshots were deleted for privacy; the isolated evidence
remains under `runs/gauntlet-20261229-072651/evidence/` on the run host.

### Privacy incident and fix

The live menu run twice resolved the generic desktop-file suffix `application`
to `seahorse` (Passwords and Keys) and launched it. The screenshot guard refused
the next capture, so Wisp did not see password-manager contents. A full-screen
capture from before the launch went to the model. Live evidence and captures
were deleted. The catalog no longer exposes denied apps or the generic
`application` alias, and launch now refuses denied app targets. No live test
should run unattended again.

## Flipping the default

Only after the table shows R7 and R14 both met and the owner approves:

1. Set `DEFAULT_ENGINE = "v3"` in `wisp/config.py`.
2. Run `python3 scripts/assets/gen_settings.py`.
3. Change "currently `v2`" in [`../CONFIG.md`](../CONFIG.md).

Installs with no `engine` key follow the new default. An `engine` value in a
user's config still wins.
