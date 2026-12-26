import base64
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, ".")
from wisp import act, actloop, blank, brain, cancel, context, grounding
from wisp import platform, points, redact, stage_capture, tools
from wisp.tools import system

GEMINI = {"name": "p", "model": "google/gemini-3.5-flash-lite",
          "vision": "true", "tools": "true"}
OTHER = {**GEMINI, "model": "openai/gpt-5"}

_PATCHES = []
REDACT = redact.apply


def setUpModule():
    for p in (mock.patch.object(act, "_write_pack"),
              mock.patch.object(act, "_record_traj"),
              mock.patch.object(context, "snapshot", return_value=""),
              mock.patch.object(points, "monitors", return_value=[]),
              mock.patch.object(points, "SHOT_ORIGIN", (0, 0)),
              mock.patch("wisp.trajectories.context_for", return_value=""),
              mock.patch("wisp.goals.context_text", return_value=""),
              mock.patch("wisp.platform.active_window", return_value={
                  "class": "firefox", "title": "Ordinary page"})):
        p.start()
        _PATCHES.append(p)


def tearDownModule():
    while _PATCHES:
        _PATCHES.pop().stop()


def png(w, h):
    raw = (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
           + struct.pack(">II", w, h) + b"\x08\x02\x00\x00\x00")
    return base64.b64encode(raw).decode()


def url(w, h):
    return "data:image/png;base64," + png(w, h)


def calls(*pairs):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": f"c{i}", "type": "function",
         "function": {"name": n, "arguments": json.dumps({"arg": a})}}
        for i, (n, a) in enumerate(pairs)]}


DONE = {"role": "assistant", "content": "done"}


class Run:
    def __init__(self, replies, provider=GEMINI, size=(5168, 1440),
                 results=None, request="", cfg=None, state=None,
                 shot_size=None, task="open Finished", image=True):
        self.ran, self.gated, self.sent, self.rulers = [], [], [], []
        replies = iter(list(replies) + [DONE] * 4)
        results = results or {}
        real_gate = act._gate

        def post(messages, _cfg):
            self.sent.append(json.loads(json.dumps(messages)))
            return next(replies)

        def run_tool(name, arg, cfg, harness=None):
            self.ran.append((name, arg))
            if name == "screenshot":
                self.rulers.append((cfg or {}).get("screen", {}).get("_ruler"))
            out = results.get(name)
            if callable(out):
                return out(arg, cfg)
            if out is not None:
                return out
            if name == "screenshot":
                return "SHOT later.png" if shot_size else "SKIP (no shot)"
            return {"click": "CLICKED(1,1)", "move": "MOVED(1,1)"}.get(
                name, "OK")

        def gate(name, arg, *a, **k):
            self.gated.append((name, arg))
            return real_gate(name, arg, *a, **k)

        with mock.patch.object(brain, "provider", return_value=provider),\
                mock.patch.object(brain, "supports_tools",
                                  return_value=True),\
                mock.patch.object(brain, "action_text", return_value=False),\
                mock.patch.object(act, "_post", side_effect=post),\
                mock.patch.object(act, "_gate", side_effect=gate),\
                mock.patch.object(tools, "run", side_effect=run_tool),\
                mock.patch.object(system, "model_image",
                                  return_value=url(*(shot_size or size))):
            self.steps = []
            self.out = act.run_act_loop(
                task, cfg or {"agent": {}, "act": {"engine": "v2"}},
                state=state, initial_image=png(*size) if image else None,
                user_request=request, steps_out=self.steps)

    def pointed(self):
        return [c for c in self.ran if c[0] in ("click", "move", "ground")]

    def text(self, post=-1):
        out = []
        for m in self.sent[post]:
            c = m.get("content")
            if isinstance(c, list):
                out += [p["text"] for p in c if p.get("type") == "text"]
            elif c:
                out.append(c)
        return "\n".join(out)


