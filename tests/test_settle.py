import pathlib
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from wisp import settle              
import frames as fr              


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def source(seq):
    it = iter(seq)
    last = [None]

    def frame():
        try:
            last[0] = next(it)
        except StopIteration:
            pass
        return last[0]
    return frame


def wait_settled(frame, timeout, *, sleep, clock, check=None,
                 window_s=settle.SETTLE_WINDOW_S,
                 threshold=settle.SETTLE_DIFF):
    watch = settle.SettleWatch(frame, window_s=window_s, threshold=threshold)
    end = clock() + timeout
    while True:
        if watch.poll(clock()):
            return True
        if clock() >= end:
            return False
        if check is not None:
            check()
        sleep(watch.poll_s)


class Threshold(unittest.TestCase):
    def test_constant_sits_between_a_blink_and_a_dropdown(self):
        blink = settle.frame_diff(fr.BLANK, fr.BLINK)
        menu = settle.frame_diff(fr.BLANK, fr.MENU)
        self.assertLess(blink, settle.SETTLE_DIFF)
        self.assertGreater(menu, settle.SETTLE_DIFF)
        self.assertAlmostEqual(blink, 0.0007, places=4)
        self.assertAlmostEqual(menu, 0.08, places=2)

    def test_mismatched_or_missing_frames_count_as_changed(self):
        self.assertEqual(settle.frame_diff(b"ab", b"abc"), 1.0)
        self.assertEqual(settle.frame_diff(b"", b"abc"), 1.0)


class Wait(unittest.TestCase):
    def run_wait(self, seq, timeout=10.0, **kw):
        c = Clock()
        got = wait_settled(source(seq), timeout, sleep=c.sleep,
                                  clock=c.now, **kw)
        return got, c.t

    def test_change_then_hold_is_settled_only_after_the_hold_window(self):
        seq = [fr.BLANK, fr.BLANK, fr.MENU] + [fr.MENU] * 20
        got, t = self.run_wait(seq)
        self.assertTrue(got)
                                                                           
        self.assertGreaterEqual(t, 0.6 + settle.SETTLE_WINDOW_S)
        self.assertLess(t, 0.6 + settle.SETTLE_WINDOW_S + 2 * settle.SETTLE_POLL_S)

    def test_continuous_animation_times_out_not_settled(self):
        seq = [fr.BLANK, fr.MENU] * 40
        got, t = self.run_wait(seq, timeout=5.0)
        self.assertFalse(got)
        self.assertGreaterEqual(t, 5.0)

    def test_a_screen_that_never_changes_is_not_settled(self):
        self.assertFalse(self.run_wait([fr.BLANK] * 50, timeout=5.0)[0])

    def test_a_blinking_cursor_alone_is_not_a_change(self):
        self.assertFalse(self.run_wait([fr.BLANK, fr.BLINK] * 30,
                                       timeout=5.0)[0])

    def test_a_dead_frame_source_never_settles(self):
        self.assertFalse(self.run_wait([None] * 50, timeout=3.0)[0])

    def test_check_hook_runs_between_polls(self):
        c = Clock()
        calls = []
        wait_settled(source([fr.BLANK] * 9), 1.0, sleep=c.sleep,
                            clock=c.now, check=lambda: calls.append(1))
        self.assertTrue(calls)


class WaitChanged(unittest.TestCase):

    def run_wait(self, frames, timeout=1.5, baseline=fr.BLANK):
        c = Clock()
        got = settle.wait_changed(baseline, timeout, frame=source(frames),
                                  sleep=c.sleep, clock=c.now)
        return got, c.t

    def test_a_changed_frame_returns_true_early(self):
        got, t = self.run_wait([fr.BLANK, fr.BLANK, fr.MENU])
        self.assertTrue(got)
        self.assertLess(t, 1.0)

    def test_no_change_times_out_false(self):
        got, t = self.run_wait([fr.BLANK] * 50)
        self.assertIs(got, False)
        self.assertGreaterEqual(t, 1.5)

    def test_blinking_cursor_is_not_a_change(self):
        self.assertIs(self.run_wait([fr.BLANK, fr.BLINK] * 30)[0], False)

    def test_unreadable_frames_are_unknown_not_unchanged(self):
        self.assertIsNone(self.run_wait([None] * 50)[0])
        self.assertIsNone(self.run_wait([fr.BLANK] * 5, baseline=None)[0])


class Grim(unittest.TestCase):
    PPM = b"P6\n2 1\n255\n\x0a\x0a\x0a\xff\xff\xff"

    def test_ppm_becomes_luma_even_when_pixels_look_like_whitespace(self):
        self.assertEqual(settle._gray(self.PPM), b"\x0a\xff")
        self.assertIsNone(settle._gray(b"P6\n2 1\n255\n\x00"))
        self.assertIsNone(settle._gray(b"junk"))

    def test_grim_frame_asks_for_the_active_window_downsampled(self):
        done = subprocess.CompletedProcess([], 0, stdout=self.PPM)
        with mock.patch("subprocess.run", return_value=done) as run:
            got = settle.grim_frame({"at": [10, 20], "size": [300, 200]})
        self.assertEqual(got, b"\x0a\xff")
        cmd = run.call_args[0][0]
        self.assertIn("0.05", cmd)
        self.assertEqual(cmd[cmd.index("-g") + 1], "10,20 300x200")

    def test_grim_missing_or_failing_gives_no_frame(self):
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            self.assertIsNone(settle.grim_frame())
        bad = subprocess.CompletedProcess([], 1, stdout=b"")
        with mock.patch("subprocess.run", return_value=bad):
            self.assertIsNone(settle.grim_frame())


class Changed(unittest.TestCase):
    def test_box_covers_exactly_the_changed_pixels_inside_the_area(self):
        a = bytes(40 * 30 * 3)
        b = bytearray(a)
        for x, y in ((5, 6), (9, 12), (35, 2)):
            b[(y * 40 + x) * 3 + 1] = 9
        self.assertEqual(settle.changed_box(a, bytes(b), 40, (0, 0, 30, 30)),
                         (5, 6, 10, 13))
        self.assertIsNone(settle.changed_box(a, bytes(b), 40, (10, 14, 30, 30)))

    def test_capture_asks_grim_for_the_region_at_the_progress_scale(self):
        ppm = b"P6\n2 1\n255\n" + bytes(6)
        done = subprocess.CompletedProcess([], 0, stdout=ppm)
        with mock.patch("subprocess.run", return_value=done) as run:
            got = settle.grim_rgb((10, 20, 4, 2), 0.5)
        self.assertEqual(got, (2, 1, bytes(6), (10, 20, 4, 2)))
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[cmd.index("-s") + 1], "0.5")
        self.assertEqual(cmd[cmd.index("-g") + 1], "10,20 4x2")

    def test_failed_capture_is_none(self):
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            self.assertIsNone(settle.grim_rgb((0, 0, 4, 2), 0.5))


if __name__ == "__main__":
    unittest.main()
