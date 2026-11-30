#!/usr/bin/env python3
"""W33: README images exist, are real files, and stay inside a size budget."""
import pathlib
import re
import struct
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "ui"))
import readme_media  # noqa: E402
README = ROOT / "README.md"
MEDIA = ROOT / "assets" / "readme"
BUDGET = 250 * 1024
IMG = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")
# `<picture>` heroes are HTML, not markdown images: src/srcset carry the
# light/dark pair, and GitHub's #gh-…-mode-only fragment is not part of the
# file name.
PIC = re.compile(r'(?:src|srcset)="(assets/readme/[^"\s]+)"')
MODE_FRAGMENT = re.compile(r"#gh-(?:dark|light)-mode-only$")
LINK = re.compile(r"\]\((assets/readme/[^)\s]+\.mp4)\)")
VIDEO_BUDGET = 5 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def linked():
    text = README.read_text("utf-8")
    markdown = [m.group(1) for m in IMG.finditer(text)]
    pictures = [MODE_FRAGMENT.sub("", m.group(1)) for m in PIC.finditer(text)]
    return markdown + pictures


def videos():
    return LINK.findall(README.read_text("utf-8"))


class ReadmeMedia(unittest.TestCase):
    def test_images_are_linked(self):
        self.assertGreaterEqual(len(linked()), 3)

    def test_every_linked_image_exists_in_budget(self):
        for rel in linked():
            self.assertFalse(rel.startswith(("http:", "https:")),
                             f"{rel}: README images must be local files")
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"missing {rel}")
            self.assertLessEqual(p.stat().st_size, BUDGET,
                                 f"{rel} is over {BUDGET} bytes")

    def test_pngs_are_valid_and_not_tiny(self):
        for rel in linked():
            if not rel.endswith(".png"):
                continue
            head = (ROOT / rel).read_bytes()[:24]
            self.assertEqual(head[:8], PNG_MAGIC, f"{rel} is not a PNG")
            w, h = struct.unpack(">II", head[16:24])
            self.assertGreaterEqual(w, 300, rel)
            self.assertGreaterEqual(h, 200, rel)

    def test_svg_heroes_are_valid_vectors(self):
        # A dark/light `<picture>` pair may ship as SVG: it must parse and
        # declare a viewBox wide enough to fill the README column.
        import xml.etree.ElementTree as ET
        for rel in linked():
            if not rel.endswith(".svg"):
                continue
            root = ET.parse(ROOT / rel).getroot()
            box = root.get("viewBox") or ""
            self.assertTrue(box, f"{rel}: no viewBox")
            width = float(box.split()[2])
            self.assertGreaterEqual(width, 1000, rel)

    def test_hero_video_is_local_and_in_budget(self):
        for rel in videos():
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"missing {rel}")
            self.assertLessEqual(p.stat().st_size, VIDEO_BUDGET, rel)
            self.assertIn(rel.replace(".mp4", ".poster.png"), linked(),
                          "a hero video needs its poster image")

    def test_sheets_come_from_current_snapshot_scenes(self):
        # Each README sheet is composed from goldens that snap.py still
        # renders, and is shown in the README.
        for name, (_title, rows) in readme_media.SHEETS.items():
            for row in rows:
                for scale, gid, _cap in row:
                    self.assertTrue((readme_media.GOLDEN / scale / f"{gid}.png").is_file(),
                                    f"{name}: no golden {scale}/{gid}")
            self.assertIn(f"assets/readme/{name}.png", linked())

    def test_sheets_have_the_layout_of_their_goldens(self):
        # Layout only: the committed sheets are palette-quantised and their
        # captions depend on the FreeType build, so pixels are not compared
        # here. `scripts/ui/readme_media.py --check` is the exact comparison.
        try:
            readme_media._pil()
        except ImportError:
            self.skipTest("Pillow is not installed")
        for name in readme_media.SHEETS:
            rel = f"assets/readme/{name}.png"
            w, h = struct.unpack(">II", (ROOT / rel).read_bytes()[16:24])
            self.assertEqual((w, h), readme_media.compose(name).size,
                             f"{rel} layout differs from its goldens; run scripts/ui/readme_media.py")

    def test_no_orphans(self):
        names = {pathlib.Path(r).name for r in linked() + videos()}
        found = {p.name for p in MEDIA.glob("*") if p.is_file()}
        self.assertEqual(found - names, set(),
                         "files in assets/readme not linked from README")


if __name__ == "__main__":
    unittest.main()
