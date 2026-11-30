"""macOS packaging (U2): deterministic, no real Mach-O payloads."""
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
MACOS = ROOT / "scripts" / "release" / "macos.py"


def load():
    spec = importlib.util.spec_from_file_location("wisp_macos_packaging", MACOS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MacosPackagingTest(unittest.TestCase):
    def load(self):
        return load()

    def test_assert_arm64_accepts_lipo(self):
        macos = self.load()
        out = "Non-fat file: /tmp/wispd is architecture arm64"
        with mock.patch.object(macos.shutil, "which", return_value="/usr/bin/lipo"), \
                mock.patch.object(macos, "_run", return_value=out):
            self.assertEqual(macos.assert_arm64(pathlib.Path("/tmp/wispd")),
                             "arm64")

    def test_assert_arm64_rejects_x86_64(self):
        macos = self.load()
        with mock.patch.object(macos.shutil, "which",
                               return_value="/usr/bin/lipo"), \
                mock.patch.object(macos, "_run",
                                  return_value="x86_64 Mach-O executable"):
            with self.assertRaises(ValueError):
                macos.assert_arm64(pathlib.Path("/tmp/wispd"))

    def test_assert_arm64_falls_back_to_file(self):
        macos = self.load()
        with mock.patch.object(macos.shutil, "which", return_value=None), \
                mock.patch.object(macos, "_run",
                                  return_value="Mach-O 64-bit executable arm64"):
            self.assertEqual(macos.assert_arm64(pathlib.Path("/tmp/wispd")),
                             "arm64")

    def test_otool_check_runs_otool(self):
        macos = self.load()
        with mock.patch.object(macos, "_run") as run:
            macos.otool_check(pathlib.Path("/tmp/wispd"))
        run.assert_called_once_with(["otool", "-L", "/tmp/wispd"])

    def test_cli_check_missing_path_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, str(MACOS), "--check",
                 str(pathlib.Path(tmp) / "nope")],
                text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            self.assertIn("macos packaging:", result.stderr)

    def test_signing_available_without_identity(self):
        macos = self.load()
        with mock.patch.object(macos.shutil, "which",
                               return_value="/usr/bin/security"), \
                mock.patch.object(macos, "_run",
                                  return_value="0 valid identities found"):
            self.assertFalse(macos.signing_available())

    def test_signing_available_with_identity(self):
        macos = self.load()
        found = ('  1) ABC123 "Developer ID Application: Someone (TEAM123)"')
        with mock.patch.object(macos.shutil, "which",
                               return_value="/usr/bin/security"), \
                mock.patch.object(macos, "_run", return_value=found):
            self.assertTrue(macos.signing_available())

    def test_signing_available_without_security_tool(self):
        macos = self.load()
        with mock.patch.object(macos.shutil, "which", return_value=None):
            self.assertFalse(macos.signing_available())

    def test_app_bundle_layout_and_plist(self):
        macos = self.load()
        with tempfile.TemporaryDirectory() as tmp:
            work = pathlib.Path(tmp)
            built = work / "dist" / "wispd"
            internal = built / "_internal"
            internal.mkdir(parents=True)
            (internal / "base_library.zip").write_bytes(b"zip")
            exe = built / "wispd"
            exe.write_text("#!/bin/sh\nexit 0\n")
            exe.chmod(0o755)
            icns = work / "wisp.icns"
            icns.write_bytes(b"icns")

            with mock.patch.object(macos, "assert_arm64", return_value="arm64"):
                app = macos.app_bundle(built, work / "build", icns, "v1.2.3")

            self.assertEqual(app.name, "Wisp.app")
            self.assertTrue((app / "Contents" / "MacOS" / "wispd").is_file())
            # the interpreter runtime sits in Frameworks, where the loader
            # resolves it on macOS
            self.assertTrue(
                (app / "Contents" / "Frameworks" / "base_library.zip").is_file())
            self.assertTrue(
                (app / "Contents" / "Resources" / "wisp.icns").is_file())
            plist = macos.plistlib.loads(
                (app / "Contents" / "Info.plist").read_bytes())
            self.assertEqual(plist["CFBundleExecutable"], "wispd")
            self.assertEqual(plist["CFBundleIdentifier"], "observer.wisp.app")
            self.assertEqual(plist["CFBundleShortVersionString"], "1.2.3")
            self.assertIn("NSMicrophoneUsageDescription", plist)

    def test_app_bundle_requires_the_internal_runtime(self):
        macos = self.load()
        with tempfile.TemporaryDirectory() as tmp:
            work = pathlib.Path(tmp)
            built = work / "dist" / "wispd"
            built.mkdir(parents=True)
            (built / "wispd").write_text("x")
            with mock.patch.object(macos, "assert_arm64", return_value="arm64"):
                with self.assertRaises(ValueError):
                    macos.app_bundle(built, work / "build")

    def test_app_bundle_rejects_non_arm64(self):
        macos = self.load()
        with tempfile.TemporaryDirectory() as tmp:
            work = pathlib.Path(tmp)
            built = work / "dist" / "wispd"
            (built / "_internal").mkdir(parents=True)
            (built / "wispd").write_text("x")
            with mock.patch.object(macos, "assert_arm64",
                                   side_effect=ValueError("x86_64")):
                with self.assertRaises(ValueError):
                    macos.app_bundle(built, work / "build")


if __name__ == "__main__":
    unittest.main()
