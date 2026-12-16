#!/usr/bin/env python3
"""Print the offline latency bench next to its baseline as a table.

    python3 scripts/bench_report.py [--slow frame=1.2]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import bench_speed as bs  # noqa: E402


def table(report: dict, baseline: dict) -> str:
    rows = [f"{'scenario':<14}{'p50 ms':>9}{'base':>9}{'delta':>8}"
            f"{'p90 ms':>9}{'models':>8}"]
    for name, cur in report["scenarios"].items():
        base = baseline.get("scenarios", {}).get(name, {}).get("p50_ms")
        delta = "" if not base else f"{(cur['p50_ms'] / base - 1) * 100:+.1f}%"
        rows.append(f"{name:<14}{cur['p50_ms']:>9}{base or '-':>9}{delta:>8}"
                    f"{cur['p90_ms']:>9}{cur['model_calls_per_run']:>8}")
    return "\n".join(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slow", action="append", default=[],
                    metavar="COST=FACTOR")
    args = ap.parse_args(argv)
    slow = {k: float(v) for k, v in (s.split("=") for s in args.slow)}
    base = json.loads(bs.BASELINE.read_text()) if bs.BASELINE.exists() else {}
    print(table(bs.run(slow=slow), base))
    return 0


if __name__ == "__main__":
    sys.exit(main())
