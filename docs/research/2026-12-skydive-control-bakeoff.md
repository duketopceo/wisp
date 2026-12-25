# Skydive control bake-off: act engine v2 against v3

**Status: not run yet.** No live comparison exists. Nothing below is a result.
The default stays `v2` until this note records a run that meets R7.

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
"unproven". No false "done" rested on text read from a picture (OCR).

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

Each run writes `report.md`, `rows.jsonl` and `stats.jsonl` under
`~/.local/share/wisp-gauntlet/runs/<run id>/`. Give this every `stats.jsonl`
that makes up the comparison:

```sh
python3 - path/to/isolated/stats.jsonl path/to/live/stats.jsonl <<'PY'
import json, sys
got = {}
for path in sys.argv[1:]:
    for line in open(path):
        r = json.loads(line)
        if r["held_out"]:
            got.setdefault(r["case"], {})[r["arm"]] = r
short = [c for c, a in got.items()
         if any(a.get(x, {}).get("runs", 0) < 5 for x in ("act-v2", "act-v3"))]
full = [a for c, a in got.items() if c not in short]
print("cases", len(got), "short", short)
if full:
    for x in ("act-v2", "act-v3"):
        false = sum(a[x]["false_done"] for a in full)
        runs = sum(a[x]["runs"] for a in full)
        print(x, "false done %d/%d" % (false, runs))
    for key in ("rate", "strict_rate"):
        pairs = [(a["act-v2"][key], a["act-v3"][key]) for a in full]
        print(key, "v2 %.1f v3 %.1f" % tuple(
                  100 * sum(p) / len(full) for p in zip(*pairs)),
              "v3 wins", sum(n > o for o, n in pairs),
              "losses", sum(n < o for o, n in pairs))
PY
```

Confirm that `cases` equals the number of held-out cases in the battery. Read
every line under "Claims to check by hand" in each report before trusting the
false-done count, because wording decides it.

## Record

| Field | Value |
|---|---|
| Date | not run |
| Commit | not run |
| Models (`brain.default`, `ground.vlm_brain`, decider) | not run |
| Run ids | not run |
| Held-out cases run / in battery | not run |
| Repeats per case and arm | not run |
| Spend (USD) | not run |
| Mean held-out pass rate, v2 / v3 | not run |
| Mean strict pass rate, v2 / v3 | not run |
| Cases v3 won / lost / tied | not run |
| False-done rate, v2 / v3 | not run |
| Click contract: checked, would refuse, empty element table, per arm | not run |
| Unproven rate per app | not run |
| R7 result without the three exposed cases | not run |
| R7 verdict (met / not met / inconclusive) | not run |
| Passed v3 runs that ended "unproven" | not run |
| False "done" that rested on OCR | not run |
| R14 verdict (met / not met) | not run |

List every failure: case, arm, repeat, what happened, and the evidence file.
Include each case won and lost, not only the totals.

Gauntlet runs let through some clicks that live use would refuse and record
them as `would_refuse`. The strict rate counts a pass that used one as a
failure.

## Flipping the default

Only after the table shows R7 and R14 both met and the owner approves:

1. Set `DEFAULT_ENGINE = "v3"` in `wisp/config.py`.
2. Run `python3 scripts/assets/gen_settings.py`.
3. Change "currently `v2`" in [`../CONFIG.md`](../CONFIG.md).

Installs with no `engine` key follow the new default. An `engine` value in a
user's config still wins.
