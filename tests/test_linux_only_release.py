import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
RELEASE = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
ACTIVE_DOCS = (
    "README.md", "INDEX.md", "PRODUCT.md", "ROADMAP.md",
    "docs/INSTALL.md", "docs/README.md", "docs/RELEASING.md",
)


class LinuxOnlyReleaseTest(unittest.TestCase):
    def test_release_workflow_has_no_macos_jobs_or_artifacts(self):
        for token in ("mac-dmg", "macos-", "macos", "darwin", ".dmg"):
            self.assertNotIn(token, RELEASE.lower(), token)
        self.assertIn("needs: [eval-gate, build, plugin]", RELEASE)
        self.assertIn("linux-x86_64", RELEASE)
        self.assertIn("linux-aarch64", RELEASE)

    def test_macos_packaging_files_are_removed(self):
        for name in (
            "scripts/release/macos.py", "scripts/release/dmg.sh",
            "scripts/release/icon.sh", "docs/MACOS.md",
            "tests/test_macos_dmg.py", "tests/test_macos_icon.py",
            "tests/test_macos_packaging.py", "tests/test_macos_workflow.py",
            "assets/readme/hero-dmg.svg", "assets/readme/hero-dmg-light.svg",
        ):
            self.assertFalse((ROOT / name).exists(), name)

    def test_cargo_config_has_no_darwin_targets(self):
        configs = [p for p in ROOT.rglob("Cargo.toml") if "target" not in p.parts]
        configs += list(ROOT.glob("**/.cargo/config*"))
        for path in configs:
            if ".git" not in path.parts:
                self.assertNotIn("apple-darwin", path.read_text(encoding="utf-8"), path)

    def test_active_docs_have_no_macos_install_path(self):
        for name in ACTIVE_DOCS:
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(doc=name):
                self.assertNotIn("MACOS.md", text)
                self.assertNotIn("Apple Silicon", text)
                self.assertNotIn(".dmg", text)
                self.assertNotIn("mac-dmg", text)
                self.assertNotIn("drag Wisp to Applications", text)
                self.assertNotIn("macos-latest", text)


if __name__ == "__main__":
    unittest.main()
