import base64
import json
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")
from wisp import act, brain, context, grounding, points, tools
from wisp.tools import system

GEMINI = {"name": "p", "model": "google/gemini-3.5-flash-lite",
          "vision": "true", "tools": "true"}
OTHER = {**GEMINI, "model": "openai/gpt-5"}

_PATCHES = []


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
        self.ran, self.gated, self.sent = [], [], []
        replies = iter(list(replies) + [DONE] * 4)
        results = results or {}
        real_gate = act._gate

        def post(messages, _cfg):
            self.sent.append(json.loads(json.dumps(messages)))
            return next(replies)

        def run_tool(name, arg, cfg, harness=None):
            self.ran.append((name, arg))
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
