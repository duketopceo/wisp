"""Regression tests for desktop control races and config batches."""
import importlib.machinery
import importlib.util
import pathlib
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import config, ipc as ipc_mod, ledger, trace


def _wispd():
    path = str(ROOT / "wispd")
    loader = importlib.machinery.SourceFileLoader("wispd_control_fixes", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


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
        self.lock = threading.Lock()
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
        result = {}

        def run():
            result["reply"] = self.handle({"cmd": "listen",
                                          "phase": "cancel"})

        worker = threading.Thread(target=run)
        worker.start()
        time.sleep(0.05)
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

    def test_cancel_without_work_replies_not_cancelled(self):
        self.assertEqual(self.handle({"cmd": "listen", "phase": "cancel"}),
                         {"ok": True, "cancelled": False})
        self.interrupt.assert_not_called()


if __name__ == "__main__":
    unittest.main()
