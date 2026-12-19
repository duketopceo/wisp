#!/usr/bin/env python3
import os
import pathlib
import sys
import time
import unittest
import unittest.mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import cancel, realinput              


def _pipe():
    return os.pipe()


def _wait_for(fn, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.01)
    return False


class EvdevWatch(unittest.TestCase):
    def setUp(self):
        self._opened = []

    def tearDown(self):
        for fd in self._opened:
            try:
                os.close(fd)
            except OSError:
                pass

    def _watch(self, devices):
        for _r, w in devices:
            self._opened.append(w)
        w = realinput.Watch(devices=[r for r, _w in devices])
        self.addCleanup(w.close)
        return w

    def test_real_input_yields_once_armed(self):
        w = self._watch([_pipe()])
        self.assertEqual(w.start(), "evdev")
        w.arm()
        os.write(self._opened[0], b"\0" * 24)
        self.assertTrue(_wait_for(w.yielded))
        self.assertRaises(cancel.Cancelled, w.check)

    def test_input_before_arm_never_yields(self):
                                                                    
                                                                        
        w = self._watch([_pipe()])
        w.start()
        os.write(self._opened[0], b"\0" * 24)
        time.sleep(0.1)                                           
        w.begin()                                                  
        w.arm()
        self.assertFalse(w.yielded())

    def test_dead_fd_is_removed_not_spun_on(self):
                                                                        
                                                                       
        w = self._watch([_pipe()])
        w.start()
        os.close(self._opened.pop(0))                               
        self.assertTrue(_wait_for(lambda: w.mode == "off"))
        self.assertEqual(w._fds, [])
                                                                       
                                                      
        w._thread.join(timeout=2)
        self.assertFalse(w._thread.is_alive())

    def test_one_dead_fd_leaves_the_rest_watching(self):
        pipes = [_pipe(), _pipe()]
        w = self._watch(pipes)
        w.start()
        os.close(self._opened[0])                             
        self._opened.pop(0)
        self.assertTrue(_wait_for(lambda: len(w._fds) == 1))
        self.assertEqual(w.mode, "evdev")                 
        w.arm()
        os.write(self._opened[0], b"\0" * 24)
        self.assertTrue(_wait_for(w.yielded))

    def test_the_reader_survives_a_yield(self):
                                                                       
                                                  
        w = self._watch([_pipe()])
        w.start()
        w.arm()
        os.write(self._opened[0], b"\0" * 24)
        self.assertTrue(_wait_for(w.yielded))
        self.assertTrue(w._thread.is_alive())
                                                                
        w.begin()
        w.arm()
        self.assertFalse(w.yielded())
        os.write(self._opened[0], b"\0" * 24)
        self.assertTrue(_wait_for(w.yielded))
        self.assertTrue(w._thread.is_alive())


class DriftWatch(unittest.TestCase):

    def test_drift_past_the_threshold_yields_and_the_loop_survives(self):
        pos = {"p": (100, 100)}
        w = realinput.Watch(devices=[], cursor_pos=lambda: pos["p"],
                            poll_s=0.02)
        self.addCleanup(w.close)
        self.assertEqual(w.start(), "drift")
        w.expect(100, 100)
        pos["p"] = (100 + w._drift_px + 5, 100)
        self.assertTrue(_wait_for(w.yielded))
                                                                      
        self.assertTrue(w._thread.is_alive())
        w.begin()
        w.expect(500, 500)
        pos["p"] = (500 + w._drift_px + 5, 500)
        self.assertTrue(_wait_for(w.yielded))

    def test_commanded_motion_does_not_yield(self):
        pos = {"p": (100, 100)}
        w = realinput.Watch(devices=[], cursor_pos=lambda: pos["p"],
                            poll_s=0.02)
        self.addCleanup(w.close)
        w.start()
        w.expect(100, 100)
        pos["p"] = (105, 104)                               
        time.sleep(0.15)
        self.assertFalse(w.yielded())
                                                          
        w.expect(200, 200)
        pos["p"] = (200, 200)
        time.sleep(0.15)
        self.assertFalse(w.yielded())


class BeginGuards(unittest.TestCase):
    def test_begin_without_drive_never_creates_a_watch(self):
        realinput._stop_for_test()
        self.addCleanup(realinput._stop_for_test)
                                                                        
        self.assertEqual(realinput.begin({"agent": {}}), "off")
        self.assertIsNone(realinput._WATCH)


class BackgroundArm(unittest.TestCase):

    def test_evdev_input_after_grace_yields(self):
        r, wfd = _pipe()
        w = realinput.Watch(devices=[r], poll_s=0.02)
        self.addCleanup(w.close)
        w.start()
        w.begin()
        w.arm_background(grace=0.05)
        time.sleep(0.15)
        os.write(wfd, b"x")
        self.assertTrue(_wait_for(w.yielded))
        with self.assertRaises(cancel.Cancelled):
            w.check()

    def test_input_inside_grace_is_ignored(self):
        r, wfd = _pipe()
        w = realinput.Watch(devices=[r], poll_s=0.02)
        self.addCleanup(w.close)
        w.start()
        w.begin()
        w.arm_background(grace=5)
        os.write(wfd, b"x")                                     
        time.sleep(0.2)
        self.assertFalse(w.yielded())
        w.finish()

    def test_cursor_drift_yields_without_any_drive_dispatch(self):
        pos = {"p": (300, 300)}
        w = realinput.Watch(devices=[], cursor_pos=lambda: pos["p"],
                            poll_s=0.02)
        self.addCleanup(w.close)
        w.start()
        w.begin()
        w.arm_background(grace=0)
        pos["p"] = (300 + w._drift_px + 9, 300)
        self.assertTrue(_wait_for(w.yielded))

    def test_begin_covers_a_background_delivery_run(self):
        realinput._stop_for_test()
        self.addCleanup(realinput._stop_for_test)
        cfg = {"pointer": {"mode": "drive"}, "cua": {"delivery": "background"}}
        fake = realinput.Watch(devices=[], cursor_pos=lambda: (1, 1))
        fake.mode = "drift"
        with unittest.mock.patch.object(realinput, "_create",
                                        return_value=fake),\
                unittest.mock.patch.object(realinput.Watch,
                                           "arm_background") as arm:
            realinput.begin(cfg)
        arm.assert_called_once()


if __name__ == "__main__":
    unittest.main()