class Units(unittest.TestCase):
    def test_a_normalising_model_clicks_where_it_aimed(self):
        run = Run([calls(("click", "346,120"))])
        self.assertEqual(run.pointed(), [("click", "1788,173")])
        self.assertIn(("click", "1788,173"), run.gated)
        self.assertEqual(run.steps[0]["arg"], "1788,173")

    def test_move_and_ground_points_convert_too(self):
        run = Run([calls(("move", "500,500"), ("ground", "500,500"))],
                  size=(2000, 1000))
        self.assertEqual(run.pointed(), [("move", "1000,500"),
                                         ("ground", "1000,500")])

    def test_the_prompt_and_captions_name_one_unit(self):
        run = Run([DONE])
        text = run.text()
        self.assertEqual(text.count("0 to 1000"), 2)
        self.assertNotIn("5168", text)
        self.assertNotIn("screenshot's pixels", text)

    def test_the_model_never_sees_click_positions(self):
        run = Run([calls(("click", "346,120")), calls(("move", "1,1"))],
                  results={"click": "CLICKED(1788,173)",
                           "move": "MOVE-GUIDE(5,1)"}, shot_size=(800, 600))
        text = run.text()
        self.assertNotIn("1788,173", text)
        self.assertNotIn("(5,1)", text)
        self.assertIn("click 346,120", text)
        self.assertEqual(run.steps[0]["result"].split(" —")[0],
                         "CLICKED(1788,173)")

    def test_the_latest_screenshot_sets_the_size(self):
        run = Run([calls(("screenshot", "")), calls(("click", "500,500"))],
                  shot_size=(800, 600))
        self.assertEqual(run.pointed(), [("click", "400,300")])
        self.assertIn("0 to 1000", run.text(1))
        self.assertNotIn("800x600", run.text(1))

    def test_a_reply_is_read_against_the_image_it_answered(self):
        run = Run([calls(("key", "tab"), ("click", "500,500"))],
                  shot_size=(800, 600))
        self.assertEqual(run.pointed(), [("click", "2584,720")])

    def test_ground_then_click_lands_exactly_there(self):
        landed = []
        spot = grounding.Target(1776, 183, "global", 1.0, "a11y")

        def click(arg, cfg):
            landed.append(system._parse_xy(arg))
            return "CLICKED(1776,183)"

        with mock.patch.object(grounding, "ground_target",
                               return_value=spot):
            run = Run([calls(("ground", "save button")),
                       calls(("click", "1776,183@logical"))],
                      results={"ground": system.ground, "click": click})
        self.assertIn("GROUNDED(1776,183@logical)", run.text(1))
        self.assertEqual(landed, [(1776, 183)])
        self.assertEqual(run.steps[0]["result"], "GROUNDED(1776,183)")

    def test_a_logical_position_is_not_converted(self):
        run = Run([calls(("click", "1776,183@logical"))])
        self.assertEqual(run.pointed(), [("click", "1776,183@logical")])

    def test_coordinates_the_user_gave_are_not_converted(self):
        for request in ("click at 500,300", "move to 500, 300."):
            with self.subTest(request=request):
                run = Run([calls(("click", "500,300"))], request=request)
                self.assertEqual(run.pointed(), [("click", "500,300")])

    def test_other_numbers_in_the_request_do_not_exempt_a_point(self):
        run = Run([calls(("click", "500,300"))],
                  request="click 1500,3000 then", size=(2000, 1000))
        self.assertEqual(run.pointed(), [("click", "1000,300")])

    def test_a_point_past_1000_is_refused_with_the_reason(self):
        run = Run([calls(("click", "3666,549"))])
        self.assertEqual(run.pointed(), [])
        self.assertEqual(run.gated, [])
        self.assertIn("REFUSED", run.text(1))
        self.assertIn("0 to 1000", run.steps[0]["result"])

    def test_no_screenshot_yet_refuses_a_raw_point(self):
        run = Run([calls(("click", "500,500"))], image=False)
        self.assertEqual(run.pointed(), [])
        self.assertIn("no screen image", run.steps[0]["result"])

    def test_a_guide_click_still_draws_its_marker(self):
        state = mock.MagicMock()
        state.focus, state.steps = {}, []
        with mock.patch("wisp.state.action_add"),\
                mock.patch("wisp.state.action_set"),\
                mock.patch("wisp.tools.system.hypr_env", return_value={}):
            Run([calls(("click", "346,120"))], state=state,
                results={"click": system.click},
                cfg={"agent": {}, "pointer": {"mode": "guide",
                                              "snap": False},
                     "act": {"engine": "v2"}})
        guides = [c.kwargs["guide"] for c in state.transition.call_args_list
                  if "guide" in c.kwargs]
        self.assertEqual([(g["x"], g["y"]) for g in guides], [(1788, 173)])

    def test_earlier_runs_do_not_show_click_positions(self):
        prior = "- prior success: click 1788,173 → type_text 1,000"
        with mock.patch("wisp.trajectories.context_for", return_value=prior):
            text = Run([DONE]).text()
        self.assertNotIn("1788,173", text)
        self.assertIn("type_text 1,000", text)


    def test_only_pointing_words_exempt_a_pair(self):
        for request in ("compare 500,300 with the total",
                        "the clicker shows 500,300"):
            with self.subTest(request=request):
                run = Run([calls(("click", "500,300"))], request=request,
                          size=(2000, 1000))
                self.assertEqual(run.pointed(), [("click", "1000,300")])

    def test_every_pointing_word_keeps_the_users_point(self):
        for request in ("Tap 500,300", "go to 500,300",
                        "move the mouse to (500,300)",
                        "click on the 500,300"):
            with self.subTest(request=request):
                run = Run([calls(("click", "500,300"))], request=request)
                self.assertEqual(run.pointed(), [("click", "500,300")])

    def test_the_task_stands_in_for_a_missing_request(self):
        run = Run([calls(("click", "500,300"))], task="click at 500,300")
        self.assertEqual(run.pointed(), [("click", "500,300")])

    def test_only_the_position_token_is_removed(self):
        for name, result, heard in (
                ("click", "CLICKED Export 1,250 rows",
                 "CLICKED Export 1,250 rows"),
                ("click", "CLICKED(1788,173) [10,20,30,40]",
                 "CLICKED [10,20,30,40]"),
                ("move", "MOVE-GUIDE(5,1) (no pointer)",
                 "MOVE-GUIDE (no pointer)"),
                ("press_el", "GUIDE(5,1) #3", "GUIDE #3")):
            with self.subTest(result=result):
                self.assertEqual(act._model_text(name, result), heard)

    def test_the_retry_nudge_keeps_other_numbers(self):
        run = Run([calls(("launch", "report")),
                   {"role": "assistant", "content": "It failed."}],
                  results={"launch": "FAIL (rows 1,250 and 3,400 differ)"})
        self.assertIn("Do not stop or offer yet", run.text())
        nudge = run.sent[-1][-1]["content"]
        self.assertIn("1,250 and 3,400", nudge)

    def test_an_observed_frame_gives_no_pixel_size(self):
        run = Run([calls(("observe", ""))],
                  results={"observe": "SHOT later.png"})
        text = run.text(1)
        self.assertIn("observed frame", text)
        self.assertNotIn("5168x1440", text)
        messages = []
        with mock.patch.object(system, "model_image",
                               return_value=url(800, 600)):
            act._attach_image(messages, "x.png", {}, coords=False)
        self.assertIn("800x600 px", messages[0]["content"][0]["text"])

    def test_in_loop_screenshots_ask_for_the_matching_ruler(self):
        for provider, ruler in ((GEMINI, "norm1000"), (OTHER, None),
                                ({**GEMINI, "vision": "false"}, None)):
            with self.subTest(model=provider["model"]):
                run = Run([calls(("screenshot", ""))], provider=provider,
                          shot_size=(800, 600))
                self.assertEqual(run.rulers[:1], [ruler])


