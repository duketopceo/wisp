#!/usr/bin/env python3
"""Theme token, generated singleton, and app QML contract tests."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import theme

APP = ROOT / "apps" / "wisp-gui"
TOKENS = APP / "theme" / "tokens.json"
THEME_QML = APP / "theme" / "Theme.qml"
SCENES = ROOT / "tests" / "qml" / "harness" / "scenes.json"
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def _load_gen_theme():
    spec = importlib.util.spec_from_file_location(
        "gen_theme", ROOT / "scripts" / "ui" / "gen_theme.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestTokens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tokens = json.loads(TOKENS.read_text())

    def test_required_sections_and_themes(self):
        for key in ("version", "font", "space", "radius", "motion", "themes"):
            self.assertIn(key, self.tokens)
        self.assertEqual(set(self.tokens["themes"]), {"dark", "light"})
        for section in ("font", "space", "radius", "motion"):
            self.assertTrue(self.tokens[section], section)

    def test_text_contrast_passes_in_every_theme(self):
        for name, palette in self.tokens["themes"].items():
            for bg in ("canvas", "surface", "raised"):
                self.assertGreaterEqual(
                    theme.contrast(palette["ink"], palette[bg]), 7.0,
                    f"{name}: ink on {bg}")
                self.assertGreaterEqual(
                    theme.contrast(palette["inkMuted"], palette[bg]), 4.5,
                    f"{name}: inkMuted on {bg}")

    def test_state_and_button_contrast_passes(self):
        for name, palette in self.tokens["themes"].items():
            for state in ("ok", "fail", "warn", "info"):
                self.assertGreaterEqual(
                    theme.contrast(palette[state], palette["surface"]), 4.5,
                    f"{name}: {state} on surface")
            self.assertGreaterEqual(
                theme.contrast(palette["accentInk"], palette["accent"]), 4.5,
                f"{name}: accent button")
            self.assertGreaterEqual(
                theme.contrast(palette["accentInk"], palette["fail"]), 4.5,
                f"{name}: danger button")


class TestThemeQml(unittest.TestCase):
    def test_theme_qml_matches_generator(self):
        mod = _load_gen_theme()
        self.assertEqual(
            THEME_QML.read_text(), mod.render(json.loads(TOKENS.read_text())),
            "run scripts/ui/gen_theme.py")

    def test_theme_module_is_a_singleton(self):
        self.assertIn("singleton Theme 1.0 Theme.qml",
                      (APP / "theme" / "qmldir").read_text())
        self.assertIn("pragma Singleton", THEME_QML.read_text())

    def test_app_qml_has_no_hardcoded_colors(self):
        files = [p for p in APP.rglob("*.qml") if p != THEME_QML]
        self.assertTrue(files)
        for p in files:
            src = p.read_text()
            self.assertIsNone(HEX.search(src), f"{p}: use Theme tokens")


class TestAppScenes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenes = json.loads(SCENES.read_text())
        cls.components = {p.stem for p in (APP / "components").glob("*.qml")}

    def test_every_app_component_has_a_scene(self):
        self.assertEqual(self.components - set(self.scenes), set())

    def test_new_scenes_point_at_app_components(self):
        for name in self.components:
            scene = self.scenes[name]
            source = scene.get("source", "")
            self.assertTrue(source.startswith("../../../apps/wisp-gui/"), name)
            target = (SCENES.parent / source).resolve()
            self.assertTrue(target.is_file(), target)

    def test_every_app_scene_has_both_theme_goldens(self):
        golden = ROOT / "tests" / "qml" / "snapshots"
        for name, scene in self.scenes.items():
            if not name.startswith("W"):
                continue
            for variant in scene["variants"]:
                for mode in ("dark", "light"):
                    path = golden / f"{mode}/1x/{name}__{variant}.png"
                    self.assertTrue(path.exists(), f"missing {path}")


if __name__ == "__main__":
    unittest.main()
