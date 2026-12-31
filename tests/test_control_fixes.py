"""Regression tests for desktop control races and config batches."""
import importlib.machinery
import importlib.util
import pathlib
import sys
import threading
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import config, handsfree, ipc as ipc_mod, ledger, pipeline, trace


def _wispd():
    path = str(ROOT / "wispd")
    loader = importlib.machinery.SourceFileLoader("wispd_control_fixes", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class WatchLock:
    def __init__(self):
        self._lock = threading.Lock()
        self.watch = False
        self.attempted = threading.Event()

    def acquire(self, *args, **kwargs):
        if self.watch:
            self.attempted.set()
        return self._lock.acquire(*args, **kwargs)

    def release(self):
        self._lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


class ConfigBatchTests(unittest.TestCase):
    def setUp(self):
        self.w = _wispd()
        self.st = mock.Mock()
        self.cfg = {}
        self.ctl = {"rec": None, "rec_lock": threading.Lock(),
                    "busy": threading.Event(), "interrupt": threading.Event(),
                    "token": None}
        for target, name, kwargs in (
                (ipc_mod, "check_peer_authz", {"return_value": None}),
                (trace, "emit", {}),
                (self.w, "dlog", {})):
            patcher = mock.patch.object(target, name, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.handle = self.w._handler(self.st, self.cfg, self.ctl)

    def test_rejected_key_prevents_partial_batch_write(self):
        with mock.patch.object(config, "set_config") as write:
            out = self.handle({"cmd": "config", "set": {
                "budget.daily_usd": "2", "budget.monthly_usd": "1.2.3"}})
        self.assertFalse(out["ok"])
        write.assert_not_called()
        self.st.publish.assert_not_called()

    def test_successful_batch_reloads_cfg_and_republishes_spend(self):
        loaded = {"budget": {"daily_usd": "2", "monthly_usd": "20"}}
        spend = {"today_usd": 0.1, "cap_usd": 2.0}
        with mock.patch.object(config, "set_config") as write, \
                mock.patch.object(config, "load_config", return_value=loaded), \
                mock.patch.object(ledger, "spend_field", return_value=spend):
            out = self.handle({"cmd": "config", "set": {
                "budget.daily_usd": "2", "budget.monthly_usd": " 20 "}})
        self.assertTrue(out["ok"])
        self.assertEqual(self.cfg, loaded)
        self.assertEqual(write.call_args_list, [
            mock.call("budget", "daily_usd", "2"),
            mock.call("budget", "monthly_usd", "20")])
        self.st.publish.assert_called_once_with(None, spend=spend)


class CancelHandoffTests(unittest.TestCase):
    def setUp(self):
        self.w = _wispd()
        self.st = mock.Mock()
        self.cfg = {}
        self.lock = WatchLock()
        self.busy = threading.Event()
        self.token = mock.Mock()
        self.ctl = {"rec": None, "rec_lock": self.lock,
                    "busy": self.busy, "interrupt": threading.Event(),
                    "token": self.token, "turn": "t1"}
        for target, name in ((ipc_mod, "check_peer_authz"),
                             (trace, "emit"), (self.w, "dlog")):
            patcher = mock.patch.object(target, name,
                                        return_value=None)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.interrupt = mock.patch.object(self.w, "_interrupt").start()
        self.addCleanup(mock.patch.stopall)
        self.state_add = mock.patch.object(
            self.w.state_mod, "action_add").start()
        self.handle = self.w._handler(self.st, self.cfg, self.ctl)

    def test_cancel_waits_for_release_handoff_and_interrupts_worker(self):
        self.lock.acquire()
        self.lock.watch = True
        result = {}

        def run():
            result["reply"] = self.handle({"cmd": "listen",
                                          "phase": "cancel"})

        worker = threading.Thread(target=run)
        worker.start()
        self.assertTrue(self.lock.attempted.wait(2),
                        "cancel never attempted rec_lock")
        self.assertTrue(worker.is_alive(), "cancel bypassed rec_lock")
        self.busy.set()
        self.lock.release()
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result.get("reply"),
                         {"ok": True, "cancelled": True,
                          "interrupted": True})
        self.interrupt.assert_called_once_with(self.ctl)
        self.token.cancel.assert_called_once_with()

    def test_cancel_cleanup_blocks_new_work_and_keeps_snapshot(self):
        rec = {"id": "capture-a"}
        spec_a = mock.Mock()
        turn_a = mock.Mock()
        turn_b = mock.Mock()
        self.st.turn.side_effect = {"t1": turn_a, "t2": turn_b}.get
        self.ctl.update({
            "rec": rec, "spec": spec_a, "turn": "t1",
            "cancelling": threading.Event(),
            "cancel_lock": threading.Lock(),
        })
        started = threading.Event()
        release = threading.Event()

        def record_stop(rec_arg, *args, **kwargs):
            self.assertIs(rec_arg, rec)
            self.assertEqual(args[0], turn_a)
            started.set()
            self.assertTrue(release.wait(2))

        result = {}
        with mock.patch.object(pipeline, "record_stop",
                               side_effect=record_stop), \
                mock.patch.object(handsfree, "intercept", return_value=None):
            worker = threading.Thread(
                target=lambda: result.update(reply=self.handle(
                    {"cmd": "listen", "phase": "cancel"})))
            worker.start()
            self.assertTrue(started.wait(2))
            self.assertTrue(self.ctl["cancelling"].is_set())
            self.assertEqual(self.handle({"cmd": "ask", "text": "later"}),
                             {"ok": False, "error": "busy"})
            self.assertEqual(
                self.handle({"cmd": "listen", "phase": "start"}),
                {"ok": False, "error": "busy"})
            self.assertEqual(
                self.handle({"cmd": "listen", "phase": "stop"}),
                {"ok": True, "stopped": True})
            token_b = mock.Mock()
            spec_b = mock.Mock()
            self.ctl.update({"token": token_b, "spec": spec_b, "turn": "t2"})
            self.busy.set()
            release.set()
            worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result.get("reply"), {"ok": True, "cancelled": True})
        self.assertFalse(self.ctl["cancelling"].is_set())
        self.assertIs(self.ctl["spec"], spec_b)
        self.assertIs(self.ctl["token"], token_b)
        self.assertEqual(self.ctl["turn"], "t2")
        spec_a.cancel.assert_called_once_with()
        spec_b.cancel.assert_not_called()
        self.token.cancel.assert_not_called()
        token_b.cancel.assert_not_called()
        turn_a.transition.assert_called_once_with(
            "idle", error="", error_code="cancelled", error_detail="",
            choices=[], prompt_id="", confirm=None, result="", transcript="")
        turn_b.transition.assert_not_called()

    def test_cancel_without_work_replies_not_cancelled(self):
        self.assertEqual(self.handle({"cmd": "listen", "phase": "cancel"}),
                         {"ok": True, "cancelled": False})
        self.interrupt.assert_not_called()