def drawn(cfg, size=(2000, 1000)):
    argvs = []

    def magick(argv, **kw):
        argvs.append(argv)
        return mock.Mock(returncode=0)

    mon = [{"name": "A", "x": 0, "y": 0, "width": size[0],
            "height": size[1], "scale": 1}]

    def capture(path, output):
        return ["grim", str(path)]

    with tempfile.TemporaryDirectory() as tmp,\
            mock.patch.object(system.config, "DATA_DIR", pathlib.Path(tmp)),\
            mock.patch.object(points, "monitors", return_value=mon),\
            mock.patch("wisp.screen_state.unavailable", return_value=None),\
            mock.patch("wisp.cua_safety.capture_blocked", return_value=""),\
            mock.patch("wisp.platform.screenshot_cmd", side_effect=capture),\
            mock.patch("wisp.redact.apply", return_value=""),\
            mock.patch.object(system, "hypr_env", return_value={}),\
            mock.patch.object(system.shutil, "which", return_value="magick"),\
            mock.patch.object(system, "_GRID_FONT", ""),\
            mock.patch.object(system._cancel, "run", side_effect=magick):
        def run(argv, **kw):
            if argv[0] == "grim":
                pathlib.Path(argv[1]).write_bytes(b"png")
            return magick(argv, **kw)
        system._cancel.run.side_effect = run
        system.screenshot("", cfg)
    argv = argvs[-1]
    return argv[argv.index("-draw") + 1]


