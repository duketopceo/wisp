import json
import pathlib
import shutil
import struct
import sys
import tempfile
import time
import unittest
import zlib
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import cancel, cua_safety, platform, record
from wisp import trace as _trace              
import wisp.verify as verify              


MONS = [{"x": 0, "y": 0, "width": 200, "height": 200, "scale": 1,
         "activeWorkspace": {"id": 1, "name": "1"}}]
_GRAY = (110, 110, 110)
                                                                       
_HAVE_DIFF = bool(verify._PIL_AVAILABLE or shutil.which("magick")
                  or shutil.which("convert"))


def _stub_frac(before, after, rect, st):
    same = pathlib.Path(before).read_bytes()\
        == pathlib.Path(after).read_bytes()
    return 0.0 if same else 0.5


def _png_bytes(w, h, px):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))
    raw = b"".join(
        b"\x00" + b"".join(bytes(px(x, y)) for x in range(w))
        for y in range(h))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


def _write_png(path, w=200, h=200, blocks=()):
    def px(x, y):
        for x0, y0, x1, y1 in blocks:
            if x0 <= x < x1 and y0 <= y < y1:
                return (240, 240, 240)
        return _GRAY
    pathlib.Path(path).write_bytes(_png_bytes(w, h, px))


def _turn_dir(root, seq=1, effect="delivered"):
    d = pathlib.Path(root) / f"turn-{seq:05d}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "action.json").write_text(json.dumps({
        "tool": "click",
        "args": {"session": "wisp", "x": 100, "y": 100},
        "action_truth": {
            "effect": effect, "route": "global_input",
            "transport": "linux_wayland_virtual_pointer",
            "refusal": "deny" if effect == "refused" else None},
        "ts": time.time()}))
    return d


def _step(d, name="click", arg="100,100@logical", effect="delivered",
          extra=None):
    s = {"tool": name, "arg": arg, "turn_dir": str(d),
         "action_truth": {"effect": effect, "route": "global_input",
                          "transport": "linux_wayland_virtual_pointer",
                          "refusal": None}}
    if extra:
        s.update(extra)
    return s


def call(step, **kw):
    kw.setdefault("clients", [])
    kw.setdefault("monitors", MONS)
    return verify.verdict(step, **kw)


