#!/usr/bin/env python3
import importlib.machinery
import importlib.util
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import config, hotkeys


def _wispd():
    path = str(ROOT / "wispd")
    loader = importlib.machinery.SourceFileLoader("wispd_keys", path)
    spec = importlib.util.spec_from_loader("wispd_keys", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _bind(combo, desc, arg="", **extra):
    bits = {"SHIFT": 1, "CAPS": 2, "CTRL": 4, "CONTROL": 4,
            "ALT": 8, "SUPER": 64, "WIN": 64, "MOD4": 64, "LOGO": 64,
            "SHIFT_L": 1, "SHIFT_R": 1, "CTRL_L": 4, "CTRL_R": 4,
            "CONTROL_L": 4, "CONTROL_R": 4, "ALT_L": 8, "ALT_R": 8,
            "SUPER_L": 64, "SUPER_R": 64, "WIN_L": 64, "WIN_R": 64,
            "MOD4_L": 64, "MOD4_R": 64, "LOGO_L": 64, "LOGO_R": 64}
    parts = [p.strip().upper() for p in combo.split("+")]
    mask = sum(bits.get(p, 0) for p in parts[:-1])
    return {"modmask": mask, "key": parts[-1], "description": desc,
            "arg": arg, **extra}


def _live(combo="SUPER + D"):
    return [
        _bind(combo, "Wisp push-to-talk (hold)", "wisp-trigger start"),
        _bind(combo, "Wisp push-to-talk (release)", "wisp-trigger stop",
              release=True),
        _bind("SUPER + ALT + C", "Wisp cancel listening or stop Wisp",
              "wisp-trigger cancel"),
        _bind("SUPER + ALT + D", "Wisp rate last answer wrong",
              "wispd label set incorrect"),
        _bind("CONTROL", "wisp: composer", "wisp-trigger tap down"),
        _bind("CONTROL", "wisp: composer", "wisp-trigger tap up",
              release=True),
    ]


class TestChords(unittest.TestCase):
    def test_defaults_are_distinct(self):
        self.assertEqual(hotkeys.talk_chord({}), "SUPER + D")
        self.assertEqual(hotkeys.rate_chord({}), "SUPER + ALT + D")
        self.assertEqual(hotkeys.cancel_chord({}), "SUPER + ALT + C")

    def test_cancel_avoids_the_talk_key_and_composer_fallback(self):
        cfg = {"hotkey": {"mod": "SUPER", "key": "C", "cancel_key": "C"}}
        self.assertEqual(hotkeys.cancel_chord(cfg), "SUPER + ALT + V")
        cfg = {"hotkey": {"mod": "ALT", "key": "C", "cancel_key": "C"}}
        self.assertEqual(hotkeys.cancel_chord(cfg), "ALT + CTRL + X")

    def test_cancel_avoids_composer_fallback(self):
        cfg = {"hotkey": {"mod": "SUPER", "key": "D", "cancel_key": "X"}}
        self.assertEqual(hotkeys.cancel_chord(cfg), "SUPER + ALT + C")

    def test_custom_cancel_key_is_respected(self):
        cfg = {"hotkey": {"mod": "SUPER", "key": "D", "cancel_key": "F"}}
        self.assertEqual(hotkeys.cancel_chord(cfg), "SUPER + ALT + F")

    def test_chord_identity_ignores_modifier_order_and_aliases(self):
        self.assertEqual(hotkeys.chord_identity("ALT + SUPER + D"),
                         hotkeys.chord_identity("SUPER + MOD1 + D"))
        self.assertEqual(hotkeys.chord_identity("LOGO + D"),
                         hotkeys.chord_identity("WIN + D"))

    def test_side_specific_alt_is_distinct_and_aliases_match(self):
        side = hotkeys.chord_identity("ALT_R + CTRL + C")
        self.assertNotEqual(side, hotkeys.chord_identity("CTRL + C"))
        self.assertNotEqual(side, hotkeys.chord_identity("ALT + CTRL + C"))
        self.assertNotEqual(side, hotkeys.chord_identity("ALT_L + CTRL + C"))
        self.assertEqual(side, hotkeys.chord_identity("CTRL + ALT_R + C"))
        self.assertEqual(hotkeys.chord_identity("ALT + SUPER + D"),
                         hotkeys.chord_identity("MOD1 + WIN + D"))
        self.assertEqual(hotkeys.chord_identity("CONTROL_R + ALT_R + C"),
                         hotkeys.chord_identity("CTRL_R + ALT_R + C"))

    def test_side_specific_alt_uses_ctrl_for_rate_and_cancel(self):
        for mod in ("ALT_R", "MOD1"):
            cfg = {"hotkey": {"mod": mod, "key": "D", "cancel_key": "C"}}
            self.assertEqual(hotkeys.rate_chord(cfg), f"{mod} + CTRL + D")
            self.assertEqual(hotkeys.cancel_chord(cfg), f"{mod} + CTRL + C")

    def test_empty_fallback_is_preserved(self):
        cfg = {"hotkey": {"mod": "SUPER", "key": "D", "cancel_key": "C"},
               "composer": {"fallback_chord": ""}}
        self.assertEqual(hotkeys.cancel_chord(cfg), "SUPER + ALT + C")


class TestInventory(unittest.TestCase):
    def action(self, out, name):
        return next(a for a in out["actions"] if a["id"] == name)

    def test_ready_actions_from_live_hyprland_binds(self):
        out = hotkeys.inventory({}, _live(), True)
        self.assertTrue(out["hyprland"])
        self.assertEqual(len(out["binds"]), 6)
        self.assertEqual(out["hotkey"]["chord"], "SUPER+D")
        for name in ("talk", "cancel", "composer", "rate"):
            self.assertEqual(self.action(out, name)["state"], "ready", name)
        self.assertEqual(self.action(out, "talk")["keys"], "SUPER + D")
        self.assertEqual(self.action(out, "cancel")["keys"], "SUPER + ALT + C")
        self.assertEqual(self.action(out, "composer")["keys"],
                         "Double-tap Control")
        self.assertEqual(self.action(out, "composer")["fallback"],
                         "SUPER + ALT + X")
        self.assertEqual(self.action(out, "escape")["state"], "in_turn")
        self.assertEqual(self.action(out, "choices")["keys"], "1–9  /  Enter")

    def test_side_specific_binds_report_ready_from_modmask(self):
        cfg = {"hotkey": {"mod": "ALT_R", "key": "D", "cancel_key": "C"}}
        live = [
            _bind("ALT_R + D", "Wisp push-to-talk (hold)",
                  "wisp-trigger start"),
            _bind("ALT_R + D", "Wisp push-to-talk (release)",
                  "wisp-trigger stop", release=True),
            _bind("ALT_R + CTRL + C",
                  "Wisp cancel listening or stop Wisp",
                  "wisp-trigger cancel"),
            _bind("ALT_R + CTRL + D", "Wisp rate last answer wrong",
                  "wispd label set incorrect"),
            _bind("CONTROL", "wisp: composer", "wisp-trigger tap down"),
            _bind("CONTROL", "wisp: composer", "wisp-trigger tap up",
                  release=True),
        ]
        out = hotkeys.inventory(cfg, live, True)
        for name in ("talk", "cancel", "composer", "rate"):
            self.assertEqual(self.action(out, name)["state"], "ready", name)
        self.assertEqual(self.action(out, "cancel")["keys"],
                         "ALT_R + CTRL + C")

    def test_stale_chords_are_not_reported_ready(self):
        live = _live("SUPER + Q")
        out = hotkeys.inventory({}, live, True)
        self.assertEqual(self.action(out, "talk")["state"], "not_installed")
        out = hotkeys.inventory(
            {"hotkey": {"mod": "SUPER", "key": "D", "cancel_key": "F"}},
            _live(), True)
        self.assertEqual(self.action(out, "cancel")["state"],
                         "not_installed")
        self.assertEqual(self.action(out, "cancel")["keys"],
                         "SUPER + ALT + F")

    def test_partial_and_not_installed_states(self):
        only_hold = _live()[:1]
        out = hotkeys.inventory({}, only_hold, True)
        talk = self.action(out, "talk")
        self.assertEqual(talk["state"], "partial")
        self.assertIn("release bind missing", talk["detail"])
        out = hotkeys.inventory({}, [], True)
        for name in ("talk", "cancel", "composer", "rate"):
            self.assertEqual(self.action(out, name)["state"],
                             "not_installed", name)

    def test_unavailable_without_hyprland_and_disabled_composer(self):
        out = hotkeys.inventory({}, [], False)
        for name in ("talk", "cancel", "composer", "rate"):
            self.assertEqual(self.action(out, name)["state"], "unavailable")
            self.assertEqual(self.action(out, name)["detail"],
                             "Not verified in this session")
        out = hotkeys.inventory({"composer": {"enabled": "false"}}, [], False)
        composer = self.action(out, "composer")
        self.assertEqual(composer["state"], "disabled")
        self.assertEqual(composer["detail"], "Turned off in Settings")


    def test_only_one_control_phase_is_partial(self):
        live = _live()
        live[4] = _bind("CONTROL", "wisp: composer",
                        "wisp-trigger tap down")
        live = [b for b in live if "tap up" not in b["arg"]]
        out = hotkeys.inventory({}, live, True)
        self.assertEqual(self.action(out, "composer")["state"], "partial")

    def test_fallback_chord_is_reported_as_actual_binding(self):
        live = [b for b in _live() if "tap down" not in b["arg"]
                and "tap up" not in b["arg"]]
        live.append(_bind("ALT + SUPER + X", "wisp: composer",
                          "wisp-trigger tap open"))
        out = hotkeys.inventory({}, live, True)
        composer = self.action(out, "composer")
        self.assertEqual(composer["state"], "ready")
        self.assertEqual(composer["keys"], "SUPER + ALT + X")
        self.assertEqual(composer["fallback"], "")
        self.assertIn("fallback chord registered", composer["detail"])

    def test_missing_release_bind_is_partial(self):
        live = _live()[1:]
        talk = self.action(hotkeys.inventory({}, live, True), "talk")
        self.assertEqual(talk["state"], "partial")
        self.assertIn("hold bind missing", talk["detail"])

class TestInstallBinds(unittest.TestCase):
    def setUp(self):
        self.w = _wispd()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = pathlib.Path(self.tmp.name)
        self.hypr = self.home / ".config" / "hypr"
        self.hypr.mkdir(parents=True)
        self.file = self.hypr / "bindings.lua"
        self.file.write_text('o.bind("SUPER + Q", "Quit", '
                             '{ launch = "true" })\n')
        self.env = mock.patch.dict("os.environ", {
            "WISP_OS": "linux", "HYPRLAND_INSTANCE_SIGNATURE": "test",
            "XDG_CURRENT_DESKTOP": "Hyprland"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.home_patch = mock.patch.object(config, "HOME", self.home)
        self.home_patch.start()
        self.addCleanup(self.home_patch.stop)
        self.run_patch = mock.patch.object(self.w.subprocess, "run")
        self.run = self.run_patch.start()
        self.addCleanup(self.run_patch.stop)

    def text(self):
        return self.file.read_text()

    def test_install_adds_all_binds_once_and_preserves_unrelated(self):
        self.w.install_bind({})
        text = self.text()
        for marker in ("wisp-trigger start", "wisp-trigger stop",
                       "wisp-trigger cancel", "label set incorrect",
                       '"SUPER + Q"'):
            self.assertEqual(text.count(marker), 1, marker)
        self.assertIn('"SUPER + ALT + C"', text)
        self.assertIn('"SUPER + D"', text)
        reloads = self.run.call_count
        self.w.install_bind({})
        self.assertEqual(self.text(), text)
        self.assertEqual(self.run.call_count, reloads)

    def test_changed_hotkeys_replace_stale_own_binds(self):
        self.w.install_bind({})
        cfg = {"hotkey": {"mod": "ALT", "key": "F", "cancel_key": "C"}}
        self.w.install_bind(cfg)
        text = self.text()
        for marker in ("wisp-trigger start", "wisp-trigger stop",
                       "wisp-trigger cancel", "label set incorrect"):
            self.assertEqual(text.count(marker), 1, marker)
        self.assertEqual(text.count('o.bind("ALT + F"'), 2)
        self.assertEqual(text.count('o.bind("ALT + CTRL + F"'), 1)
        self.assertEqual(text.count('o.bind("ALT + CTRL + C"'), 1)
        self.assertNotIn('o.bind("SUPER + D"', text)
        self.assertNotIn('o.bind("SUPER + ALT + D"', text)
        self.assertEqual(text.count('o.bind("SUPER + Q"'), 1)
        self.assertEqual(text.count("-- Wisp push-to-talk"), 1)

    def test_duplicate_stale_binds_are_collapsed(self):
        self.file.write_text(
            'o.bind("SUPER + D", "Wisp push-to-talk (hold)", '
            '{ launch = "/x/wisp-trigger start" })\n'
            'o.bind("SUPER + D", "Wisp push-to-talk (hold)", '
            '{ launch = "/x/wisp-trigger start" })\n'
            'o.bind("SUPER + D", "Wisp push-to-talk (release)", '
            '{ launch = "/x/wisp-trigger stop" }, { release = true })\n'
            'o.bind("SUPER + ALT + C", "Old cancel", '
            '{ launch = "/x/wisp-trigger cancel" })\n'
            'o.bind("SUPER + ALT + D", "Old rate", '
            '{ launch = "/x/wispd label set incorrect" })\n')
        self.w.install_bind({})
        text = self.text()
        for marker in ("wisp-trigger start", "wisp-trigger stop",
                       "wisp-trigger cancel", "label set incorrect"):
            self.assertEqual(text.count(marker), 1, marker)
        self.assertNotIn("/x/", text)

    def test_conflict_detection_ignores_modifier_order(self):
        self.file.write_text('o.bind("ALT + SUPER + C", "Something", '
                             '{ launch = "true" })\n')
        self.w.install_bind({})
        text = self.text()
        self.assertNotIn("wisp-trigger cancel", text)
        self.assertIn('"Something"', text)

    def test_cancel_conflict_is_not_installed(self):
        self.file.write_text('o.bind("SUPER + ALT + C", "Something", '
                             '{ launch = "true" })\n')
        self.w.install_bind({})
        text = self.text()
        self.assertNotIn("wisp-trigger cancel", text)
        self.assertIn('"Something"', text)
        self.assertEqual(text.count("wisp-trigger start"), 1)
        self.assertEqual(text.count("label set incorrect"), 1)

    def test_side_specific_cancel_avoids_generic_fallback_binds(self):
        cfg = {"hotkey": {"mod": "ALT_R", "key": "D",
                         "cancel_key": "C"}}
        for fallback in ("CTRL + C", "ALT + CTRL + C",
                         "ALT_L + CTRL + C"):
            self.file.write_text(
                f'o.bind("{fallback}", "Something", '
                "{ launch = \"true\" })\n")
            self.w.install_bind(cfg)
            text = self.text()
            self.assertIn('o.bind("ALT_R + CTRL + C"', text, fallback)
            self.assertEqual(text.count("wisp-trigger cancel"), 1, fallback)
            self.assertIn('"Something"', text, fallback)

    def test_side_specific_cancel_conflict_suppresses_cancel(self):
        cfg = {"hotkey": {"mod": "ALT_R", "key": "D",
                         "cancel_key": "C"}}
        self.file.write_text(
            'o.bind("CTRL + ALT_R + C", "Something", '
            '{ launch = "true" })\n')
        self.w.install_bind(cfg)
        text = self.text()
        self.assertNotIn("wisp-trigger cancel", text)
        self.assertIn('"Something"', text)
        self.assertEqual(text.count("wisp-trigger start"), 1)
        self.assertEqual(text.count("label set incorrect"), 1)

    def test_talk_key_c_gets_noncolliding_cancel_chord(self):
        cfg = {"hotkey": {"mod": "SUPER", "key": "C", "cancel_key": "C"}}
        self.w.install_bind(cfg)
        text = self.text()
        self.assertIn('o.bind("SUPER + ALT + C", "Wisp rate last answer wrong"',
                      text)
        self.assertIn('o.bind("SUPER + ALT + V", "Wisp cancel listening',
                      text)


class TestOfflineTrigger(unittest.TestCase):
    def test_explicit_trigger_phases_never_start_a_second_listener(self):
        w = _wispd()
        with mock.patch.object(w.ipc, "send", side_effect=ConnectionError), \
                mock.patch.object(w.pipeline, "run_listen") as run:
            for phase in ("start", "stop", "cancel"):
                self.assertEqual(w.cmd_trigger({}, phase), 1, phase)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