PIXEL_DRAW = " ".join(
    [f"line {x},0 {x},1000" for x in range(100, 2000, 100)]
    + [f"line 0,{y} 2000,{y}" for y in range(100, 1000, 100)]
    + [f"text {x + 2},12 '{x}'" for x in range(0, 2000, 100)]
    + [f"text 2,{y + 12} '{y}'" for y in range(0, 1000, 100)])


class Ruler(unittest.TestCase):
    def test_other_callers_draw_pixels_as_before(self):
        self.assertEqual(drawn({}), PIXEL_DRAW)
        self.assertEqual(drawn(None), PIXEL_DRAW)

    def test_a_normalising_loop_gets_tenths(self):
        self.assertEqual(drawn({"screen": {"_ruler": "norm1000"}}), " ".join(
            [f"line {x},0 {x},1000" for x in range(200, 2000, 200)]
            + [f"line 0,{y} 2000,{y}" for y in range(100, 1000, 100)]
            + [f"text {i * 200 + 2},12 '{i * 100}'" for i in range(10)]
            + [f"text 2,{i * 100 + 12} '{i * 100}'" for i in range(10)]))


PIXEL_JPEG = b"\xff\xd8pixel"
TENTHS_JPEG = b"\xff\xd8tenths"
CAPTURE_CFG = {"brain": {}, "agent": {}}


def data_url(raw):
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode()


def framed(pixel, tenths):
    return stage_capture._framed(pixel, tenths)


