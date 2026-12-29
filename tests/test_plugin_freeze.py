import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load():
    path = ROOT / "scripts" / "check-plugin-freeze.py"
    spec = importlib.util.spec_from_file_location("check_plugin_freeze", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PluginFreezeTest(unittest.TestCase):
    def setUp(self):
        self.mod = load()

    def test_frozen_plugin_feature_change_fails(self):
        hits = self.mod.violating(["shell-plugin/Panel.qml"], [], True)
        self.assertEqual(hits, ["shell-plugin/Panel.qml"])

    def test_non_plugin_change_passes(self):
        self.assertEqual(
            self.mod.violating(["wisp/act.py", "docs/x.md"], [], True), [])

    def test_security_label_allows_plugin_fix(self):
        hits = self.mod.violating(
            ["shell-plugin/Panel.qml"], ["plugin-security-fix"], True)
        self.assertEqual(hits, [])

    def test_unfrozen_plugin_allows_changes(self):
        self.assertEqual(
            self.mod.violating(["shell-plugin/Panel.qml"], [], False), [])

    def test_marker_file_itself_is_exempt(self):
        self.assertEqual(
            self.mod.violating(["shell-plugin/FROZEN.md"], [], True), [])

    def test_non_pr_run_can_skip_enforcement(self):
        self.assertEqual(
            self.mod.violating(
                ["shell-plugin/Panel.qml"], [], True, enforce=False), [])

    def test_cli_can_skip_enforcement(self):
        self.assertEqual(
            self.mod.main([
                "--enforce", "false", "--paths", "shell-plugin/Panel.qml"]),
            0)

    def test_marker_activates_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.assertFalse(self.mod.is_frozen(root))
            marker = root / "shell-plugin" / "FROZEN.md"
            marker.parent.mkdir()
            marker.write_text("frozen\n")
            self.assertTrue(self.mod.is_frozen(root))


if __name__ == "__main__":
    unittest.main()
