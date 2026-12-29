#!/usr/bin/env python3
"""Refuse a release unless the recorded evaluation gate passed.

The report is an input to this gate, never the gate itself: the task file is
hashed here and every threshold is recomputed from per-run counts.
"""
import argparse
import hashlib
import json
import pathlib
import sys

MIN_CASES = 30
MIN_RATE = 0.60


def task_hash(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decide(record: dict, root: pathlib.Path) -> list[str]:
    errors = []
    if not isinstance(record, dict):
        return ["report must be a JSON object"]
    tasks = record.get("task_set") or {}
    rel = tasks.get("path")
    if not isinstance(rel, str) or not rel:
        errors.append("task_set.path is required")
    else:
        path = (root / rel).resolve()
        try:
            path.relative_to(root.resolve())
        except ValueError:
            errors.append("task_set.path must stay inside the repository")
        else:
            if not path.is_file():
                errors.append(f"task set not found: {rel}")
            elif tasks.get("sha256") != task_hash(path):
                errors.append("task_set.sha256 does not match the frozen file")
    provider = record.get("provider")
    model = record.get("model")
    if not isinstance(provider, str) or not provider.strip():
        errors.append("provider is required")
    if not isinstance(model, str) or not model.strip():
        errors.append("model is required")
    if not isinstance(record.get("date"), str) or not record["date"].strip():
        errors.append("date is required")
    pin = record.get("provider_pin")
    if not isinstance(pin, str) or not pin.strip() \
            or pin.strip().lower().startswith(("unpinned", "none", "unknown")):
        errors.append("provider_pin is required; model slug alone is not pinned routing")
    if record.get("owner_labelled") is not True:
        errors.append("task set must be owner-labelled")
    arms = {}
    for name in ("wisp", "opensky"):
        arm = record.get(name)
        if not isinstance(arm, dict):
            errors.append(f"{name} counts are required")
            continue
        passed, run = arm.get("first_try_passed"), arm.get("cases_run")
        if any(not isinstance(x, int) or isinstance(x, bool)
               for x in (passed, run)):
            errors.append(f"{name} needs integer counts")
            continue
        if run < MIN_CASES:
            errors.append(f"{name} ran {run} cases; at least {MIN_CASES} required")
        if not 0 <= passed <= run:
            errors.append(f"{name} passed count is outside 0..cases_run")
            continue
        if name == "wisp":
            false_done = arm.get("false_done")
            if not isinstance(false_done, int) or isinstance(false_done, bool) \
                    or false_done < 0:
                errors.append("wisp needs a non-negative false_done count")
        arms[name] = (passed, run)
    if len(arms) == 2:
        w_pass, w_run = arms["wisp"]
        o_pass, o_run = arms["opensky"]
        if w_run != o_run:
            errors.append("Wisp and opensky must run the same number of cases")
        wisp = record["wisp"]
        if wisp.get("false_done", 1) != 0:
            errors.append("Wisp recorded a false done; release is halted")
        if w_run and w_pass / w_run < MIN_RATE:
            errors.append(
                f"Wisp first-try rate {w_pass}/{w_run} is below 60%")
        if w_pass <= o_pass:
            errors.append(
                f"Wisp {w_pass}/{w_run} did not beat opensky {o_pass}/{o_run}")
    return errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("record", type=pathlib.Path)
    parser.add_argument("--root", type=pathlib.Path,
                        default=pathlib.Path(__file__).resolve().parents[2])
    args = parser.parse_args(argv)
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"eval gate: cannot read report: {e}", file=sys.stderr)
        return 1
    errors = decide(record, args.root)
    if errors:
        print("eval gate: REFUSED", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    w = record["wisp"]
    o = record["opensky"]
    print(
        f"eval gate: PASSED Wisp {w['first_try_passed']}/{w['cases_run']}"
        f" vs opensky {o['first_try_passed']}/{o['cases_run']};"
        f" false done {w['false_done']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