class FirstImage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        self.argvs, self.boom, self.code = [], None, 0
        self.redact = lambda path, cfg: ""
        self.blocked = ""
        mon = [{"name": "A", "x": 0, "y": 0, "width": 2000,
                "height": 1000, "scale": 1}]
        for p in (
                mock.patch("wisp.config.RUN_DIR", self.dir),
                mock.patch("wisp.config.load_config",
                           return_value=CAPTURE_CFG),
                mock.patch.object(points, "monitors", return_value=mon),
                mock.patch("wisp.cua_safety.capture_blocked",
                           side_effect=lambda *a: self.blocked),
                mock.patch.object(platform, "screenshot_cmd",
                                  lambda out, output=None: ["grim", str(out)]),
                mock.patch("wisp.redact.apply",
                           side_effect=lambda *a, **k: self.redact(*a)),
                mock.patch.object(blank, "blank_reason", return_value=""),
                mock.patch.object(stage_capture, "_pl", return_value=mock.Mock(
                    capture_screen=stage_capture.capture_screen,
                    hypr_env=lambda: {})),
                mock.patch.object(system.shutil, "which",
                                  return_value="magick"),
                mock.patch.object(system, "_GRID_FONT", ""),
                mock.patch.object(cancel, "run", side_effect=self.command)):
            p.start()
            self.addCleanup(p.stop)

    def command(self, argv, **kw):
        if argv[0] == "grim":
            raw = base64.b64decode(png(2000, 1000))
            pathlib.Path(argv[1]).write_bytes(raw)
            return mock.Mock(returncode=0)
        self.argvs.append(argv)
        for i, a in enumerate(argv):
            if a.endswith(".tenths.jpg"):
                pathlib.Path(a).write_bytes(TENTHS_JPEG)
                if self.boom:
                    raise self.boom
            elif a.endswith(".model.jpg"):
                pathlib.Path(a).write_bytes(PIXEL_JPEG)
        return mock.Mock(returncode=self.code)

    def shot(self, provider=GEMINI, cfg=CAPTURE_CFG):
        with mock.patch.object(brain, "provider", return_value=provider):
            return stage_capture.turn_screenshot(cfg)

    def left(self):
        return sorted(p.name for p in self.dir.iterdir()
                      if p.suffix == ".jpg")

    def test_a_normalising_loop_gets_a_copy_and_the_rest_keep_pixels(self):
        got = self.shot()
        self.assertEqual(got, data_url(PIXEL_JPEG))
        self.assertEqual(got.tenths, data_url(TENTHS_JPEG))
        self.assertEqual(len(self.argvs), 1)
        self.assertEqual(self.left(), [])

    def test_a_pixel_model_runs_todays_command(self):
        got = self.shot(OTHER)
        self.assertEqual(getattr(got, "tenths", ""), "")
        argv = self.argvs[-1]
        self.assertEqual(argv[:4], ["magick", argv[1], "-resize",
                                    "2000x1000!"])
        self.assertNotIn("mpr:plain", argv)
        self.assertEqual(argv[argv.index("-draw") + 1], PIXEL_DRAW)
        self.assertEqual(argv[-5:], ["-write", argv[1], "-quality", "85",
                                     argv[1] + ".model.jpg"])

    def test_the_copy_is_the_resized_picture_with_the_tenths_ruler(self):
        self.shot(OTHER)
        plain = self.argvs[-1]
        self.shot()
        argv = self.argvs[-1]
        png_path = argv[1]
        same = [a.replace(png_path, plain[1]) for a in argv]
        same, plain = [["gray:" if a.startswith("gray:") else a for a in v]
                       for v in (same, plain)]
        at = same.index("mpr:plain")
        self.assertEqual(same[at - 1], "-write")
        self.assertIn("2000x1000!", same[:at])
        self.assertNotIn("-draw", same[:at])
        del same[at - 1:at + 1]
        self.assertEqual(same[:len(plain) - 1], plain[:-1])
        self.assertEqual(same[len(plain) - 1:len(plain) + 3], [
            "-write", plain[-1], "+delete", "mpr:plain"])
        self.assertIn("text 202,12 '100'", argv[-4])
        self.assertTrue(argv[-1].endswith(".tenths.jpg"))

    def test_a_failed_command_falls_back_to_todays_image(self):
        self.code = 1
        with mock.patch.object(system, "model_image",
                               return_value="data:today"):
            got = self.shot()
        self.assertEqual(got, "data:today")
        self.assertEqual(getattr(got, "tenths", ""), "")
        self.assertNotIn(".tenths.jpg", "".join(self.left()))

    def test_a_cancel_leaves_no_copy(self):
        self.boom = cancel.Cancelled()
        got = self.shot()
        self.assertEqual(getattr(got, "tenths", ""), "")
        self.assertEqual(self.left(), [])

    def test_an_error_after_the_capture_leaves_no_copy(self):
        with mock.patch.object(stage_capture, "_png_b64",
                               side_effect=OSError("disk")),\
                self.assertRaises(OSError):
            self.shot()
        self.assertNotIn(".tenths.jpg", "".join(self.left()))

        def broken(path, cfg):
            raise OSError("redact")
        self.redact = broken
        self.assertIsNone(self.shot())
        self.assertNotIn(".tenths.jpg", "".join(self.left()))

    def test_a_blank_frame_leaves_no_copy(self):
        with mock.patch.object(blank, "blank_reason", return_value="black"):
            self.assertIsInstance(self.shot(), blank.Blind)
        self.assertEqual(self.left(), [])

    def test_a_blocked_window_is_never_captured(self):
        self.blocked = "password manager"
        self.assertIsNone(self.shot())
        self.assertEqual(self.argvs, [])

    def test_a_shot_that_cannot_be_redacted_leaves_no_copy(self):
        self.redact = lambda path, cfg: "a sensitive window is visible"
        self.assertIsNone(self.shot())
        self.assertEqual(self.left(), [])

    def test_a_redacted_shot_never_sends_the_unredacted_copy(self):
        def paint(path, cfg):
            with open(path, "ab") as f:
                f.write(b"blanked")
            later = os.stat(path).st_mtime + 5
            os.utime(path, (later, later))
            return ""
        self.redact = paint
        with mock.patch.object(system, "model_image",
                               return_value="data:redacted"):
            got = self.shot()
        self.assertEqual(got, "data:redacted")
        self.assertEqual(getattr(got, "tenths", ""), "")
        self.assertNotIn(".tenths.jpg", "".join(self.left()))

    def test_drawn_marks_reach_both_copies(self):
        with mock.patch("wisp.scribble.apply",
                        side_effect=lambda s, m: (s + "+ink", "hint")):
            got, hint = stage_capture._marked(framed("a", "b"), {"w": 1})
        self.assertEqual((got, got.tenths, hint), ("a+ink", "b+ink", "hint"))

    def loop(self, provider, engine, image=None):
        if image is None:
            image = framed(url(2000, 1000), url(1000, 500))
        with mock.patch.object(brain, "provider", return_value=provider),\
                mock.patch.object(brain, "supports_tools",
                                  return_value=True),\
                mock.patch.object(brain, "action_text", return_value=False),\
                mock.patch.object(tools, "run",
                                  return_value="SKIP (no shot)"),\
                mock.patch.object(actloop, "run",
                                  return_value="ok") as v3,\
                mock.patch.object(act, "_post", return_value=DONE) as post:
            act.run_act_loop("open it", {"agent": {},
                                         "act": {"engine": engine}},
                             initial_image=image)
        if engine == "v3":
            return v3.call_args.args[5]
        sent = post.call_args.args[0][1]["content"]
        if isinstance(sent, str):
            return None
        return sent[1]["image_url"]["url"]

    def test_both_engines_take_the_copy_only_for_a_normalising_model(self):
        for engine in ("v2", "v3"):
            with self.subTest(engine=engine):
                self.assertEqual(self.loop(GEMINI, engine), url(1000, 500))
                self.assertEqual(self.loop(OTHER, engine), url(2000, 1000))


    def test_redaction_blanks_the_same_boxes_on_the_copy(self):
        seen = []

        def black(path, boxes):
            seen.append((str(path), boxes))
            with open(path, "ab") as f:
                f.write(b"#")
            return True
        with mock.patch("wisp.redact.apply", REDACT),\
                mock.patch.object(redact.cua_safety, "settings",
                                  return_value={"safety": True}),\
                mock.patch.object(redact, "rects",
                                  return_value=([(0, 0, 100, 100)], True)),\
                mock.patch.object(redact, "blank", side_effect=black),\
                mock.patch.object(system, "model_image",
                                  return_value="data:redacted"):
            got = self.shot()
        self.assertEqual([p.rsplit(".png", 1)[1] for p, _ in seen],
                         ["", ".tenths.jpg"])
        self.assertEqual(seen[0][1], seen[1][1])
        self.assertEqual(got.tenths, data_url(TENTHS_JPEG + b"#"))
        self.assertNotIn(".tenths.jpg", "".join(self.left()))

    def test_a_copy_that_cannot_be_blanked_is_never_sent(self):
        with mock.patch("wisp.redact.apply", REDACT),\
                mock.patch.object(redact.cua_safety, "settings",
                                  return_value={"safety": True}),\
                mock.patch.object(redact, "rects",
                                  return_value=([(0, 0, 100, 100)], True)),\
                mock.patch.object(
                    redact, "blank",
                    side_effect=lambda p, b: not str(p).endswith(".jpg")),\
                mock.patch.object(system, "model_image",
                                  return_value="data:redacted"):
            got = self.shot()
        self.assertEqual(got.tenths, "")
        self.assertNotIn(".tenths.jpg", "".join(self.left()))

    def test_a_loop_without_the_copy_never_sends_the_pixel_ruler(self):
        for engine in ("v2", "v3"):
            with self.subTest(engine=engine):
                bare = framed(url(2000, 1000), "")
                self.assertNotEqual(self.loop(GEMINI, engine, bare),
                                    url(2000, 1000))
                self.assertEqual(self.loop(OTHER, engine, bare),
                                 url(2000, 1000))


