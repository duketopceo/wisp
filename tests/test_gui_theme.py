#!/usr/bin/env python3
"""Theme token, generated singleton, and app QML contract tests."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import struct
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

PAGE_SCENES = {
    "Command": {
        "file": "Command.qml",
        "size": (980, 720),
        "variants": {"empty", "ready", "submitting", "error", "recent"},
    },
    "CommandMinimum": {
        "file": "Command.qml",
        "size": (720, 520),
        "variants": {"ready", "recent"},
    },
    "Run": {
        "file": "Run.qml",
        "size": (980, 720),
        "variants": {"noSelection", "running", "waiting", "failed",
                     "cancelled", "done", "allTasks", "emptyLedger"},
    },
    "RunMinimum": {
        "file": "Run.qml",
        "size": (720, 520),
        "variants": {"running", "allTasks", "empty"},
    },
    "Receipts": {
        "file": "Receipts.qml",
        "size": (980, 720),
        "variants": {"completed", "failed", "unproven", "missingTurn",
                     "missingTrace", "empty", "listLoading", "detailLoading",
                     "noSelection", "noSteps", "listError", "detailError"},
    },
    "ReceiptsMinimum": {
        "file": "Receipts.qml",
        "size": (720, 520),
        "variants": {"completed", "listError", "detailError"},
    },
    "Settings": {
        "file": "Settings.qml",
        "size": (980, 720),
        "variants": {"loading", "empty", "loaded", "dirty", "saving",
                     "saved", "error", "offline", "noMatch", "longKey"},
    },
    "SettingsMinimum": {
        "file": "Settings.qml",
        "size": (720, 520),
        "variants": {"loaded", "error"},
    },
    "Keys": {
        "file": "Keys.qml",
        "size": (980, 720),
        "variants": {"loading", "populated", "partial", "disabled",
                     "unavailable", "error"},
    },
    "KeysMinimum": {
        "file": "Keys.qml",
        "size": (720, 520),
        "variants": {"populated", "partial", "disabled", "unavailable",
                     "error"},
    },
}


def _png_size(path: pathlib.Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(f"{path}: not a PNG")
    return struct.unpack(">II", header[16:24])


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

    def test_every_app_component_is_registered_in_qmldir(self):
        qmldir = APP / "components" / "qmldir"
        declared = {}
        for line in qmldir.read_text().splitlines():
            parts = line.split()
            if not parts or parts[0].startswith("#"):
                continue
            self.assertGreaterEqual(len(parts), 3, line)
            declared[parts[0]] = parts[2]
        self.assertEqual(set(declared), self.components,
                         "components must match qmldir")
        for name, filename in declared.items():
            self.assertEqual(filename, f"{name}.qml")
            self.assertTrue((qmldir.parent / filename).is_file(), filename)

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

    def test_page_scenes_point_at_primary_pages_with_required_states(self):
        for name, expected in PAGE_SCENES.items():
            with self.subTest(scene=name):
                scene = self.scenes.get(name)
                self.assertIsNotNone(scene, name)
                source = scene.get("source", "")
                self.assertTrue(source.startswith("../../../apps/wisp-gui/pages/"),
                                name)
                target = (SCENES.parent / source).resolve()
                self.assertEqual(target, APP / "pages" / expected["file"])
                self.assertTrue(target.is_file(), target)
                self.assertEqual((scene.get("width"), scene.get("height")),
                                 expected["size"], name)
                self.assertEqual(scene.get("mode"), "variant", name)
                self.assertTrue(
                    expected["variants"] <= set(scene["variants"]),
                    f"{name}: missing {expected['variants'] - set(scene['variants'])}")

    def test_ember_ledger_design_note_documents_snapshot_workflow(self):
        note = ROOT / "docs" / "design" / "wisp-gui-ember-ledger.md"
        self.assertTrue(note.is_file(), note)
        text = note.read_text().lower()
        for marker in ("ember ledger", "snap.py update --only /command",
                       "snap.py check --only /command", "wisp_qml",
                       "qt 6", "/runminimum", "/receiptsminimum",
                       "determinate progress"):
            self.assertIn(marker, text, marker)

    def test_page_scenes_have_dimensions_matching_goldens_in_both_themes(self):
        golden = ROOT / "tests" / "qml" / "snapshots"
        for name, scene in self.scenes.items():
            if name not in PAGE_SCENES:
                continue
            pad = scene.get("pad", 10)
            expected = (scene["width"] + 2 * pad, scene["height"] + 2 * pad)
            for variant in sorted(scene["variants"]):
                for mode in ("dark", "light"):
                    path = golden / f"{mode}/1x/{name}__{variant}.png"
                    with self.subTest(scene=name, variant=variant, theme=mode):
                        self.assertTrue(path.exists(), f"missing {path}")
                        self.assertEqual(_png_size(path), expected, path)


if __name__ == "__main__":
    unittest.main()
