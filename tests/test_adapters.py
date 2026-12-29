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

    def test_catalog_honors_user_deny_config(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "notes.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Notes\n"
                "Exec=notes\n")
            with mock.patch.object(adapters, "DESKTOP_DIRS", [d]), \
                    mock.patch.object(adapters.shutil, "which",
                                      return_value="/usr/bin/notes"):
                allowed = adapters.generic_catalog()
                denied = adapters.generic_catalog(
                    {"cua": {"deny": "notes"}})
            self.assertIn("notes", allowed)
            self.assertNotIn("notes", denied)

    def test_browseros_shortcut_obeys_app_policy(self):
        from wisp.tools import desktop
        cfg = {"cua": {"deny": "browser"}}
        with mock.patch.object(desktop, "_resolve_apps", return_value={}), \
                mock.patch.object(desktop.shutil, "which", return_value="/bin/browseros"), \
                mock.patch.object(desktop, "_browseros_live", return_value=True), \
                mock.patch.object(desktop, "_exec_detached") as run:
            out = desktop.launch("browser", cfg)
        self.assertTrue(out.startswith("REFUSED ("))
        run.assert_not_called()

    def test_resolved_service_role_obeys_app_policy(self):
        from wisp import inventory
        from wisp.tools import desktop
        cfg = {"cua": {"deny": "vaultapp"}}
        with mock.patch.object(desktop, "_resolve_apps",
                               return_value={"vaultapp": "vaultapp"}), \
                mock.patch.object(inventory, "defaults",
                                  return_value={"mail": "vaultapp"}), \
                mock.patch.object(desktop.config, "web_settings",
                                  return_value={}), \
                mock.patch.object(desktop, "_exec_detached") as run:
            out = desktop.launch("email", cfg)
        self.assertTrue(out.startswith("REFUSED ("))
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
