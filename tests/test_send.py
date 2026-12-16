#!/usr/bin/env python3
"""U8: the send boundary and held-input safety (R11, AE4)."""
import os
import pathlib
import stat
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import cancel, send  # noqa: E402


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = self._tmp.name
        self.released = []
        self._runner = send._RUNNER
        send._RUNNER = lambda argv: self.released.append(list(argv))
        self.calls = []

    def tearDown(self):
        send.release_all()
        send._RUNNER = self._runner
        if self._old is None:
            os.environ.pop("XDG_RUNTIME_DIR", None)
        else:
            os.environ["XDG_RUNTIME_DIR"] = self._old
        self._tmp.cleanup()

    def backend(self, *a):
        self.calls.append(a)
        return True


class SendBoundary(_Base):
    def test_cancel_between_plan_and_send_posts_nothing(self):
        """AE4: queued, stop pressed, no backend call."""
        tok = cancel.CancelToken()
        queued = lambda: send.send(self.backend, "type", "hi",  # noqa: E731
                                   token=tok)
        tok.cancel()
        out = queued()
        self.assertFalse(out.sent)
        self.assertEqual(out.reason, "stopped_before_send")
        self.assertEqual(self.calls, [])

    def test_unstopped_send_dispatches(self):
        out = send.send(self.backend, "click", 1, 2,
                        token=cancel.CancelToken())
        self.assertTrue(out.sent)
        self.assertIs(out.value, True)
        self.assertEqual(self.calls, [("click", 1, 2)])

    def test_three_queued_after_stop_all_stopped(self):
        tok = cancel.CancelToken()
        gen = send.generation()
        send.bump()                       # a stop
        outs = [send.send(self.backend, i, gen=gen, token=tok)
                for i in range(3)]
        self.assertEqual([o.reason for o in outs],
                         ["stopped_before_send"] * 3)
        self.assertEqual(self.calls, [])
        # a new queue after the stop sends
        self.assertTrue(send.send(self.backend, 9, gen=send.generation(),
                                  token=tok).sent)

    def test_token_cancel_bumps_generation(self):
        gen = send.generation()
        tok = cancel.CancelToken()
        tok.cancel()
        self.assertNotEqual(gen, send.generation())

    def test_user_input_mid_turn_stops_the_queue(self):
        from wisp import realinput
        gen = send.generation()
        w = realinput.Watch(devices=[])
        w._armed.set()
        w._flag_yield()                   # what the evdev loop does
        out = send.send(self.backend, "click", gen=gen,
                        token=cancel.CancelToken())
        self.assertFalse(out.sent)
        self.assertEqual(self.calls, [])


class HeldInput(_Base):
    def test_hold_is_tracked_0600_and_released(self):
        rel = send.key_release_argv(42)
        out = send.hold("shift", self.backend, "shift down", release=rel,
                        token=cancel.CancelToken())
        self.assertTrue(out.sent)
        p = send.held_path()
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        self.assertEqual([e["id"] for e in send.held()], ["shift"])
        self.assertEqual(send.release_all(), 1)
        self.assertEqual(self.released, [rel])
        self.assertEqual(send.held(), [])

    def test_failed_release_stays_recorded(self):
        rel = send.key_release_argv(42)
        send.hold("shift", self.backend, "shift down", release=rel,
                  token=cancel.CancelToken())
        send._RUNNER = lambda argv: False
        self.assertEqual(send.release_all(), 0)
        self.assertEqual([e["id"] for e in send.held()], ["shift"])
        send._RUNNER = lambda argv: True
        self.assertEqual(send.release_all(), 1)
        self.assertEqual(send.held(), [])

    def test_pinned_generation_stops_after_a_bump(self):
        calls = []
        with send.pinned():
            self.assertTrue(send.send(calls.append, 1,
                                      token=cancel.CancelToken()).sent)
            send.bump()                      # real input / stop mid-dispatch
            out = send.send(calls.append, 2, token=cancel.CancelToken())
        self.assertFalse(out.sent)
        self.assertEqual(calls, [1])
        self.assertTrue(send.send(calls.append, 3,
                                  token=cancel.CancelToken()).sent)

    def test_turn_exception_releases_held_shift(self):
        rel = send.key_release_argv(42)
        with self.assertRaises(RuntimeError):
            with cancel.bind(cancel.CancelToken()):
                send.hold("shift", self.backend, release=rel)
                raise RuntimeError("boom")
        self.assertEqual(self.released, [rel])
        self.assertEqual(send.held(), [])

    def test_stop_releases_held(self):
        tok = cancel.CancelToken()
        rel = send.button_release_argv(0)
        send.hold("lmb", self.backend, release=rel, token=tok)
        tok.cancel()
        self.assertEqual(self.released, [rel])

    def test_hard_kill_cleared_by_release_all_on_next_start(self):
        # a daemon died holding shift: only held.json remains
        send._write([{"id": "shift", "release": send.key_release_argv(42),
                      "deadline": time.time() + 99}])
        self.assertEqual(len(send.held()), 1)
        self.assertEqual(send.release_all_cli(), 0)
        self.assertEqual(self.released, [send.key_release_argv(42)])
        self.assertEqual(send.held(), [])

    def test_hold_past_lease_auto_releases(self):
        rel = send.key_release_argv(29)
        send.hold("ctrl", self.backend, release=rel, lease_s=0.05,
                  token=cancel.CancelToken())
        for _ in range(60):
            if self.released:
                break
            time.sleep(0.05)
        self.assertEqual(self.released, [rel])
        self.assertEqual(send.held(), [])

    def test_lease_is_capped_at_five_seconds(self):
        send.hold("ctrl", self.backend, release=["x"], lease_s=999,
                  token=cancel.CancelToken())
        dl = send.held()[0]["deadline"]
        self.assertLessEqual(dl - time.time(), 5.0)

    def test_expire_releases_overdue_without_timer(self):
        send._write([{"id": "a", "release": ["r"], "deadline": 1.0}])
        self.assertEqual(send.expire(), 1)
        self.assertEqual(self.released, [["r"]])

    def test_failed_backend_does_not_leave_it_recorded(self):
        def boom():
            raise OSError("no ydotool")
        with self.assertRaises(OSError):
            send.hold("shift", boom, release=["r"])
        self.assertEqual(send.held(), [])


class ToolPaths(_Base):
    """AE4 end to end: the real type and key tools stop before sending."""

    def _run(self, fn, *a):
        from unittest import mock
        from wisp.tools import system
        ran = []
        tok = cancel.CancelToken()
        with mock.patch.object(system._cancel, "run",
                               side_effect=lambda *x, **k: ran.append(x)), \
                mock.patch("wisp.platform.type_text_cmd",
                           return_value=["wtype", "-"]), \
                mock.patch.object(system._vp, "is_isolated",
                                  return_value=False), \
                mock.patch("wisp.gauntlet.keystroke_guard",
                           return_value=""):
            with cancel.bind(tok):
                tok.cancel()
                out = fn(*a)
        return out, ran

    def test_type_text_stops_before_send(self):
        from wisp.tools import system
        out, ran = self._run(system.type_text, "hi")
        self.assertEqual(out, "STOPPED (stopped_before_send)")
        self.assertEqual(ran, [])

    def test_key_and_chord_stop_before_send(self):
        from wisp.tools import system
        for k in ("enter", "ctrl+v"):
            out, ran = self._run(system.key, k)
            self.assertEqual(out, "STOPPED (stopped_before_send)", k)
            self.assertEqual(ran, [], k)


if __name__ == "__main__":
    unittest.main()
