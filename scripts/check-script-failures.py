#!/usr/bin/env python3
"""check-script-failures: no `|| true` masking in scripts/release/dmg.sh.

Agent error from the mac-dmg run: `create-dmg ... || true` made the DMG
build look successful while producing nothing, and the release would
silently fail later. Rule: `|| true` is banned in shell scripts under
scripts/release/ (fail loudly instead). Run by `lint:lessons`.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
RELEASE = ROOT / "scripts" / "release"


def main() -> int:
    failures = []
    for path in sorted(RELEASE.glob("*.sh")):
        for i, line in enumerate(path.read_text().splitlines(), 1):
            if "|| true" in line:
                failures.append(f"{path}:{i}: '|| true' masks a failure")
    if failures:
        print("\n".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