@unittest.skipUnless(shutil.which("magick"), "needs ImageMagick")
class BlankedCopy(unittest.TestCase):
    def test_a_jpeg_copy_stays_a_jpeg_with_the_box_black(self):
        with tempfile.TemporaryDirectory() as tmp:
            png_path = os.path.join(tmp, "a.png")
            copy = os.path.join(tmp, "a.png.tenths.jpg")
            for p in (png_path, copy):
                subprocess.run(["magick", "-size", "200x100", "xc:white", p],
                               check=True, capture_output=True)
            with mock.patch.object(redact.cua_safety, "settings",
                                   return_value={"safety": True}),\
                    mock.patch.object(redact, "rects", return_value=(
                        [(0, 0, 100, 100)], True)):
                why = redact.apply(
                    png_path, {}, copies=[copy],
                    monitors=[{"x": 0, "y": 0, "width": 200,
                               "height": 100, "scale": 1}])
            self.assertEqual(why, "")
            self.assertEqual(pathlib.Path(copy).read_bytes()[:2], b"\xff\xd8")
            got = subprocess.run(
                ["magick", copy, "-format",
                 "%[fx:p{50,50}.r<0.1] %[fx:p{150,50}.r>0.9]", "info:"],
                check=True, capture_output=True, text=True).stdout
            self.assertEqual(got, "1 1")


