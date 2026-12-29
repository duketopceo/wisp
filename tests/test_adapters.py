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
            self.assertNotIn("seahorse-application", catalog)
            with mock.patch.object(desktop, "_resolve_apps",
                                   return_value={"seahorse": "seahorse"}):
                out = desktop.launch("seahorse", {})
            self.assertTrue(out.startswith("REFUSED ("))
            self.assertIn("seahorse", out)

    def test_application_alias_is_omitted_but_specific_entry_remains(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "notes.Application.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Notes\n"
                "Exec=notes\n")
            with mock.patch.object(adapters, "DESKTOP_DIRS", [d]), \
                    mock.patch.object(adapters.shutil, "which",
                                      return_value="/usr/bin/notes"):
                catalog = adapters.generic_catalog()
            self.assertIn("notes-application", catalog)
            self.assertNotIn("application", catalog)

    def test_catalog_honors_effective_safety_config(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "notes.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Notes\n"
                "Exec=notes\n")
            (d / "org.gnome.seahorse.Application.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Passwords and Keys\n"
                "Exec=seahorse\n")
            with mock.patch.object(adapters, "DESKTOP_DIRS", [d]), \
                    mock.patch.object(adapters.shutil, "which",
                                      return_value="/usr/bin/notes"):
                allowed = adapters.generic_catalog()
                denied = adapters.generic_catalog(
                    {"cua": {"deny": "notes"}})
                safety_off = adapters.generic_catalog(
                    {"cua": {"safety": "false"}})
                builtin_off = adapters.generic_catalog(
                    {"cua": {"deny_builtin": "false"}})
            self.assertIn("notes", allowed)
            self.assertNotIn("notes", denied)
            self.assertIn("seahorse-application", safety_off)
            self.assertIn("seahorse-application", builtin_off)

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

    def test_browseros_shortcut_is_not_blocked_by_unused_chromium_deny(self):
        from wisp.tools import desktop
        cfg = {"cua": {"deny": "chromium"}}
        with mock.patch.object(desktop, "_resolve_apps",
                               return_value={"browser": "chromium"}), \
                mock.patch.object(desktop.shutil, "which",
                                  return_value="/bin/browseros"), \
                mock.patch.object(desktop, "_browseros_live", return_value=True), \
                mock.patch.object(desktop, "_wm_down", return_value=None), \
                mock.patch.object(desktop, "_exec_detached") as run:
            out = desktop.launch("browser", cfg)
        self.assertEqual(out, "LAUNCHED browser -> browseros")
        run.assert_called_once_with("browseros")

    def test_browseros_shortcut_denies_browseros_itself(self):
        from wisp.tools import desktop
        cfg = {"cua": {"deny": "browseros"}}
        with mock.patch.object(desktop, "_resolve_apps",
                               return_value={"browser": "chromium"}), \
                mock.patch.object(desktop.shutil, "which",
                                  return_value="/bin/browseros"), \
                mock.patch.object(desktop, "_browseros_live", return_value=True), \
                mock.patch.object(desktop, "_exec_detached") as run:
            out = desktop.launch("browser", cfg)
        self.assertTrue(out.startswith("REFUSED ("))
        run.assert_not_called()

    def test_denied_chromium_still_blocks_when_browseros_is_not_used(self):
        from wisp.tools import desktop
        cfg = {"cua": {"deny": "chromium"}}
        with mock.patch.object(desktop, "_resolve_apps",
                               return_value={"browser": "chromium"}), \
                mock.patch.object(desktop.shutil, "which",
                                  return_value="/usr/bin/chromium"), \
                mock.patch.object(desktop, "_browseros_live", return_value=False), \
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
