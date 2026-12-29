#!/usr/bin/env python3
import argparse
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
MARKER = pathlib.Path("shell-plugin") / "FROZEN.md"
PREFIX = "shell-plugin/"
SECURITY_LABEL = "plugin-security-fix"


def is_frozen(root: pathlib.Path) -> bool:
    return (root / MARKER).exists()


def violating(paths, labels=(), frozen: bool = True,
              enforce: bool = True) -> list[str]:
    if not enforce or not frozen or SECURITY_LABEL in set(labels):
        return []
    marker = MARKER.as_posix()
    return sorted(
        p for p in paths
        if (p == "shell-plugin" or p.startswith(PREFIX)) and p != marker)


def changed_paths(base: str, head: str, root: pathlib.Path) -> list[str]:
    out = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{head}"],
        cwd=root, check=True, capture_output=True, text=True).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="origin/master")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--labels", default="")
    parser.add_argument("--enforce", default="true")
    parser.add_argument("--paths", nargs="*")
    args = parser.parse_args(argv)
    labels = [x.strip() for x in args.labels.split(",") if x.strip()]
    enforce = args.enforce.strip().lower() in ("1", "true", "yes")
    frozen = is_frozen(ROOT)
    paths = args.paths if args.paths is not None \
        else changed_paths(args.base, args.head, ROOT)
    hits = violating(paths, labels, frozen, enforce)
    if hits:
        print("shell-plugin is frozen; these paths need the "
              f"{SECURITY_LABEL} label or an unfreeze:")
        for path in hits:
            print(f"  {path}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
