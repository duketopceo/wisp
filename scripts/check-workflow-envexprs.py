#!/usr/bin/env python3
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

JOB_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


def job_env_keys(doc):
    bad = {}
    for job_id, spec in (doc.get("jobs") or {}).items():
        env = (spec or {}).get("env") or {}
        for key, value in env.items():
            text = str(value)
            if "${{ env." in text or "${{env." in text:
                bad.setdefault(job_id, set()).add(key)
    return bad


def invalid_job_ids(doc) -> list[str]:
    return [job for job in (doc.get("jobs") or {}) if not JOB_ID.match(job)]


def main() -> int:
    try:
        import yaml
    except ImportError:
        print("check-workflow-envexprs: PyYAML required; install and rerun")
        return 2
    failures = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text())
        for job in invalid_job_ids(doc):
            failures.append(
                f"{path}: invalid job id {job!r} "
                "(must match [A-Za-z_][A-Za-z0-9_-]*)")
        for job_id, keys in job_env_keys(doc).items():
            failures.append(
                f"{path}: jobs.{job_id}.env uses the env context: "
                f"{sorted(keys)}")
    if failures:
        print("\n".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
