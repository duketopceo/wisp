import base64
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from test_actloop import Proven, Rig, ordinary_window
from wisp import act, actloop, brain, elements, send, tools
from wisp.elements import ElementRow

GEMINI = {"vision": "true", "model": "google/gemini-3.5-flash-lite"}
OTHER = {"vision": "true", "model": "openai/gpt-4.1-mini"}
DONE = 'done shows "Finished" "ok"'


def png(width, height):
    return base64.b64encode(
        b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
        + struct.pack(">II", width, height) + bytes(16)).decode()


class Units(unittest.TestCase):
    def go(self, replies, provider=GEMINI, size=(5168, 1440), results=None):
        rig = Rig(self, replies, react=True, results=results)
        with mock.patch.object(brain, "provider", return_value=provider),\
                mock.patch.object(tools, "run", side_effect=rig.run_tool),\
                ordinary_window(), mock.patch.object(send, "release_all"):
            rig.out = actloop.run(
                "open Finished", rig.cfg, initial_image=png(*size),
                _stream=rig.stream, _frame=rig.screen.frame,
                _sleep=rig.clock.sleep, _clock=rig.clock.now,
                _table=rig.table_fn, _proof=Proven())
        return rig

    def args(self, rig):
        return [c[:2] for c in rig.calls]

    def test_in_loop_screenshots_ask_for_the_matching_ruler(self):
        for provider, ruler in ((GEMINI, "norm1000"), (OTHER, None)):
            with self.subTest(model=provider["model"]):
                seen = []

                def run_tool(name, arg, cfg, harness=None):
                    if name == "screenshot":
                        seen.append(cfg.get("screen", {}).get("_ruler"))
                        return "SKIP (no shot)"
                    return "OK"

                rig = Rig(self, [DONE], react=True)
                with mock.patch.object(brain, "provider",
                                       return_value=provider),\
                        mock.patch.object(tools, "run",
                                          side_effect=run_tool),\
                        ordinary_window(),\
                        mock.patch.object(send, "release_all"):
                    actloop.run("open Finished", rig.cfg,
                                _stream=rig.stream, _frame=rig.screen.frame,
                                _sleep=rig.clock.sleep,
                                _clock=rig.clock.now, _table=rig.table_fn,
                                _proof=Proven())
                self.assertEqual(seen[:1], [ruler])

    def test_a_normalising_model_clicks_where_it_aimed(self):
        rig = self.go(["click 344 121", DONE])
        self.assertEqual(self.args(rig), [("click", "1778,174")])

    def test_another_model_still_answers_in_pixels(self):
        rig = self.go(["click 344 121", DONE], provider=OTHER)
        self.assertEqual(self.args(rig), [("click", "344,121")])
        self.assertIn("5168x1440 px", rig.fed_back(0))
        self.assertIn("pixels of the screen image", rig.fed_back(0))

    def test_the_prompt_names_one_unit(self):
        text = self.go([DONE]).fed_back(0)
        self.assertIn("0 to 1000", text)
        self.assertNotIn("5168", text)
        self.assertNotIn("pixels of the screen image", text)

    def test_inspect_converts_its_size_too(self):
        rig = self.go(["inspect 500 500 100 100", 'open "x"', DONE],
                      size=(2000, 1000))
        self.assertEqual(self.args(rig)[0],
                         ("observe", "1000,500,1200,600"))

    def test_a_point_past_1000_is_rejected_with_the_reason(self):
        rig = self.go(["click 3666 549", 'open "x"', DONE])
        self.assertEqual(self.args(rig), [("launch", "x")])
        self.assertIn("0 to 1000", rig.fed_back(1))
        self.assertIn("click 3666 549", rig.fed_back(1))

    def test_feedback_does_not_echo_pixels(self):
        rig = self.go(["click 344 121", DONE],
                      results={"click": "CLICKED(1778,174)"})
        self.assertIn("click 344 121 -> CLICKED", rig.fed_back(1))
        self.assertNotIn("1778,174", rig.fed_back(1))

    def test_a_missing_first_image_keeps_one_unit(self):
        rig = Rig(self, ["click 500 500", 'open "x"', "click 500 500", DONE],
                  react=True)
        shots = iter(["SKIP (screenshot skipped)"])

        def run_tool(name, arg, cfg, harness=None):
            if name == "screenshot":
                return next(shots, "SHOT later.png")
            return rig.run_tool(name, arg, cfg, harness)

        with mock.patch.object(brain, "provider", return_value=GEMINI),\
                mock.patch.object(tools, "run", side_effect=run_tool),\
                mock.patch("wisp.tools.system.model_image", return_value=(
                    "data:image/png;base64," + png(1920, 1080))),\
                ordinary_window(), mock.patch.object(send, "release_all"):
            actloop.run("open Finished", rig.cfg, _stream=rig.stream,
                        _frame=rig.screen.frame, _sleep=rig.clock.sleep,
                        _clock=rig.clock.now, _table=rig.table_fn,
                        _proof=Proven())
        self.assertEqual(self.args(rig),
                         [("launch", "x"), ("click", "960,540")])
        self.assertIn("no screen image", rig.fed_back(1))

    def test_dry_run_and_off_screen_results_hide_pixels(self):
        for result in ("DRYRUN would click at 960,540",
                       "FAIL (960,540 is off screen; screen spans 0,0)"):
            with self.subTest(result=result):
                rig = self.go(["click 500 500", 'open "x"', DONE],
                              results={"click": result})
                self.assertNotIn("960,540", rig.fed_back(1))

    def test_later_screenshots_use_the_same_unit(self):
        messages = []
        with mock.patch("wisp.tools.system.model_image",
                        return_value="data:image/png;base64," + png(800, 600)):
            act._attach_image(messages, "x.png", {}, why="after",
                              norm=True)
        text = messages[0]["content"][0]["text"]
        self.assertIn("0 to 1000", text)
        self.assertNotIn("800", text)

    def test_the_element_table_can_leave_out_its_pixels(self):
        row = ElementRow(n=4, role="button", name="Save @1,2", value="",
                         rect=(10, 20, 30, 40), path=(), enabled=True,
                         editable=False, showing=True, actions=(), pid=1,
                         start_time=1)
        table = elements.ElementTable(frame_seq=1, rows=[row])
        with mock.patch.object(elements.ElementTable, "for_frame",
                               return_value=table):
            self.assertIn(" @25,40", table.render(1))
            bare = table.render(1, coords=False)
        self.assertIn('#4 button "Save @1,2"', bare)
        self.assertNotIn("@25,40", bare)
        self.assertNotIn("logical px", bare)


if __name__ == "__main__":
    unittest.main()