class StaleSidecar(unittest.TestCase):
    def test_a_sidecar_older_than_its_picture_is_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            shot = pathlib.Path(tmp) / "screen.png"
            side = pathlib.Path(tmp) / "screen.png.model.jpg"
            side.write_bytes(b"\xff\xd8x")
            shot.write_bytes(b"x")
            old = time.time() - 60
            os.utime(side, (old, old))
            self.assertIsNone(system._fresh_model_jpeg(shot))
            self.assertFalse(side.exists())


class Leftovers(unittest.TestCase):
    def test_only_old_capture_files_are_removed(self):
        hexed = "0123456789abcdef" * 2
        gone = ["screen.png", f"screen-{hexed}.png",
                f"screen-{hexed}.png.model.jpg",
                f"screen-{hexed}.png.tenths.jpg", "screen.png.tenths.jpg",
                f"screen-{hexed}.png.jpg", f"screen.png.{hexed}.gray"]
        kept = ["state.json", "screen.png.bak", "my-screen.png",
                "screen-1.png", f"screen-{hexed}.jpg"]
        with tempfile.TemporaryDirectory() as tmp:
            run = pathlib.Path(tmp) / "run"
            run.mkdir()
            old = time.time() - 700
            for name in gone + kept:
                (run / name).write_bytes(b"x")
                os.utime(run / name, (old, old))
            fresh = run / f"screen-{'f' * 32}.png"
            fresh.write_bytes(b"x")
            target = pathlib.Path(tmp) / "screen.png"
            target.write_bytes(b"x")
            os.utime(target, (old, old))
            link = run / f"screen-{'e' * 32}.png"
            link.symlink_to(target)
            os.utime(link, (old, old), follow_symlinks=False)
            with mock.patch("wisp.config.RUN_DIR", run):
                stage_capture.sweep_leftovers()
            self.assertEqual(sorted(p.name for p in run.iterdir()),
                             sorted(kept + [fresh.name, link.name]))
            self.assertTrue(target.exists())
            linked = pathlib.Path(tmp) / "linked"
            linked.symlink_to(run)
            old_shot = run / "screen.png"
            old_shot.write_bytes(b"x")
            os.utime(old_shot, (old, old))
            with mock.patch("wisp.config.RUN_DIR", linked):
                stage_capture.sweep_leftovers()
            self.assertTrue(old_shot.exists())

    def test_the_daemon_sweeps_after_it_takes_the_lock(self):
        src = pathlib.Path("wispd").read_text()
        body = src[src.index("def run_daemon"):]
        self.assertLess(body.index("instance.acquire()"),
                        body.index("sweep_leftovers()"))


