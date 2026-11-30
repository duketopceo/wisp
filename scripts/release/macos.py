#!/usr/bin/env python3
"""macOS arm64 packaging helpers (release tooling; see docs/plans U2, U3).

Three deterministic pieces:

- `assert_arm64` parses `lipo -info` (or `file` when lipo is absent) and
  rejects anything but arm64, so a wrongly-archived payload fails the build.
- `app_bundle` assembles `Wisp.app` (Info.plist, the arm64 `wispd`
  executable, the .icns) from a PyInstaller onedir output.
- `signing_available` reports whether a Developer ID identity exists, so the
  DMG step can produce a real unsigned artifact instead of failing.

An unsigned DMG is a real artifact; it is never described as notarized.
"""
import argparse
import json
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

EXPECTED_ARCH = "arm64"
BUNDLE_ID = "observer.wisp.app"
APP_NAME = "Wisp.app"
EXECUTABLE = "wispd"

INFO_PLIST = {
    "CFBundleName": "Wisp",
    "CFBundleDisplayName": "Wisp",
    "CFBundleIdentifier": BUNDLE_ID,
    "CFBundleExecutable": EXECUTABLE,
    "CFBundleIconFile": "wisp.icns",
    "CFBundlePackageType": "APPL",
    "CFBundleShortVersionString": "1.0.0",
    "CFBundleVersion": "1",
    "LSMinimumSystemVersion": "13.0",
    "LSUIElement": True,
    "NSHighResolutionCapable": True,
    "NSMicrophoneUsageDescription":
        "Wisp hears what you say only while you hold the talk key.",
    "NSScreenCaptureUsageDescription":
        "Wisp reads the focused window so it can answer about what you see.",
    "NSAppleEventsUsageDescription":
        "Wisp focuses and drives the app you asked it about.",
}


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True,
                          check=True).stdout


def assert_arm64(path: Path) -> str:
    """Return the arch name parsed from lipo/file output; raise if not arm64."""
    if shutil.which("lipo"):
        out = _run(["lipo", "-info", str(path)])
    else:
        out = _run(["file", str(path)])
    found = re.findall(r"\b(arm64|arm64e|x86_64|i386|universal)\b", out)
    arch = "arm64" if "arm64" in found or "arm64e" in found else ""
    if arch != EXPECTED_ARCH:
        raise ValueError(f"expected arm64 binary, got {arch!r} in {path}")
    return arch


def otool_check(path: Path) -> None:
    """A plain `otool -L` run must succeed on a linked arm64 artifact."""
    _run(["otool", "-L", str(path)])


def signing_available(identity: str = "Developer ID Application") -> bool:
    """True when a matching code-signing identity is installed."""
    if not shutil.which("security"):
        return False
    try:
        out = _run(["security", "find-identity", "-v", "-p", "codesigning"])
    except (OSError, subprocess.CalledProcessError):
        return False
    return identity in out and "0 valid identities found" not in out


def build(dist_dir: Path) -> Path:
    """Build wispd with PyInstaller, target-arch arm64, return the bundle dir."""
    root = Path(__file__).resolve().parent.parent.parent
    entry = root / "wispd"
    if not entry.is_file():
        raise ValueError(f"wispd entry missing at {entry}")
    # The daemon reads package data at runtime (budgets.json, skills_seed,
    # prompts), so it ships as bundle data next to the interpreter.
    package = root / "wisp"
    if not package.is_dir():
        raise ValueError(f"wisp package missing at {package}")
    data = [f"{item}:wisp" for item in sorted(package.iterdir())
            if item.is_file() and item.suffix != ".py"]
    seeds = package / "skills_seed"
    if seeds.is_dir():
        data.append(f"{seeds}:wisp/skills_seed")
    cmd = [sys.executable, "-m", "PyInstaller", "--target-arch",
           EXPECTED_ARCH, "-y", "--distpath", str(dist_dir),
           "--name", EXECUTABLE]
    for item in data:
        cmd += ["--add-data", item]
    cmd.append(str(entry))
    print(" ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)
    return dist_dir / EXECUTABLE


def runnable(built: Path) -> Path:
    """The executable inside a PyInstaller onedir (or onefile) output."""
    if built.is_file():
        return built
    candidate = built / EXECUTABLE
    if candidate.is_file():
        return candidate
    raise ValueError(f"no {EXECUTABLE} executable under {built}")


def app_bundle(built: Path, out: Path, icns: Path | None = None,
               version: str = "1.0.0") -> Path:
    """Assemble <out>/Wisp.app around the built arm64 executable."""
    exe = runnable(built)
    assert_arm64(exe)
    app = Path(out) / APP_NAME
    if app.exists():
        shutil.rmtree(app)
    macos = app / "Contents" / "MacOS"
    frameworks = app / "Contents" / "Frameworks"
    resources = app / "Contents" / "Resources"
    macos.mkdir(parents=True)
    frameworks.mkdir(parents=True)
    resources.mkdir(parents=True)

    # PyInstaller's onedir runtime lives in Contents/Frameworks on macOS
    # (the executable resolves its interpreter from there); the loader sits
    # in Contents/MacOS.
    if built.is_dir():
        internal = built / "_internal"
        if not internal.is_dir():
            raise ValueError(f"no _internal runtime under {built}")
        shutil.copytree(internal, frameworks, dirs_exist_ok=True)
        shutil.copy2(exe, macos / EXECUTABLE)
    else:
        shutil.copy2(exe, macos / EXECUTABLE)
    (macos / EXECUTABLE).chmod(0o755)

    if icns is not None and Path(icns).is_file():
        shutil.copy2(icns, resources / "wisp.icns")
    else:
        print(f"warning: no icns at {icns}; the app ships without an icon",
              file=sys.stderr)

    plist = dict(INFO_PLIST)
    plist["CFBundleShortVersionString"] = version.lstrip("v")
    with open(app / "Contents" / "Info.plist", "wb") as fh:
        plistlib.dump(plist, fh)
    return app


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build", action="store_true",
                   help="run PyInstaller (requires macOS) before asserting")
    p.add_argument("--app", type=Path, default=None,
                   help="assemble Wisp.app at this path from --check/--build")
    p.add_argument("--icns", type=Path, default=None,
                   help="icon to copy into the bundle")
    p.add_argument("--version", default="1.0.0")
    p.add_argument("--check", type=Path, default=None,
                   help="assert a built artifact is arm64")
    p.add_argument("--signing", action="store_true",
                   help="exit 0 when a Developer ID identity is installed")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.signing:
        ok = signing_available()
        if args.json:
            print(json.dumps({"signing_available": ok}))
        else:
            print(f"signing available: {ok}")
        return 0
    if args.build:
        built = build(Path("dist"))
        args.check = built
    if args.check is None:
        p.error("pass --check PATH, --build, or --signing")
    try:
        target = runnable(args.check) if args.check.is_dir() else args.check
        assert_arm64(target)
        print(f"arm64 OK: {target}")
        if args.app is not None:
            app = app_bundle(args.check, args.app, args.icns, args.version)
            print(f"app bundle: {app}")
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"macos packaging: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
