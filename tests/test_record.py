import json
import pathlib
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import act, cancel, cua, cua_safety, platform, realinput,\
    record, tools              
from wisp import trace as _trace              
import wisp.verify as verify              


def _msg(content=None, calls=None):
    msg = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = calls
    return msg


def _call(name, arg=""):
    return {"id": f"c_{name}_{arg[:8]}", "type": "function",
            "function": {"name": name,
                         "arguments": json.dumps({"arg": arg})}}


DRIVE = {"pointer": {"mode": "drive", "backend": "auto"},
         "brain": {"default": "lmstudio:fake"},
         "brain.lmstudio": {"tools": "true", "vision": "false",
                            "kind": "openai_compat",
                            "base_url": "http://127.0.0.1:1"}}


class FakeDriver:

    def __init__(self, up=True):
        self.up = up
        self.argv = []                          
        self.rec_dir = None                                      
        self.seq = 0
        self.mints = 0
        self.starts = 0
        self.stops = 0
        self.fail_mints = 0                                           

    def run(self, argv, **kw):
                                                                  
                                                      
        cancel.check()
        if argv[:2] != ["cua-driver", "call"]:
            raise AssertionError(f"not a cua call: {argv}")
        if not self.up:
            raise OSError("cua-driver: daemon not running")
        tool = argv[2]
        args = json.loads(argv[3]) if len(argv) > 3 else {}
        self.argv.append((tool, args))
        if tool == "start_session":
            self.mints += 1
            if self.fail_mints:
                self.fail_mints -= 1
                raise OSError("cua-driver: transient mint failure")
            return self._done({"active": True, "revived": False,
                               "session": args.get("session")})
        if tool == "start_recording":
            self.rec_dir = pathlib.Path(args["output_dir"])
            self.starts += 1
            return self._done({"recording": True})
        if tool == "stop_recording":
            self.stops += 1
            return self._done({"recording": False})
        if tool == "get_recording_state":
            return self._done({"recording": self.rec_dir is not None})
        return self._done({"tool": tool})

    @staticmethod
    def _done(result, rc=0):
        return subprocess.CompletedProcess(
            ["cua-driver"], rc,
            stdout=json.dumps(result).encode(), stderr=b"")

    def action(self, tool, x=None, y=None, ts=None, ms=None):
        assert self.rec_dir is not None
        self.seq += 1
        d = pathlib.Path(self.rec_dir) / f"turn-{self.seq:05d}"
        d.mkdir(parents=True, exist_ok=True)
        args = {"session": cua.SESSION, "scope": "desktop"}
        if x is not None:
            args["x"], args["y"] = x, y
        (d / "action.json").write_text(json.dumps({
            "tool": tool,
            "args": args,
            "action_truth": {
                "effect": "delivered", "route": "global_input",
                "transport": "linux_wayland_virtual_pointer",
                "refusal": None},
            "ts": time.time() if ts is None else ts,
            "ms": (int(time.monotonic() * 1000)
                   if ms is None else ms)}))
        return d


class RecCase(unittest.TestCase):

    UP = True

    def setUp(self):
        realinput._stop_for_test()
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        t = pathlib.Path(self.td.name)
        self.trace_file = t / "trace.jsonl"
        self.driver = FakeDriver(up=self.UP)
        self._patchers = [
            mock.patch("wisp.cancel.run", side_effect=self.driver.run),
            mock.patch.object(record, "REC_DIR", t / "rec"),
            mock.patch.object(_trace, "TRACE_FILE", self.trace_file),
            mock.patch.object(_trace, "_enabled", True),
            mock.patch.object(act, "_record_traj"),
                                                                     
                                                                     
            mock.patch.object(act, "_write_pack"),
            mock.patch.object(platform, "_cua_live", return_value=True),
                                                                     
                                                                     
            mock.patch.object(platform, "active_window", return_value={
                "class": "org.example.notes", "title": "Synthetic notes"}),
            mock.patch.object(cua_safety, "audit_default_path",
                              return_value=t / "cua.jsonl"),
            mock.patch.object(cua_safety, "kill_default_path",
                              return_value=t / "cua.kill"),
                                                                      
                                                                    
            mock.patch.object(verify, "_clients", return_value=[]),
            mock.patch.object(verify, "_monitors", return_value=[]),
        ]
        for p in self._patchers:
            p.start()
        self.addCleanup(self._unpatch)

    def _unpatch(self):
        for p in reversed(self._patchers):
            p.stop()

    def trace_events(self, step=None):
        evs = _trace.read(path=self.trace_file, tail=10000)
        return [e for e in evs if step is None or e["step"] == step]

    def run_loop(self, replies, cfg=None, turn="t-rec1", **kw):
        _trace.set_turn(turn)
        steps = []
        with mock.patch.object(act, "_post", side_effect=replies):
            out = act.run_act_loop("do it", cfg or DRIVE,
                                   steps_out=steps, **kw)
        return out, steps

    def fake_tools(self):
        def run(name, arg, cfg, harness=None):
            if name == "click":
                x, y = (int(v) for v in arg.split("@")[0].split(",")[:2])
                self.driver.action("click", x, y)
                return f"CLICKED({x},{y})"
            if name == "move":
                x, y = (int(v) for v in arg.split("@")[0].split(",")[:2])
                self.driver.action("move_cursor", x, y)
                return f"MOVED({x},{y})"
            if name == "screenshot":
                return "SHOT /tmp/fake.png"
            return "TYPED" if name == "type_text" else "OK"
        return run


