#!/usr/bin/env python3
"""The screenshot pipeline encodes once: the normalize pass writes the
model's JPEG beside the PNG, and model_image uses that JPEG instead of
decoding the PNG a second time. A JPEG older than its PNG (the PNG was
changed after normalize) is never used."""
import base64
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import points  # noqa: E402
from wisp.tools import system  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


class Sidecar(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.png = self.d / "shot-1.png"
        import struct
        self.png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
                             + struct.pack(">II", 3456, 2234))
        self.jpg = pathlib.Path(system._model_jpeg(self.png))

    def tearDown(self):
        for p in self.d.iterdir():
            p.unlink()
        self.d.rmdir()

    def test_a_fresh_sidecar_is_used_without_a_second_encode(self):
        self.jpg.write_bytes(JPEG)
        with mock.patch.object(system.shutil, "which",
                               return_value="/usr/bin/magick"), \
                mock.patch.object(system._cancel, "run") as run:
            url = system.model_image(self.png)
        run.assert_not_called()
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        self.assertEqual(base64.b64decode(url.split(",", 1)[1]), JPEG)
        self.assertFalse(self.jpg.exists())     # consumed once

    def test_a_sidecar_older_than_its_png_is_ignored(self):
        self.jpg.write_bytes(JPEG)
        old = time.time() - 60
        os.utime(self.jpg, (old, old))

        def run(argv, **kw):
            pathlib.Path(argv[-1]).write_bytes(b"\xff\xd8re-encoded")
            return mock.Mock(returncode=0)
        with mock.patch.object(system.shutil, "which",
                               return_value="/usr/bin/magick"), \
                mock.patch.object(system._cancel, "run",
                                  side_effect=run) as r:
            url = system.model_image(self.png)
        r.assert_called_once()
        self.assertEqual(base64.b64decode(url.split(",", 1)[1]),
                         b"\xff\xd8re-encoded")

    def test_a_truncated_png_header_does_not_crash_normalize(self):
        self.png.write_bytes(b"\x89PNG\r\n\x1a\nshort")
        with mock.patch.object(system.shutil, "which",
                               return_value="/usr/bin/magick"), \
                mock.patch.object(points, "monitors", return_value=[]), \
                mock.patch.object(points, "logical_bbox",
                                  return_value=(0, 0, 1728, 1117)), \
                mock.patch.object(system._cancel, "run",
                                  return_value=mock.Mock(returncode=0)):
            self.assertEqual(system._normalize_shot(self.png), (0, 0))

    def test_normalize_writes_png_and_model_jpeg_in_one_pass(self):
        argv = []

        def run(a, **kw):
            argv.append(a)
            return mock.Mock(returncode=0)
        with mock.patch.object(system.shutil, "which",
                               return_value="/usr/bin/magick"), \
                mock.patch.object(points, "monitors", return_value=[]), \
                mock.patch.object(points, "logical_bbox",
                                  return_value=(0, 0, 1728, 1117)), \
                mock.patch.object(system._cancel, "run", side_effect=run):
            self.assertEqual(system._normalize_shot(self.png), (0, 0))
        self.assertEqual(len(argv), 1)          # one magick process
        a = argv[0]
        self.assertIn("-write", a)
        self.assertEqual(a[a.index("-write") + 1], str(self.png))
        self.assertEqual(a[-1], str(self.jpg))
        self.assertIn("png:compression-level=1", a)
        self.assertIn("1728x1117!", a)


class NormalizeFontAndLuma(unittest.TestCase):
    """The grid font is a fallback for a failed draw, and the blank
    check's luma comes from the same magick pass only when asked."""

    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.png = self.d / "screen.png"
        self.png.write_bytes(b"\x89PNG\r\n\x1a\n")
        self.font = self.d / "Sans.ttf"
        self.font.write_bytes(b"ttf")
        system._GRID_FONT = None
        self.addCleanup(setattr, system, "_GRID_FONT", None)

    def tearDown(self):
        for p in self.d.iterdir():
            p.unlink()
        self.d.rmdir()

    def normalize(self, rcs, font=None, **kw):
        argv = []
        rcs = list(rcs)
        font = str(self.font) if font is None else font

        def run(a, **k):
            argv.append(list(a))
            return mock.Mock(returncode=rcs.pop(0) if rcs else 0)
        fc = mock.Mock(returncode=0 if font else 1, stdout=font or "")
        with mock.patch.object(system.shutil, "which",
                               return_value="/usr/bin/magick"), \
                mock.patch.object(points, "monitors", return_value=[]), \
                mock.patch.object(points, "logical_bbox",
                                  return_value=(0, 0, 1728, 1117)), \
                mock.patch.object(system._cancel, "run", side_effect=run), \
                mock.patch.object(system.subprocess, "run",
                                  return_value=fc) as fcm:
            got = system._normalize_shot(self.png, **kw)
        return got, argv, fcm

    def test_a_first_time_success_has_no_font_and_asks_fontconfig_nothing(self):
        got, argv, fcm = self.normalize([0])
        self.assertEqual(got, (0, 0))
        self.assertEqual(len(argv), 1)
        self.assertNotIn("-font", argv[0])
        fcm.assert_not_called()

    def test_a_failed_draw_retries_once_with_a_font_and_keeps_it(self):
        got, argv, _ = self.normalize([1, 0])
        self.assertEqual(got, (0, 0))
        self.assertEqual(len(argv), 2)
        self.assertNotIn("-font", argv[0])
        a = argv[1]
        self.assertEqual(a[a.index("-font") + 1], str(self.font))
        self.assertLess(a.index("-font"), a.index("-draw"))
        _, later, fcm = self.normalize([0])          # same process
        self.assertIn("-font", later[0])
        fcm.assert_not_called()

    def test_a_font_that_does_not_help_is_not_kept(self):
        got, argv, _ = self.normalize([1, 1])
        self.assertIsNone(got)
        self.assertEqual(len(argv), 2)
        self.assertEqual(system._GRID_FONT, "")      # fallback cleared
        _, later, fcm = self.normalize([0])          # same process
        self.assertNotIn("-font", later[0])
        fcm.assert_not_called()

    def test_no_font_to_be_had_means_no_retry_and_none(self):
        got, argv, _ = self.normalize([1], font="")
        self.assertIsNone(got)
        self.assertEqual(len(argv), 1)

    def test_without_the_opt_in_no_gray_copy_is_written(self):
        _, argv, _ = self.normalize([0])
        self.assertFalse(any(str(x).startswith("gray:") for x in argv[0]))

    def test_the_opt_in_writes_a_uniquely_named_pre_grid_gray_copy(self):
        _, a1, _ = self.normalize([0], levels=True)
        _, a2, _ = self.normalize([0], levels=True)
        g1 = [x for x in a1[0] if str(x).startswith("gray:")]
        g2 = [x for x in a2[0] if str(x).startswith("gray:")]
        self.assertEqual(len(g1), 1)
        self.assertNotEqual(g1, g2)                  # concurrent-safe names
        a = a1[0]
        self.assertLess(a.index(g1[0]), a.index("-draw"))   # before grid
        self.assertEqual(list(self.d.glob("*.gray")), [])   # cleaned up


if __name__ == "__main__":
    unittest.main()
