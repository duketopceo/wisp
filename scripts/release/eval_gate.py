#!/usr/bin/env python3
"""Refuse a release unless the recorded evaluation gate passed.

The report is an input to this gate, never the gate itself: the battery and
per-case run records are hashed and re-read here, and every threshold is
recomputed from those records.
"""
import argparse
import hashlib
import json
import pathlib
import re
import sys

MIN_CASES = 30
MIN_RATE = 0.60
PIN = re.compile(r"^openrouter:provider=([^;]+);allow_fallbacks=false$")


def case_digest(case: dict) -> str:
    data = json.dumps(case, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def task_hash(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _inside(root: pathlib.Path, rel: object, label: str,
            errors: list[str]) -> pathlib.Path | None:
    if not isinstance(rel, str) or not rel:
        errors.append(f"{label}.path is required")
        return None
    path = (root / rel).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        errors.append(f"{label}.path must stay inside the repository")
        return None
    if not path.is_file():
        errors.append(f"{label} not found: {rel}")
        return None
    return path


def _battery_ids(path: pathlib.Path,
                 errors: list[str]) -> dict[str, str] | None:
    ids: list[str] = []
    digests: dict[str, str] = {}
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            case = json.loads(line)
        except ValueError:
            errors.append(f"task set line {line_no} is not valid JSON")
            continue
        if not isinstance(case, dict):
            errors.append(f"task set line {line_no} must be an object")
            continue
        cid = case.get("id")
        if not isinstance(cid, str) or not cid.strip():
            errors.append(f"task set line {line_no} needs a case id")
            continue
        if case.get("held_out") is not True:
            errors.append(f"task set case {cid!r} is not held out")
        if not isinstance(case.get("goal"), str) or not case["goal"].strip():
            errors.append(f"task set case {cid!r} needs a goal")
        if not isinstance(case.get("check"), dict) or not case["check"]:
            errors.append(f"task set case {cid!r} needs a check")
        ids.append(cid)
        digests[cid] = case_digest(case)
    if len(set(ids)) != len(ids):
        errors.append("task set contains duplicate case ids")
    if len(set(ids)) < MIN_CASES:
        errors.append(
            f"task set has {len(set(ids))} distinct cases; at least {MIN_CASES} required")
    return digests


def _read_rows(root: pathlib.Path, arm: dict, name: str,
               battery: dict[str, str] | None, expected_provider: str | None,
               errors: list[str]) -> tuple[int, int, int] | None:
    rows_ref = arm.get("rows")
    if not isinstance(rows_ref, dict):
        errors.append(f"{name} run rows are required")
        return None
    path = _inside(root, rows_ref.get("path"), f"{name}.rows", errors)
    if path is None:
        return None
    if rows_ref.get("sha256") != task_hash(path):
        errors.append(f"{name}.rows.sha256 does not match the run records")
        return None
    ids: list[str] = []
    passed = 0
    false_done = 0
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            errors.append(f"{name} run line {line_no} is not valid JSON")
            continue
        if not isinstance(row, dict):
            errors.append(f"{name} run line {line_no} must be an object")
            continue
        cid = row.get("case")
        if not isinstance(cid, str) or not cid.strip():
            errors.append(f"{name} run line {line_no} needs a case id")
            continue
        ids.append(cid)
        if battery is not None and row.get("case_sha256") != battery.get(cid):
            errors.append(
                f"{name} run case {cid!r} case_sha256 does not match the task set")
        for key in ("n", "rep"):
            value = row.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value != 1:
                errors.append(
                    f"{name} run case {cid!r} is not first try ({key} must be 1)")
        if "providers" in row:
            providers = row.get("providers")
            if not isinstance(providers, list) or any(
                    not isinstance(provider, str) or not provider.strip()
                    for provider in providers):
                errors.append(
                    f"{name} run case {cid!r} providers must be a string list")
            elif expected_provider is not None and any(
                    provider != expected_provider for provider in providers):
                errors.append(
                    f"{name} run case {cid!r} used a provider other than "
                    f"the pinned {expected_provider!r}")
        elif name == "opensky":
            errors.append(f"{name} run case {cid!r} needs providers metadata")
        if name == "opensky" and isinstance(row.get("model_calls"), int) \
                and not isinstance(row.get("model_calls"), bool) \
                and row["model_calls"] > 0 and not row.get("providers"):
            errors.append(
                f"{name} run case {cid!r} has model calls but no provider metadata")
        if not isinstance(row.get("passed"), bool):
            errors.append(f"{name} run case {cid!r} needs a boolean passed value")
        elif row["passed"]:
            passed += 1
        if name == "wisp":
            if not isinstance(row.get("false_done"), bool):
                errors.append(f"wisp run case {cid!r} needs a boolean false_done value")
            elif row["false_done"]:
                false_done += 1
    if len(set(ids)) != len(ids):
        errors.append(f"{name} run records contain duplicate case ids")
    if battery is not None and set(ids) != set(battery):
        errors.append(f"{name} run records do not match the frozen task set")
    return passed, len(ids), false_done


def decide(record: dict, root: pathlib.Path) -> list[str]:
    errors: list[str] = []
    if not isinstance(record, dict):
        return ["report must be a JSON object"]
    tasks = record.get("task_set") or {}
    battery = None
    path = _inside(root, tasks.get("path"), "task_set", errors)
    if path is not None:
        if tasks.get("sha256") != task_hash(path):
            errors.append("task_set.sha256 does not match the frozen file")
        else:
            battery = _battery_ids(path, errors)
    provider = record.get("provider")
    model = record.get("model")
    if not isinstance(provider, str) or not provider.strip():
        errors.append("provider is required")
    if not isinstance(model, str) or not model.strip():
        errors.append("model is required")
    if not isinstance(record.get("date"), str) or not record["date"].strip():
        errors.append("date is required")
    pin = record.get("provider_pin")
    match = PIN.fullmatch(pin.strip()) if isinstance(pin, str) else None
    expected_provider = match.group(1).strip() if match else None
    if not expected_provider:
        errors.append(
            "provider_pin needs openrouter:provider=<host>;allow_fallbacks=false")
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
        derived = _read_rows(root, arm, name, battery, expected_provider, errors)
        if derived is not None:
            r_passed, r_run, r_false = derived
            if (passed, run) != (r_passed, r_run):
                errors.append(
                    f"{name} counts do not match its run records")
            if name == "wisp" and arm.get("false_done") != r_false:
                errors.append("wisp false_done does not match its run records")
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