class LadderCase(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = pathlib.Path(self.td.name)
        self.trace_file = self.root / "trace.jsonl"
        for p in (mock.patch.object(_trace, "TRACE_FILE", self.trace_file),
                  mock.patch.object(_trace, "_enabled", True)):
            p.start()
            self.addCleanup(p.stop)

    def frames(self, d, changed=False, name="after.png"):
        _write_png(d / "before.png")
        _write_png(d / name,
                   blocks=[(60, 60, 150, 150)] if changed else ())

    def trace_events(self, step=None):
        evs = _trace.read(path=self.trace_file, tail=10000)
        return [e for e in evs if step is None or e["step"] == step]


@unittest.skipUnless(_HAVE_DIFF, "no PIL or ImageMagick diff backend")
class Ladder(LadderCase):
    def test_unrecorded_step_returns_none(self):
                                                          
        self.assertIsNone(call({"tool": "click", "arg": "1,2"}))

    def test_refused_is_refused_without_any_compare(self):
        d = _turn_dir(self.root, effect="refused")
        self.frames(d, changed=True)
        calls = []

        def pixel(ctx):
            calls.append(ctx)
            return {"vote": "landed", "detail": "should not run"}
        vd = call(_step(d, effect="refused"), rungs={"pixel": pixel})
        self.assertEqual(vd["verdict"], "refused")
        self.assertEqual(vd["source"], "action_truth")
        self.assertFalse(vd["corroborated"])
        self.assertEqual(calls, [])
        self.assertEqual(vd["evidence"], str(d))

    def test_changed_region_is_landed_uncorroborated(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        vd = call(_step(d))
        self.assertEqual(vd["verdict"], "landed")
        self.assertEqual(vd["source"], "pixel")
                                                                    
        self.assertFalse(vd["corroborated"])
        self.assertEqual(vd["evidence"], str(d))
        self.assertEqual(vd["claim"]["kind"], "region")

    def test_unchanged_region_is_missed_uncorroborated(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)
        vd = call(_step(d))
        self.assertEqual(vd["verdict"], "missed")
        self.assertEqual(vd["source"], "pixel")
                                                                    
        self.assertFalse(vd["corroborated"])

    def test_agreeing_rungs_corroborate(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)

        def control(ctx):
            return {"vote": "landed", "detail": "ui.inspect diff"}
        vd = call(_step(d), rungs={"pixel": verify.RUNGS["pixel"],
                                   "control": control})
        self.assertEqual(vd["verdict"], "landed")
        self.assertEqual(vd["source"], "control+pixel")
        self.assertTrue(vd["corroborated"])

    def test_agreeing_miss_corroborates(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)

        def control(ctx):
            return {"vote": "missed", "detail": "state unchanged"}
        vd = call(_step(d), rungs={"pixel": verify.RUNGS["pixel"],
                                   "control": control})
        self.assertEqual(vd["verdict"], "missed")
        self.assertTrue(vd["corroborated"])

    def test_disagreement_fires_the_judge(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        seen = []

        def control(ctx):
            return {"vote": "missed", "detail": "state unchanged"}

        def judge(before, after, claim, step, cfg):
            seen.append((before, after))
            return {"verdict": "landed", "detail": "button toggled"}
        vd = call(_step(d), rungs={"pixel": verify.RUNGS["pixel"],
                                   "control": control}, judge=judge)
        self.assertEqual(len(seen), 1)
        self.assertEqual(vd["verdict"], "landed")
        self.assertEqual(vd["source"], "judge")
        self.assertTrue(vd["corroborated"])

    def test_mutual_abstention_calls_judge_with_both_frames(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
                                                                      
                                                                       
        s = _step(d, arg="the menu icon", extra={"tool_arg": ""})
        s["arg"] = "the menu icon"
        seen = []

        def judge(before, after, claim, step, cfg):
            seen.append((pathlib.Path(before).name,
                         pathlib.Path(after).name, claim))
            return {"verdict": "missed", "detail": "nothing moved"}
        vd = call(s, judge=judge, name="click",
                  arg="the menu icon", tool_arg="")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][:2], ("before.png", "after.png"))
        self.assertEqual(vd["verdict"], "missed")
        self.assertEqual(vd["source"], "judge")

    def test_ambiguous_fraction_abstains_to_judge(self):
                                                                      
        d = _turn_dir(self.root)
        _write_png(d / "before.png")
        _write_png(d / "after.png", blocks=[(60, 60, 61, 160)])
        seen = []

        def judge(before, after, claim, step, cfg):
            seen.append(claim)
            return {"verdict": "landed", "detail": "saw it"}
        vd = call(_step(d), judge=judge)
        self.assertTrue(seen)
        self.assertEqual(vd["source"], "judge")
        self.assertEqual(vd["verdict"], "landed")

    def test_judge_error_is_unverifiable_never_landed(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)

        def control(ctx):
            return {"vote": "missed", "detail": "state unchanged"}

        def judge(*a):
            raise TimeoutError("endpoint down")
        vd = call(_step(d), rungs={"pixel": verify.RUNGS["pixel"],
                                   "control": control}, judge=judge)
        self.assertEqual(vd["verdict"], "unverifiable")
        self.assertEqual(vd["source"], "judge")
        self.assertFalse(vd["corroborated"])

    def test_judge_garbage_is_unverifiable(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)

        def control(ctx):
            return {"vote": "missed", "detail": "x"}
        vd = call(_step(d), rungs={"pixel": verify.RUNGS["pixel"],
                                   "control": control},
                  judge=lambda *a: {"verdict": "banana"})
        self.assertEqual(vd["verdict"], "unverifiable")
        self.assertFalse(vd["corroborated"])

    def test_verify_trace_event(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        call(_step(d))
        evs = self.trace_events("verify")
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0]["kind"], "verify")
        self.assertEqual(evs[0]["data"]["verdict"], "landed")
        self.assertEqual(evs[0]["data"]["source"], "pixel")


@unittest.skipUnless(_HAVE_DIFF, "no PIL or ImageMagick diff backend")
class Privacy(LadderCase):
    def test_deny_surface_visible_suppresses_and_deletes(self):
                                                                   
                                                                     
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        clients = [{"class": "1Password", "title": "Unlock",
                    "mapped": True, "hidden": False,
                    "workspace": {"id": 1, "name": "1"}}]
        vd = call(_step(d), clients=clients)
        self.assertEqual(vd["verdict"], "suppressed")
        self.assertEqual(vd["source"], "privacy")
        self.assertFalse(vd["corroborated"])
                                                                 
        self.assertEqual(list(d.glob("*.png")), [])
        ev = json.loads((d / "evidence.json").read_text())
        self.assertTrue(ev["privacy_suppressed"])

    def test_deny_on_hidden_workspace_does_not_suppress(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        clients = [{"class": "keepassxc", "title": "", "mapped": True,
                    "workspace": {"id": 9, "name": "9"}}]
        vd = call(_step(d), clients=clients)
        self.assertEqual(vd["verdict"], "landed")

    def test_config_deny_class_suppresses(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        cfg = {"cua": {"deny": "secretdialog"}}
        clients = [{"class": "SecretDialog", "title": "", "mapped": True,
                    "workspace": {"id": 1}}]
        vd = call(_step(d), clients=clients, cfg=cfg)
        self.assertEqual(vd["verdict"], "suppressed")

    def test_unreadable_window_list_suppresses(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)

        def boom():
            raise OSError("compositor socket gone")
        vd = call(_step(d), clients=boom)
        self.assertEqual(vd["verdict"], "suppressed")
        self.assertEqual(list(d.glob("*.png")), [])

    def test_spawned_deny_surface_deletes_the_frames(self):
                                                                  
                                                                      
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        clients = [{"class": "gcr-prompter", "title": "Password",
                    "mapped": True, "workspace": {"id": 1}}]
        vd = call(_step(d), clients=clients)
        self.assertEqual(vd["verdict"], "suppressed")
        self.assertEqual(list(d.glob("*.png")), [])
        ev = json.loads((d / "evidence.json").read_text())
        self.assertTrue(ev["privacy_suppressed"])
        self.assertIn("gcr-prompter", ev["suppression"]["reason"])
        self.assertEqual(sorted(ev["suppression"]["deleted_frames"]),
                         ["after.png", "before.png"])


@unittest.skipUnless(_HAVE_DIFF, "no PIL or ImageMagick diff backend")
class Terminal(LadderCase):
    def test_terminal_capture_reruns_the_ladder(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)
        s = _step(d)
        first = call(s)
        self.assertEqual(first["verdict"], "missed")
        s["verify"] = first

        def cap(path):
            _write_png(path, blocks=[(60, 60, 150, 150)])
            return True
        vd = verify.terminal_verdict(s, cfg={}, capture=cap,
                                     clients=[], monitors=MONS)
        self.assertIsNotNone(vd)
        self.assertEqual(vd["verdict"], "landed")
        self.assertTrue((d / "after_terminal.png").exists())
        evs = [e for e in self.trace_events("verify")
               if e["data"].get("terminal")]
        self.assertTrue(evs)

    def test_terminal_suppression_never_captures(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)
        s = _step(d)
        s["verify"] = call(s)
        called = []

        def cap(path):
            called.append(path)
            return True
        clients = [{"class": "pinentry", "title": "", "mapped": True,
                    "workspace": {"id": 1}}]
        vd = verify.terminal_verdict(s, cfg={}, capture=cap,
                                     clients=clients, monitors=MONS)
        self.assertEqual(vd["verdict"], "suppressed")
        self.assertEqual(called, [])
        self.assertEqual(list(d.glob("*.png")), [])

    def test_terminal_capture_failure_keeps_the_verdict(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)
        s = _step(d)
        s["verify"] = call(s)
        vd = verify.terminal_verdict(s, cfg={}, capture=lambda p: False,
                                     clients=[], monitors=MONS)
        self.assertIsNone(vd)
        self.assertEqual(s["verify"]["verdict"], "missed")


@unittest.skipUnless(_HAVE_DIFF, "no PIL or ImageMagick diff backend")
class Readback(LadderCase):
    def _run(self, reader, changed, judge=None):
        d = _turn_dir(self.root)
        self.frames(d, changed=changed)
        step = _step(d, name="type", arg="hello world")
        with mock.patch.dict(verify.READERS, clear=True):
            if reader is not None:
                verify.READERS["a11y"] = reader
            return call(step, judge=judge, claim={
                "kind": "region", "tool": "type", "rect": [50, 50, 100, 100]})

    def test_text_read_back_corroborates_a_changed_region(self):
        vd = self._run(lambda c: "Hello   World!", changed=True)
        self.assertEqual(vd["verdict"], "landed")
        self.assertEqual(vd["source"], "pixel+readback")
        self.assertTrue(vd["corroborated"])

    def test_field_without_the_text_is_a_corroborated_miss(self):
        vd = self._run(lambda c: "", changed=False)
        self.assertEqual(vd["verdict"], "missed")
        self.assertTrue(vd["corroborated"])

    def test_readback_overrules_a_busy_screen_via_the_judge(self):
        seen = []

        def judge(*a):
            seen.append(1)
            return {"verdict": "missed", "detail": "field empty"}
        vd = self._run(lambda c: "other", changed=True, judge=judge)
        self.assertEqual(seen, [1])
        self.assertEqual(vd["verdict"], "missed")

    def test_unreadable_field_abstains(self):
        vd = self._run(lambda c: None, changed=True)
        self.assertEqual(vd["source"], "pixel")
        self.assertFalse(vd["corroborated"])

    def test_reader_error_abstains_never_lands(self):
        def boom(c):
            raise RuntimeError("atspi down")
        vd = self._run(boom, changed=False)
        self.assertEqual(vd["verdict"], "missed")
        self.assertEqual(vd["source"], "pixel")

    def test_click_steps_ignore_readers(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        with mock.patch.dict(verify.READERS, clear=True):
            verify.READERS["a11y"] = lambda c: ""
            vd = call(_step(d))
        self.assertEqual(vd["source"], "pixel")


class Postcondition(unittest.TestCase):
    def test_element_rect_from_target(self):
        tgt = SimpleNamespace(x=50, y=60, rect=(40, 50, 20, 12),
                              label="OK")
        c = verify.postcondition("click", "OK", "50,60@logical", tgt)
        self.assertEqual(c["kind"], "element")
        self.assertEqual(c["rect"], [40, 50, 20, 12])
        self.assertEqual(c["label"], "OK")

    def test_point_region_box(self):
        tgt = SimpleNamespace(x=100, y=100, rect=None, label="")
        c = verify.postcondition("click", "", "100,100@logical", tgt)
        self.assertEqual(c["kind"], "region")
        self.assertEqual(c["rect"], [52, 52, 96, 96])
        self.assertEqual(c["point"], [100, 100])

    def test_arg_coords_when_no_target(self):
        c = verify.postcondition("click", "100,100", "100,100@logical",
                                 None)
        self.assertEqual(c["kind"], "region")
        self.assertEqual(c["rect"], [52, 52, 96, 96])

    def test_no_region_is_an_effect_claim(self):
        c = verify.postcondition("click", "menu icon", "menu icon",
                                 None)
        self.assertEqual(c["kind"], "effect")

    def test_control_rect_never_enters_the_claim(self):
                                                                      
                                                                  
        tgt = SimpleNamespace(x=140, y=130, rect=(100, 100, 80, 60),
                              label="Apply", source="control")
        c = verify.postcondition("click", "Apply", "140,130@logical",
                                 tgt)
        self.assertEqual(c["kind"], "region")
        self.assertNotEqual(c["rect"][:2], [100, 100])
        self.assertEqual(c["point"], [140, 130])
                                                                          
        tgt2 = SimpleNamespace(x=50, y=60, rect=(40, 50, 20, 12),
                               label="OK", source="a11y")
        c2 = verify.postcondition("click", "OK", "50,60@logical", tgt2)
        self.assertEqual(c2["kind"], "element")
        self.assertEqual(c2["rect_src"], "a11y")


class MoveAbstain(LadderCase):

    def test_move_abstains_not_missed(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)                                
        s = _step(d, name="move", arg="30,40@logical")
        vd = call(s)
        self.assertEqual(vd["verdict"], "unverifiable")
        self.assertEqual(vd["source"], "none")
        self.assertFalse(vd["corroborated"])

    def test_move_still_scores_a_refusal(self):
                                                                    
                                          
        d = _turn_dir(self.root, effect="refused")
        s = _step(d, name="move", effect="refused")
        vd = call(s)
        self.assertEqual(vd["verdict"], "refused")

    def test_terminal_skips_the_move_capture(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)
        s = _step(d, name="move")
        s["verify"] = call(s)
        called = []

        def cap(path):
            called.append(path)
            return True
        out = verify.terminal_verdict(s, cfg={}, capture=cap,
                                      clients=[], monitors=MONS)
        self.assertIsNone(out)                                        
        self.assertEqual(called, [])

    def test_driver_named_move_abstains_too(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)
        s = _step(d, name="move_cursor")
        vd = call(s)
        self.assertEqual(vd["verdict"], "unverifiable")


class SuppressJson(LadderCase):

    def test_state_and_control_json_die_with_frames(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=True)
        (d / "before_state.json").write_text('{"tree": "text"}')
        (d / "control_before.json").write_text('{"inspect": {}}')
        (d / "control_after.json").write_text('{"inspect": {}}')
        clients = [{"class": "gcr-prompter", "title": "Password",
                    "mapped": True, "workspace": {"id": 1}}]
        vd = call(_step(d), clients=clients)
        self.assertEqual(vd["verdict"], "suppressed")
        self.assertEqual(list(d.glob("*.png")), [])
        self.assertFalse((d / "before_state.json").exists())
        self.assertFalse((d / "control_before.json").exists())
        self.assertFalse((d / "control_after.json").exists())
        ev = json.loads((d / "evidence.json").read_text())
        self.assertIn("control_before.json",
                      ev["suppression"]["deleted_frames"])
                                                                      
        self.assertTrue(ev["privacy_suppressed"])


class TerminalFreshClients(LadderCase):

    def test_inner_verdict_reruns_a_callable(self):
        d = _turn_dir(self.root)
        self.frames(d, changed=False)
        s = _step(d)
        s["verify"] = call(s)
        calls = []

        def clients_fn():
            calls.append(1)
            if len(calls) == 1:
                return []                                        
            return [{"class": "gcr-prompter", "title": "x",
                     "mapped": True, "workspace": {"id": 1}}]

        def cap(path):
            _write_png(path, blocks=[(60, 60, 150, 150)])
            return True
        vd = verify.terminal_verdict(s, cfg={}, capture=cap,
                                     clients=clients_fn,
                                     monitors=MONS)
                                                                   
                                                                
        self.assertGreaterEqual(len(calls), 2)
        self.assertEqual(vd["verdict"], "suppressed")

    def test_inner_verdict_ignores_stale_outer_list(self):
                                                                      
                                                                
        d = _turn_dir(self.root)
        self.frames(d, changed=False)
        s = _step(d)
        s["verify"] = call(s)
        spawned = {"visible": False}

        def clients_fn():
            if spawned["visible"]:
                return [{"class": "gcr-prompter", "title": "x",
                         "mapped": True, "workspace": {"id": 1}}]
            return []

        def cap(path):
            spawned["visible"] = True                            
            _write_png(path, blocks=[(60, 60, 150, 150)])
            return True
        vd = verify.terminal_verdict(s, cfg={}, capture=cap,
                                     clients=clients_fn,
                                     monitors=MONS)
        self.assertEqual(vd["verdict"], "suppressed")


DRIVE = {"pointer": {"mode": "drive", "backend": "auto"},
         "brain": {"default": "lmstudio:fake"},
         "brain.lmstudio": {"tools": "true", "vision": "false",
                            "kind": "openai_compat",
                            "base_url": "http://127.0.0.1:1"}}
