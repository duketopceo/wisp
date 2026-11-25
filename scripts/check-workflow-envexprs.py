#!/usr/bin/env python3
"""check-workflow-envexprs: reject the env context in jobs.<job_id>.env.

GitHub runs workflow_file validation at push time: the `env` context is NOT
listed for `jobs.<job_id>.env` (contexts: github, needs, strategy, matrix,
vars, secrets, inputs), so a value like `DMG_NAME: Wisp-${{ env.X }}.dmg`
there fails the workflow file validation instantly, with 0 jobs. Rule: every
`${{ env.* }}` expression in any workflow file must not sit in a job-level
`env` block (step-level `env` is fine). Run by `lint:lessons`.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def job_env_keys(doc):
    """Map job_id -> set of env keys used with an env.* expression."""
    bad = {}
    for job_id, spec in (doc.get("jobs") or {}).items():
        env = spec.get("env") or {}
        for key, value in env.items():
            if "${{ env." in str(value) or "${{env." in str(value):
                bad.setdefault(job_id, set()).add(key)
    return bad


def main() -> int:
    try:
        import yaml
    except ImportError:
        print("check-workflow-envexprs: PyYAML required; install and rerun")
        return 2
    failures = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text())
        for job_id, keys in job_env_keys(doc).items():
            failures.append(
                f"{path}: jobs.{job_id}.env uses the env context: {sorted(keys)}")
    if failures:
        print("\n".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
