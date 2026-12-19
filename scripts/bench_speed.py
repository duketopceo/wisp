#!/usr/bin/env python3
"""Offline latency bench: deterministic, virtual clock, no sleeping, no models.

Five scenarios (answer, click, element press, scroll, instant), 30 runs each
with seed 1. Each step advances a virtual clock by an injected cost with
+-15% jitter drawn from a seeded RNG. Lane choice is not scripted: the
request text goes through the real `stage_route.fast_route` (and so
`instant.match`). Each scenario's step plan is derived from the lane the
router returns, so a regression in ANY scenario changes its plan: an instant
or tool lane makes no model call; an answer lane is a first token; a model
(act) lane is that scenario's act plan (frame, first token, decider for
click). The element-press act plan reads a fake element table through
`element_actions`, and takes no frame.

    python3 scripts/bench_speed.py            # print the report as JSON
    python3 scripts/bench_speed.py --check    # compare to the baseline; exit 1 on regression
    python3 scripts/bench_speed.py --update   # rewrite docs/baselines/bench-speed.json

The virtual clock has no noise, so the check does not apply the CI runner
multiplier that wall-clock tests use (`tests/harness/latency.ci_scale`);
it allows TOLERANCE (1%) over the baseline p50 on every scenario.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import random
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import element_actions as _ea  # noqa: E402
from wisp import instant, stage_route  # noqa: E402

SEED = 1
RUNS = 30
JITTER = 0.15
TOLERANCE = 0.01
BASELINE = ROOT / "docs" / "baselines" / "bench-speed.json"

PROBE = ROOT / "docs" / "baselines" / "decider-probe.json"
DECIDER_DEFAULT = 800


def decider_ms(path: pathlib.Path = PROBE) -> float:
    """The U5 decider probe p50 (ms) from `path` when it exists and holds a
    positive `p50_ms`; else 800. The probe is never run here."""
    try:
        v = float(json.loads(path.read_text()).get("p50_ms", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        return DECIDER_DEFAULT
    return v if v > 0 else DECIDER_DEFAULT


# Injected costs in ms.
COSTS = {"stt": 300, "first_token": 1200, "decider": decider_ms(), "ack": 20,
         "frame": 300, "table_read": 0}

# scenario -> utterance; the plan comes from the lane the router returns
SCENARIOS = {
    "answer": "what does this error mean",
    "click": "click the save button",
    "element_press": "press number 12",
    "scroll": "scroll down to the bottom",
    "instant": "zoom in",
}
APPS = {"firefox": {"name": "Firefox"}}
CFG = {"brain": {"fast_path": "true"}, "web": {"search": "false"}}
# the plan when the router sends the turn to the model (act loop), by scenario
ACT_PLANS = {
    "answer": ["stt", "first_token", "frame", "ack"],
    "click": ["stt", "first_token", "frame", "decider", "ack", "frame"],
    # the model picks "#N" off the element table it was shown; the press
    # then reads the table and sends it. No frame.
    "element_press": ["stt", "first_token", "table_read", "ack"],
    "scroll": ["stt", "first_token", "ack", "frame"],     # settle frame
    "instant": ["stt", "first_token", "frame", "ack"],
}


def lane(text: str) -> str:
    """"instant", "tool" (bare launch/media), "answer" (plain question) or
    "model" (the act loop), by the real router."""
    instant.forget()
    hit = stage_route.fast_route(text, APPS, CFG)
    if hit is None:
        return "model"
    if hit[1].startswith("instant_"):
        return "instant"
    return "tool" if hit[1].startswith("bare_") else "answer"


def steps(name: str, text: str) -> list:
    """The step list for one run, from the lane the router picks."""
    ln = lane(text)
    if ln in ("instant", "tool"):
        return ["stt", "ack"]               # no model call
    if ln == "answer":
        return ["stt", "first_token"]       # the answer lane: tokens only
    return list(ACT_PLANS[name])            # "model": the act loop


def _table_read():
    row = types.SimpleNamespace(n=12)
    table = types.SimpleNamespace(rows=[row])
    with _ea.use_table(table):
        got = _ea.current_table()
    return got is table


MODEL_STEPS = {"first_token", "decider"}


def run(seed: int = SEED, runs: int = RUNS, slow: dict | None = None) -> dict:
    """The bench report. `slow` multiplies a cost (e.g. {"frame": 1.2})."""
    rng = random.Random(seed)
    costs = dict(COSTS)
    for k, v in (slow or {}).items():
        costs[k] = costs[k] * v
    out = {}
    for name, text in SCENARIOS.items():
        plan = steps(name, text)
        totals, models = [], 0
        for _ in range(runs):
            clock = 0.0                     # the virtual clock, in ms
            for step in plan:
                if step == "table_read":
                    assert _table_read()
                clock += costs[step] * rng.uniform(1 - JITTER, 1 + JITTER)
                if step in MODEL_STEPS:
                    models += 1
            totals.append(clock)
        totals.sort()
        out[name] = {
            "steps": plan,
            "model_calls_per_run": models // runs,
            "p50_ms": round(_pct(totals, 50), 1),
            "p90_ms": round(_pct(totals, 90), 1),
        }
    return {"seed": seed, "runs": runs, "scenarios": out}


def _pct(vals: list, p: float) -> float:
    i = (len(vals) - 1) * p / 100
    lo = int(i)
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (i - lo)


def compare(report: dict, baseline: dict, tolerance: float = TOLERANCE) -> list:
    """Regression messages; empty when every scenario is within tolerance."""
    bad = []
    for name, base in baseline.get("scenarios", {}).items():
        cur = report["scenarios"].get(name)
        if cur is None:
            bad.append(f"{name}: missing from the run")
            continue
        limit = base["p50_ms"] * (1 + tolerance)
        if cur["p50_ms"] > limit:
            bad.append(f"{name}: p50 {cur['p50_ms']} ms > {limit:.1f} ms "
                       f"(baseline {base['p50_ms']} ms)")
        if cur["model_calls_per_run"] > base["model_calls_per_run"]:
            bad.append(f"{name}: {cur['model_calls_per_run']} model calls, "
                       f"baseline {base['model_calls_per_run']}")
    return bad


def dumps(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args(argv)
    report = run(args.seed)
    if args.update:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        with open(BASELINE, "w", newline="\n") as f:
            f.write(dumps(report))
        print(f"wrote {BASELINE.relative_to(ROOT)}")
        return 0
    if args.check:
        bad = compare(report, json.loads(BASELINE.read_text()))
        for line in bad:
            print("REGRESSION", line)
        print("bench-speed: " + ("FAIL" if bad else "ok"))
        return 1 if bad else 0
    sys.stdout.write(dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
