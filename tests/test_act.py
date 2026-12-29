import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")
from wisp import act, tools


class Schemas(unittest.TestCase):
    def test_derives_from_registry(self):
        names = {t["function"]["name"] for t in tools.tool_schemas()}
        assert "launch" in names and "type_text" in names
        assert "agent_spawn" in names
        assert "bogus" not in names

    def test_schema_shape(self):
        for t in tools.tool_schemas():
            assert t["type"] == "function"
            assert t["function"]["parameters"]["type"] == "object"
            assert "arg" in t["function"]["parameters"]["properties"]


class Gate(unittest.TestCase):
    def test_safe_tool_passes(self):
        assert act._gate("launch", "discord", {"agent": {}}, None) is None

    def test_unknown_tool_skipped(self):
        out = act._gate("bogus", "x", {"agent": {}}, None)
        assert out and "SKIPPED" in out

    def test_shell_blocked_when_disabled(self):
        out = act._gate("shell", "xdg-open x", {"agent": {}}, None)
        assert out and "SKIPPED" in out

    def test_shell_denylisted(self):
        cfg = {"agent": {"allow_shell": "true"}}
        out = act._gate("shell", "rm -rf /", cfg, lambda p: True)
        assert out and "REFUSED" in out

    def test_interactive_runs_without_confirm(self):
        with mock.patch("wisp.platform.active_window", return_value={
                "class": "firefox", "title": "Ordinary page"}):
            assert act._gate("click", "10,10", {"agent": {}}, None) is None
            assert act._gate("type_text", "hi", {"agent": {}}, None) is None
            assert act._gate("scroll", "down", {"agent": {}}, None) is None
            assert act._gate("key", "enter", {"agent": {}}, None) is None

    def test_interactive_denylist_still_applies(self):
        out = act._gate("type_text", "rm -rf /", {"agent": {}}, None)
        assert out and "REFUSED" in out

    def test_mutating_skips_without_confirm(self):
        out = act._gate("close", "", {"agent": {}}, None)
        assert out and "SKIPPED" in out

    def test_mutating_runs_when_confirmed(self):
        cfg = {"agent": {}}
        assert act._gate("close", "", cfg, lambda p: True) is None
        out = act._gate("close", "", cfg, lambda p: False)
        assert out and "declined" in out


if __name__ == "__main__":
    unittest.main()
