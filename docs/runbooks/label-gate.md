# Runbook: pass the v1 label gate

The v1 gate is the owner's own judgement of real turns: at least 50
labelled turns since 2026-11-03, with 60% or more right first time. The
labels that count are the ones you write, plus the `corrected-by-retry`
rows Wisp writes when you retry a turn after a miss (see step 4). Judge,
grader and gauntlet verdicts are never labels, and nothing in this
runbook turns one into a label.

## 1. Set the window

In `~/.config/wisp/config.toml`:

```toml
[eval]
gate_rate = "60%"
gate_min_turns = 50
since = "2026-11-03"
```

`since` limits both the score and the labelling walk to turns on or after
that date (UTC). It filters by time only: turns from an older build
recorded after that date still count. To measure one build, set `since`
to the date that build was installed. Check the starting point with
`wispd eval`.

## 2. Record real turns

Use Wisp for real work across apps, with the push-to-talk key as usual.
Aim for the mix in [EVAL-DATA.md](../EVAL-DATA.md): mostly act turns,
plus answer, launch, dictate and agent turns, in a browser, a terminal,
an empty desktop and two windows side by side.

## 3. Label

```sh
wispd label walk
```

The walk lists unlabelled turns since `since`, newest first. For each it
shows the time, kind, what you asked, the result, the reply Wisp gave
and the steps it recorded. A turn whose reply or steps cannot be tied to
it alone says so ("reply not recorded", "no steps recorded") rather than
showing another turn's. Type one key and press Enter:

| Key | Meaning |
|---|---|
| `c` | correct: it did what you asked, first time |
| `x` | incorrect; text after the key is a note, e.g. `x opened the wrong app` |
| `s` | skip: you cannot judge this turn |
| `q` | quit; run `wispd label walk` again later to continue |

After each label the walk prints the gate line: pass or fail, the bar,
and how many labelled turns are still needed. `--limit N` walks fewer
turns. `wispd label set correct|incorrect` still labels the last turn
right after it happens.

Label turns in the order shown and skip only turns you cannot judge. A
sample of the easy turns is not a measure of the build.

The walk leaves out turns whose label cannot move the gate: cancelled,
errored or interrupted turns (their label is kept as `cut-short` and not
counted), turns with no transcript, and rows with no turn id (written by
tests and harnesses, not by the pipeline).

## 4. Read the result

- `wispd eval`: the first-time-correct rate per turn kind and the gate
  state.
- `wispd eval --unlabelled`: what the walk would show, as a list
  (`--json` for scripts).
- `wispd eval --by-category`: the turns that were not right first time,
  grouped by cause, biggest first. Fix the top category first.

A turn you retry after a miss gets a `corrected-by-retry` row from Wisp.
It counts as labelled and not right first time, so the walk does not
show that turn. To record your own verdict instead, use
`wispd label set correct|incorrect --turn <id>`; the latest label wins.
