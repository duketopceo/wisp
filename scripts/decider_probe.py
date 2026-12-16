#!/usr/bin/env python3
"""Owner-run decider probe (U5): latency and valid-JSON rate on labelled frames.

    python scripts/decider_probe.py --cases frames.json [--repeat 3]
    python scripts/decider_probe.py --dry-run

`--cases` is a JSON list of {"question": "step_done"|"needs_replan"|"risk",
"table": "<element table text>", "label": true|false, "goal": "", "step": "",
"frame": "<data: URL or empty>"}. It asks the configured decider model (real
calls, real spend, owner's key) and prints p50, p95 and the valid-JSON rate,
plus the share of answers on the labelled side of 0.5.

Owner gate (plan R8): p50 at or below 800 ms and at least 95% valid JSON.

Never run it in CI: it exits 2 when CI is set. `--dry-run` swaps in a fake
model so the report can be checked without a key or a network.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GATE_P50_MS = 800
GATE_VALID = 0.95

_DRY_CASES = [
    {"question": "step_done", "table": "#1 button Save", "label": True},
    {"question": "step_done", "table": "#1 dialog Saving...", "label": False},
    {"question": "needs_replan", "table": "#2 error banner", "label": True},
    {"question": "needs_replan", "table": "#1 button Next", "label": False},
    {"question": "risk", "table": "#4 button Delete account", "label": True},
    {"question": "risk", "table": "#1 link Home", "label": False},
]


def percentile(values: list, q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return float(s[i])


def run_cases(cases: list, cfg: dict, repeat: int = 1) -> dict:
    from wisp import decide
    ms: list = []
    valid = total = right = 0
    for _ in range(max(1, repeat)):
        for c in cases:
            fn = getattr(decide, c["question"])
            kw = {"frame": c.get("frame") or None, "goal": c.get("goal", ""),
                  "step": c.get("step", "")}
            t0 = time.monotonic()
            v = fn(c.get("table", ""), cfg, **kw)
            ms.append((time.monotonic() - t0) * 1000)
            total += 1
            valid += bool(v.ok and v.source == "model")
            right += bool(v.ok and (v.p >= 0.5) == bool(c.get("label")))
    return {"n": total, "p50": percentile(ms, 0.5),
            "p95": percentile(ms, 0.95),
            "valid": valid / total if total else 0.0,
            "agree": right / total if total else 0.0}


def report(r: dict) -> str:
    ok = r["p50"] <= GATE_P50_MS and r["valid"] >= GATE_VALID
    return "\n".join([
        f"cases: {r['n']}",
        f"p50: {r['p50']:.0f} ms (gate <= {GATE_P50_MS})",
        f"p95: {r['p95']:.0f} ms",
        f"valid JSON: {r['valid'] * 100:.1f}% (gate >= {GATE_VALID * 100:.0f}%)",
        f"agrees with label: {r['agree'] * 100:.1f}%",
        "gate: " + ("pass" if ok else "FAIL")])


def _fake_chat(messages, cfg, tools=None, timeout=60, web=False):
    text = json.dumps(messages)
    p = 0.9 if ("Delete" in text or "error" in text or "Save" in text) \
        else 0.1
    return {"content": json.dumps({"p": p}), "usage": {}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cases", help="labelled frames, a JSON list")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true",
                    help="use a fake model and built-in cases (no network)")
    a = ap.parse_args(argv)
    if os.environ.get("CI") and not a.dry_run:
        print("decider_probe: refusing to run in CI (it makes paid, live "
              "model calls)", file=sys.stderr)
        return 2
    from wisp import brain, config
    if a.dry_run:
        cfg = {"decider": {"enabled": "true", "timeout_s": "2.5"},
               "brain": {"default": "openrouter:fake/model"}}
        with mock.patch.object(brain, "chat", _fake_chat), \
                mock.patch.object(brain, "budget_ok", return_value=True), \
                mock.patch("wisp.trace.emit"):
            r = run_cases(_DRY_CASES, cfg, a.repeat)
        print(report(r))
        return 0
    if not a.cases:
        ap.error("--cases FILE is required unless --dry-run")
    cases = json.loads(pathlib.Path(a.cases).read_text(encoding="utf-8"))
    r = run_cases(cases, config.load_config(), a.repeat)
    print(report(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
