#!/usr/bin/env python3
"""Reject GitHub Actions run blocks that are invalid Bash syntax."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
BASH = "/bin/bash"


def run_scripts(doc):
    for job_id, job in (doc.get("jobs") or {}).items():
        if not isinstance(job, dict):
            continue
        for index, step in enumerate(job.get("steps") or []):
            if not isinstance(step, dict):
                continue
            script = step.get("run")
            if isinstance(script, str):
                yield job_id, index, str(step.get("name") or ""), script


def syntax_error(script: str) -> str | None:
    result = subprocess.run(
        [BASH, "-n"], input=script, text=True, capture_output=True, check=False)
    if result.returncode == 0:
        return None
    return result.stderr.strip() or "bash -n failed"


def main() -> int:
    try:
        import yaml
    except ImportError:
        print("check-workflow-shell: PyYAML required; install and rerun")
        return 2
    failures = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text())
        for job_id, index, name, script in run_scripts(doc):
            error = syntax_error(script)
            if error:
                failures.append(
                    f"{path}: jobs.{job_id}.steps[{index}] "
                    f"({name or 'unnamed'}): {error}")
    if failures:
        print("\n".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
