#!/usr/bin/env python3
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from harness import runner              


def main(argv: list) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print('')
        return 2
    try:
        rows = runner.load_fixtures(args[0])
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 2
    only = args[1] if len(args) > 1 else None
    rows = [r for r in rows if only in (None, r.get("name"))]
    if len(rows) != 1:
        return _many(rows, "--json" in argv)
    res = runner.run_turn(rows[0])
    path = args[0]
    problems = runner.check_expectations(res)
    if "--json" in argv:
        print(json.dumps({"statuses": res.statuses, "final": res.final,
                          "spans": res.spans, "problems": problems,
                          "violations": res.violations}, indent=2))
        return 1 if problems or res.violations else 0
    print(f"fixture {res.fixture}: {path}")
    for t_ms, label in res.timeline():
        print(f"{t_ms:>7} ms  {label}")
    print(f"statuses : {' > '.join(res.statuses)}")
    print(f"transcript: {res.final.get('transcript')!r}")
    print(f"answer   : {res.final.get('answer')}")
    print(f"result   : {res.final.get('result')!r}")
    if res.final.get("error"):
        print(f"error    : {res.final['error']}")
    print(f"spans    : {res.spans}")
    if res.launch_calls:
        print(f"launches : {res.launch_calls} (stubbed)")
    if res.violations:
        print(f"NETWORK VIOLATIONS: {res.violations}")
    if res.exit_code != 0:
        print(res.stderr, file=sys.stderr)
    for p in problems:
        print(f"EXPECT FAIL: {p}")
    print("expectations: " + ("FAIL" if problems else "ok"))
    return 1 if problems or res.violations else 0


def _many(rows: list, as_json: bool) -> int:
    rc, out = 0, []
    for fx in rows:
        res = runner.run_turn(fx)
        problems = runner.check_expectations(res)
        bad = bool(problems or res.violations or res.exit_code)
        rc = rc or int(bad)
        out.append({"name": fx.get("name"), "statuses": res.statuses,
                    "problems": problems, "violations": res.violations})
        if not as_json:
            print(f"{'FAIL' if bad else 'ok  '} {fx.get('name')}: "
                  f"{' > '.join(res.statuses)} "
                  f"{problems or ''}{res.violations or ''}")
    if as_json:
        print(json.dumps(out, indent=2))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