class UserPoints(unittest.TestCase):
    def test_points_the_user_gave(self):
        for request in (
                "click the point (100, 200)",
                "click coordinates 100,200",
                "click x=100, y=200",
                "move it to 100,200",
                "drag from 100,200",
                "drag from 10,20 to 100,200",
                "double-click at 100,200",
                "please tap the coordinates: 100, 200."):
            with self.subTest(request=request):
                self.assertEqual(
                    act._in_pixels("click", "100,200", (2000, 1000),
                                   request), ("100,200", None))

    def test_numbers_that_are_not_points(self):
        for request, arg in (
                ("the total at 1,234", "1,234"),
                ("meet at 2,30", "2,30"),
                ("look at 10,000", "10,000"),
                ("click the row with 10,000", "10,000"),
                ("click 10,000", "10,000"),
                ("click 1,234,567", "1,234"),
                ("click Export 1,250 rows", "1,250"),
                ("click save. total 100,200", "100,200"),
                ("at 100,200", "100,200")):
            with self.subTest(request=request):
                self.assertNotEqual(
                    act._in_pixels("click", arg, (2000, 1000), request)[0],
                    arg)


class VerifyText(unittest.TestCase):
    CLAIM = {"kind": "region", "tool": "click", "label": "",
             "rect": [930, 510, 60, 60], "point": [960, 540]}

    def run_with_verdict(self, provider):
        verdict = {"verdict": "landed", "claim": dict(self.CLAIM)}
        with mock.patch.object(act, "_run_verify", return_value=verdict):
            return Run([calls(("click", "500,500"))], provider=provider)

    def test_a_normalising_model_never_reads_the_claimed_position(self):
        run = self.run_with_verdict(GEMINI)
        text = run.text()
        self.assertIn('"verdict":"landed"', text)
        self.assertIn('"kind":"region"', text)
        self.assertNotIn("960", text)
        self.assertNotIn('"rect"', text)
        self.assertEqual(run.steps[0]["verify"]["claim"], self.CLAIM)
        self.assertIn("960,540", run.steps[0]["result"])

    def test_a_pixel_model_reads_it_as_before(self):
        self.assertIn('"point":[960,540]',
                      self.run_with_verdict(OTHER).text())

    def test_other_text_is_left_alone(self):
        for result in ('OK verify {"claim": oops', 'OK — verify [1,2]',
                       'the list is [960,540]'):
            with self.subTest(result=result):
                self.assertEqual(act._model_text("key", result), result)


class OwnMessages(unittest.TestCase):
    def test_positions_wisp_wrote_are_removed_and_nothing_else(self):
        for name, result, heard in (
                ("click", "DRYRUN would click at 960,540",
                 "DRYRUN would click"),
                ("move", "DRYRUN would move at -5,3", "DRYRUN would move"),
                ("click", "FAIL (960,540 is off every screen (screen spans "
                 "0,0 to 5168,1440); re-aim from the latest screenshot)",
                 "FAIL (that point is off every screen; re-aim from the "
                 "latest screenshot)"),
                ("click", "FAIL (row 960,540 is missing)",
                 "FAIL (row 960,540 is missing)"),
                ("type_el", "DRYRUN would type_el at 1,000 rows",
                 "DRYRUN would type_el at 1,000 rows")):
            with self.subTest(result=result):
                self.assertEqual(act._model_text(name, result), heard)


class Unchanged(unittest.TestCase):
    def test_a_pixel_model_gets_the_same_text_and_clicks(self):
        run = Run([calls(("click", "346,120")),
                   calls(("click", "3666,549"))], provider=OTHER,
                  results={"click": "CLICKED(346,120)"})
        sent = run.sent[-1]
        self.assertEqual(sent[0]["content"], act.SYSTEM)
        self.assertIn("click/move take 'x,y' in that screenshot's pixels "
                      "or a target name", sent[0]["content"])
        self.assertEqual(
            sent[1]["content"][0]["text"],
            "[screen image: 5168x1440 px — click/move x,y use THESE "
            "pixels]\n\nopen Finished")
        self.assertIn("CLICKED(346,120)", run.text())
        self.assertEqual(run.pointed()[-1], ("click", "3666,549"))
        self.assertEqual(run.pointed()[0], ("click", "346,120"))

    def test_dom_mode_is_unchanged(self):
        cfg = {"agent": {}, "screen": {"dom_page": 1},
               "act": {"engine": "v2"}}
        run = Run([calls(("click", "3666,549"))], cfg=cfg)
        self.assertEqual(run.pointed(), [("click", "3666,549")])
        self.assertNotIn("0 to 1000", run.text())


if __name__ == "__main__":
    unittest.main()