class TestSessionLabel(RecCase):
    def test_every_call_carries_the_session_label(self):
        c = cua.Cua()
        c.click(10, 20)
        c.move_cursor(1, 2)
                                                                     
                                      
        c.call("zoom", {"window_id": 1, "x1": 0, "y1": 0,
                        "x2": 5, "y2": 5})
        c.call("verify_state", {"pid": 1, "window_id": 2,
                                "expect": [{"window": {"exists": True}}]})
        tools_ = [t for t, _ in self.driver.argv]
        self.assertEqual(tools_, ["click", "move_cursor", "zoom",
                                  "verify_state"])
        for _, args in self.driver.argv:
            self.assertEqual(args["session"], "wisp")

    def test_default_session_resolves_at_call_time(self):
                                                                  
                                                                    
        c = cua.Cua()
        try:
            cua.SESSION = "clicklab-x"
            c.click(1, 2)
        finally:
            cua.SESSION = "wisp"
        tool, args = self.driver.argv[-1]
        self.assertEqual(tool, "click")
        self.assertEqual(args["session"], "clicklab-x")
                                                     
        c.call("list_monitors", session=None)
        self.assertNotIn("session", self.driver.argv[-1][1])

    def test_pointer_cmds_cua_argv_carries_session(self):
        cmds = platform.pointer_cmds(100, 200, "cua", click=True)
        args = json.loads(cmds[0][3])
        self.assertEqual(args["session"], "wisp")
        cmds = platform.pointer_cmds(10, 20, "cua", click=False)
        self.assertEqual(json.loads(cmds[0][3])["session"], "wisp")
        self.assertEqual(cmds[0][:3],
                         ["cua-driver", "call", "move_cursor"])

    def test_registry_click_argv_carries_session(self):
        from wisp import pointer
        out = pointer.Registry(DRIVE).click(5, 6)
        self.assertTrue(out.ok)
        tool, args = self.driver.argv[-1]
        self.assertEqual(tool, "click")
        self.assertEqual(args["session"], "wisp")

    def test_system_click_argv_carries_session(self):
                                                                      
                                                                 
        from wisp.tools import system
        with system.pointer_context(user_request="click at 5,6@logical"):
            out = tools.run("click", "5,6@logical", DRIVE)
        self.assertEqual(out, "CLICKED(5,6)")
        tool, args = self.driver.argv[-1]
        self.assertEqual(tool, "click")
        self.assertEqual(args["session"], "wisp")


class TestSweep(RecCase):
    def test_orphan_dirs_are_discarded_with_event(self):
        root = pathlib.Path(record.REC_DIR)
        for turn in ("t-old1", "t-old2"):
            d = root / turn / "turn-00001"
            d.mkdir(parents=True)
            (d / "action.json").write_text("{}")
        stray = root / "stray.txt"
        stray.write_text("x")
        dropped = record.sweep_orphans()
        self.assertEqual(sorted(dropped), ["t-old1", "t-old2"])
                                                                    
        self.assertEqual([p.name for p in root.iterdir()],
                         ["stray.txt"])
        evs = [e for e in self.trace_events("record")
               if e["data"].get("state") == "orphan_discarded"]
        self.assertEqual(len(evs), 2)

    def test_sweep_on_empty_root_is_quiet(self):
        self.assertEqual(record.sweep_orphans(), [])


