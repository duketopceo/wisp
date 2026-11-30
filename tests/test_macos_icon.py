"""macOS icon (U5): deterministic contract tests (no real icns output)."""
import pathlib
import stat
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "release" / "icon.sh"
SCRIPT = SCRIPT_PATH.read_text(encoding="utf-8")
MASTER = ROOT / "assets" / "icons" / "hicolor" / "scalable" / "apps" / "wisp.svg"


class MacosIconTest(unittest.TestCase):
    def test_executable(self):
        self.assertTrue(SCRIPT_PATH.stat().st_mode & stat.S_IXUSR)

    def test_master_source_exists(self):
        self.assertTrue(MASTER.is_file())

    def test_iconutil_contract(self):
        self.assertIn("iconutil", SCRIPT)
        self.assertIn("-c icns", SCRIPT)

    def test_master_is_normalised_to_1024(self):
        # Apple's current spec is a 1024 square master, not 960.
        self.assertIn("sips -z 1024 1024", SCRIPT)
        self.assertNotIn("960", SCRIPT)

    def test_slice_sizes_and_retina(self):
        self.assertIn("for size in 16 32 64 128 256 512; do", SCRIPT)
        self.assertIn("icon_${size}x${size}.png", SCRIPT)
        self.assertIn("icon_${size}x${size}@2x.png", SCRIPT)

    def test_svg_rasterisers_named(self):
        for tool in ("rsvg-convert", "cairosvg", "qlmanage"):
            self.assertIn(tool, SCRIPT)

    def test_missing_source_fails_loudly(self):
        self.assertIn("icon source missing", SCRIPT)


if __name__ == "__main__":
    unittest.main()