class BindsHandlerTests(unittest.TestCase):
    def setUp(self):
        self.w = _wispd()
        self.st = mock.Mock()
        self.cfg = {}
        self.ctl = {"rec": None, "rec_lock": threading.Lock(),
                    "busy": threading.Event(),
                    "interrupt": threading.Event(), "token": None}
        for target, name, kwargs in (
                (ipc_mod, "check_peer_authz", {"return_value": None}),
                (trace, "emit", {}),
                (self.w, "dlog", {})):
            patcher = mock.patch.object(target, name, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.handle = self.w._handler(self.st, self.cfg, self.ctl)

    def test_binds_handler_serializes_live_hyprland_state(self):
        live = [
            {"key": "D", "modmask": 64, "arg": "wisp-trigger start",
             "description": "Wisp push-to-talk (hold)"},
            {"key": "D", "modmask": 64, "arg": "wisp-trigger stop",
             "description": "Wisp push-to-talk (release)",
             "release": True},
            {"key": "C", "modmask": 72,
             "arg": "wisp-trigger cancel",
             "description": "Wisp cancel listening or stop Wisp"},
            {"key": "D", "modmask": 72,
             "arg": "wispd label set incorrect",
             "description": "Wisp rate last answer wrong"},
            {"key": "CONTROL", "modmask": 4,
             "arg": "wisp-trigger tap down",
             "description": "wisp: composer"},
            {"key": "CONTROL", "modmask": 4,
             "arg": "wisp-trigger tap up",
             "description": "wisp: composer", "release": True},
        ]
        with mock.patch.object(self.w.hypr, "available", return_value=True), \
                mock.patch.object(self.w.hypr, "query", return_value=live):
            out = self.handle({"cmd": "binds"})
        self.assertTrue(out["ok"])
        self.assertTrue(out["hyprland"])
        actions = {action["id"]: action for action in out["actions"]}
        for name in ("talk", "cancel", "composer", "rate"):
            self.assertEqual(actions[name]["state"], "ready", name)


if __name__ == "__main__":
    unittest.main()
