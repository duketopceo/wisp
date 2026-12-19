#!/usr/bin/env python3
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
RELEASE = ROOT / "scripts" / "release"

                                                                         
MASK = re.compile(r"\|\|\s*true(?![A-Za-z0-9_])")


def offences(text: str) -> list[tuple[int, str]]:
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        code = line.split(" #", 1)[0]
        if code.lstrip().startswith("#"):
            continue
        if MASK.search(code):
            hits.append((number, line.strip()))
    return hits


def main() -> int:
    failures = []
    for path in sorted(RELEASE.glob("*.sh")):
        for number, line in offences(path.read_text()):
            failures.append(f"{path}:{number}: '|| true' masks a failure: {line}")
    if failures:
        print("\n".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
