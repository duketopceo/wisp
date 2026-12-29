#!/usr/bin/env python3
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp.tools import adapters              


class CatalogTest(unittest.TestCase):
    def test_linux_path_untouched(self):
        with mock.patch.object(adapters, "_linux_catalog",
                               return_value={"code": {"launch": "code"}}):
            self.assertEqual(adapters.generic_catalog(),
                             {"code": {"launch": "code"}})

    def test_denied_apps_and_generic_alias_are_not_launch_targets(self):
        import tempfile
        from wisp.tools import desktop
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "org.gnome.seahorse.Application.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Passwords and Keys\n"
                "Exec=seahorse\n")
            with mock.patch.object(adapters, "DESKTOP_DIRS", [d]), \
                    mock.patch.object(adapters.shutil, "which",
                                      return_value="/usr/bin/seahorse"):
                catalog = adapters.generic_catalog()
            self.assertNotIn("application", catalog)
            self.assertNotIn("seahorse", catalog)
            with mock.patch.object(desktop, "_resolve_apps",
                                   return_value={"seahorse": "seahorse"}):
                out = desktop.launch("seahorse", {})
            self.assertTrue(out.startswith("REFUSED ("))
            self.assertIn("seahorse", out)


if __name__ == "__main__":
    unittest.main()
