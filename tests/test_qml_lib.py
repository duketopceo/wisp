#!/usr/bin/env python3
import os
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNNER = shutil.which("qmltestrunner") or (
    "/usr/lib/qt6/bin/qmltestrunner"
    if os.path.exists("/usr/lib/qt6/bin/qmltestrunner") else None)


@unittest.skipUnless(RUNNER, "qmltestrunner not installed")
class TestQmlLibs(unittest.TestCase):
    def test_each_file(self):
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
                   QML_XHR_ALLOW_FILE_READ="1")
        files = sorted((ROOT / "tests" / "qml" / "lib").glob("tst_*.qml"))
        self.assertTrue(files)
        for f in files:
            p = subprocess.run([RUNNER, "-input", str(f)], env=env,
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(p.returncode, 0, f"{f.name}\n{p.stdout}")
            if f.name == "tst_teach.qml":
                                                                    
                noise = [ln for ln in (p.stdout + p.stderr).splitlines()
                         if re.search(r"TypeError|ReferenceError|is not defined|"
                                      r"Unable to assign|Cannot read|QML .*Error|"
                                      r"^qml: .*(error|warning)", ln, re.I)]
                self.assertEqual(noise, [], f.name)


if __name__ == "__main__":
    unittest.main()