class TestProbe(RecCase):
    def test_probe_live_driver(self):
        with mock.patch("wisp.probes_cua.CuaProbe.check",
                        return_value={"state": "running", "ok": True}):
            r = record.probe({})
        self.assertTrue(r["ok"])
        self.assertFalse(r.get("skipped", False))
        self.assertIn("start_session",
                      [t for t, _ in self.driver.argv])

    def test_probe_absent_is_skipped_not_failed(self):
        with mock.patch("wisp.probes_cua.CuaProbe.check",
                        return_value={"state": "absent", "ok": False}):
            r = record.probe({})
        self.assertTrue(r["skipped"])

    def test_probe_down_driver_reports_not_ok(self):
        with mock.patch("wisp.probes_cua.CuaProbe.check",
                        return_value={"state": "installed_not_running",
                                      "ok": False}):
            r = record.probe({})
        self.assertFalse(r["ok"])
        self.assertFalse(r.get("skipped", True))


class TestRecorderDirect(RecCase):
    def test_begin_stop_and_match(self):
        _trace.set_turn("t-direct")
        rec = record.begin("t-direct")
        self.assertTrue(rec.active)
        d = self.driver.action("click", 7, 8)
        hit = rec.match_turn("click", 7, 8, since=time.time() - 1)
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], d)
                                           
        self.assertIsNone(
            rec.match_turn("click", 7, 8, since=time.time() - 1,
                           wait_s=0.2))
        rec.stop()
        self.assertEqual(self.driver.stops, 1)
        self.assertFalse(rec.active)

    def test_match_filters_tool_and_coords(self):
        rec = record.begin("t-direct2")
        self.driver.action("move_cursor", 30, 40)
                                
        self.assertIsNone(rec.match_turn("click", 30, 40,
                                         since=time.time() - 1,
                                         wait_s=0.1))
                                  
        self.assertIsNone(rec.match_turn("move_cursor", 99, 99,
                                         since=time.time() - 1,
                                         wait_s=0.1))
        hit = rec.match_turn("move_cursor", 30, 40,
                             since=time.time() - 1, wait_s=0.1)
        self.assertIsNotNone(hit)
        rec.stop()

    def test_match_ignores_dirs_older_than_dispatch(self):
        rec = record.begin("t-direct3")
        self.driver.action("click", 7, 8, ts=time.time() - 100)
        hit = rec.match_turn("click", 7, 8, since=time.time() - 1,
                             wait_s=0.1)
        self.assertIsNone(hit)
        rec.stop()

    def test_mono_watermark_rejects_predispatch_dir(self):
                                                                     
                                                                    
        rec = record.begin("t-mono")
        wm = time.monotonic()
        self.driver.action("click", 7, 8,
                           ms=int((wm - 10) * 1000))
        hit = rec.match_turn("click", 7, 8, since=time.time() - 60,
                             since_mono=wm, wait_s=0.1)
        self.assertIsNone(hit)
        rec.stop()

    def test_mono_watermark_admits_post_dispatch_dir(self):
        rec = record.begin("t-mono2")
        wm = time.monotonic()
        self.driver.action("click", 7, 8)                       
        hit = rec.match_turn("click", 7, 8, since=time.time() - 1,
                             since_mono=wm, wait_s=0.2)
        self.assertIsNotNone(hit)
        rec.stop()

    def test_ensure_retries_a_failed_mint(self):
                                                                    
                                                                       
        rec = record.begin("t-ensure")
        self.assertEqual(self.driver.mints, 1)
                                                                     
                                                                       
        rec._touched = time.monotonic() - record.RENEW_AFTER_S - 1
        self.driver.fail_mints = 1
        rec.ensure()
        self.assertTrue(rec.active)
        self.assertEqual(self.driver.mints, 3)                           
        self.assertEqual(self.driver.starts, 2)                         
        rec.stop()

    def test_ensure_dead_after_retry_exhausted(self):
                                                                    
                                                  
        rec = record.begin("t-ensure2")
        rec._touched = time.monotonic() - record.RENEW_AFTER_S - 1
        self.driver.fail_mints = 10
        rec.ensure()
        self.assertFalse(rec.active)
        evs = [e for e in self.trace_events("record_unavailable")
               if e["data"].get("why") == "keepalive"]
        self.assertTrue(evs)
        rec.stop()


if __name__ == "__main__":
    unittest.main()
