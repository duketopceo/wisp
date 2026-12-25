import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from wisp import act, actloop, commands, copy, devrun, send, session, settle, tools
from wisp.actloop import progress
import test_actloop as base


def setUpModule():
    global _P
    _P = mock.patch.object(act, "_write_pack")
    _P.start()


def tearDownModule():
    _P.stop()


WINDOW = (0, 30, 400, 270)
SCREEN = (0, 0, 400, 300)


class Desk:

    def __init__(self):
        self.rects = {}
        self.title = "Ordinary page"
        self.windows = ("0x1",)
        self.window = WINDOW
        self.dark = False
        self.grabs = []

    def paint(self, key, x, y, w, h, value=255):
        self.rects[key] = (x, y, w, h, value)

    def toggle(self, key, x, y, w, h):
        if self.rects.pop(key, None) is None:
            self.paint(key, x, y, w, h)

    def grab(self, region, scale):
        self.grabs.append(region)
        if self.dark:
            return None
        rx, ry, rw, rh = region or SCREEN
        w, h = int(rw * scale), int(rh * scale)
        px = bytearray(w * h * 3)
        for x, y, bw, bh, v in self.rects.values():
            x0, x1 = max(0, int((x - rx) * scale)), min(w, int((x + bw - rx) * scale))
            for row in range(max(0, int((y - ry) * scale)),
                             min(h, int((y + bh - ry) * scale))):
                if x1 > x0:
                    px[(row * w + x0) * 3:(row * w + x1) * 3] =\
                        bytes([v]) * ((x1 - x0) * 3)
        return w, h, bytes(px), (rx, ry, rw, rh)

    def state(self):
        if self.dark:
            return None, self.window
        return ("0x1", "firefox", self.title, self.windows), self.window

    def probe(self):
        return progress.Probe(grab=self.grab, state=self.state)


def judged(desk, act_on, targets=()):
    probe = desk.probe()
    before = probe.look(targets)
    act_on()
    return progress.compare(before, probe.again(before))


class Regions(unittest.TestCase):
    def test_small_corner_change_returns_a_rectangle_there(self):
        desk = Desk()
        res = judged(desk, lambda: desk.paint("dot", 380, 280, 10, 8))
        self.assertIs(res.changed, True)
        self.assertEqual(res.rect, (380, 280, 10, 8))
        probe = desk.probe()
        after = probe.look().pixels
        del desk.rects["dot"]
        self.assertLess(settle.frame_diff(probe.look().pixels, after),
                        settle.SETTLE_DIFF)

    def test_blinking_caret_is_not_progress(self):
        desk = Desk()
        res = judged(desk, lambda: desk.paint("caret", 100, 100, 2, 18))
        self.assertIs(res.changed, False)
        self.assertIsNone(res.rect)

    def test_a_tiny_typed_echo_is_progress(self):
        desk = Desk()
        desk.paint("caret", 100, 100, 2, 18)

        def type_one():
            desk.paint("glyph", 100, 106, 8, 10)
            desk.paint("caret", 110, 100, 2, 18)
        self.assertIs(judged(desk, type_one).changed, True)

    def test_a_dot_is_not_mistaken_for_a_caret(self):
        desk = Desk()
        res = judged(desk, lambda: desk.paint("bullet", 100, 100, 6, 6))
        self.assertIs(res.changed, True)

    def test_clock_change_far_from_the_click_is_not_progress(self):
        desk = Desk()
        res = judged(desk, lambda: desk.paint("clock", 360, 5, 30, 14),
                     [progress.around(20, 200)])
        self.assertIs(res.changed, False)

    def test_clicking_the_bar_itself_is_judged_near_the_target(self):
        desk = Desk()
        res = judged(desk, lambda: desk.paint("bar", 180, 2, 40, 20),
                     [progress.around(200, 12)])
        self.assertIs(res.changed, True)

    def test_a_change_elsewhere_in_the_window_counts(self):
        desk = Desk()
        res = judged(desk, lambda: desk.paint("tabs", 300, 40, 80, 14),
                     [progress.around(20, 280)])
        self.assertIs(res.changed, True)

    def test_title_change_with_identical_pixels_is_progress(self):
        desk = Desk()
        res = judged(desk, lambda: setattr(desk, "title", "Saved"))
        self.assertIs(res.changed, True)
        self.assertIsNone(res.rect)

    def test_a_new_window_is_progress(self):
        desk = Desk()
        res = judged(desk, lambda: setattr(desk, "windows", ("0x1", "0x2")))
        self.assertIs(res.changed, True)

    def test_unavailable_capture_is_unknown(self):
        desk = Desk()
        desk.dark = True
        self.assertIsNone(judged(desk, lambda: None).changed)

class Count(unittest.TestCase):
    def setUp(self):
        self.desk = Desk()
        self.guard = progress.Guard(self.desk.probe())
        self.t = 0.0

    def act(self, effect=None):
        stuck = self.guard.confirm()
        before = self.guard.look()
        if effect:
            effect()
        res = self.guard.watch(before, 0.4, 0.1, sleep=self.tick,
                               clock=lambda: self.t)
        step = {}
        self.guard.note(before, res, step)
        return stuck, step

    def tick(self, s):
        self.t += s

    def test_third_ineffective_action_is_stuck_once_confirmed(self):
        for _ in range(3):
            self.assertFalse(self.act()[0])
        self.assertTrue(self.guard.confirm())

    def test_a_real_change_resets_the_count(self):
        self.act()
        self.act()
        self.act(lambda: self.desk.paint("menu", 100, 100, 80, 60))
        self.act()
        self.act()
        self.assertFalse(self.guard.confirm())

    def test_unknown_capture_neither_adds_nor_resets(self):
        self.act()
        self.act()
        self.assertFalse(self.guard.confirm())
        self.desk.dark = True
        for _ in range(4):
            self.assertFalse(self.act()[0])
        self.assertFalse(self.guard.confirm())
        self.desk.dark = False
        self.act()
        self.assertTrue(self.guard.confirm())

    def test_a_late_change_is_counted_as_progress(self):
        self.act()
        self.act()
        _, step = self.act()
        self.assertIs(step["progress"]["changed"], False)
        self.desk.paint("slow", 50, 100, 120, 80)
        self.assertFalse(self.guard.confirm())
        self.assertIs(step["progress"]["changed"], True)
        self.assertEqual(step["progress"]["rect"], (50, 100, 120, 80))

    def test_the_wait_returns_as_soon_as_a_change_is_seen(self):
        self.act(lambda: self.desk.paint("menu", 100, 100, 80, 60))
        self.assertEqual(self.t, 0.0)
        self.act()
        self.assertAlmostEqual(self.t, 0.4, delta=0.11)


class LoopBase(unittest.TestCase):
    def rig(self, replies, effects=None, vision="false", **kw):
        rig = base.fresh_table_each_turn(self, base.Rig(self, replies, **kw))
        rig.desk = Desk()
        real = rig.run_tool

        def run_tool(name, arg, cfg, harness=None):
            out = real(name, arg, cfg, harness)
            if name != "screenshot" and effects:
                effects(rig.desk, name, arg)
            return out
        rig.run_tool = run_tool
        return rig

    def go(self, rig, steps=None):
        with mock.patch.object(tools, "run", side_effect=rig.run_tool),\
             base.ordinary_window(),\
             mock.patch.object(send, "release_all"):
            return actloop.run(
                "do it", rig.cfg, initial_image="aGk=", steps_out=steps,
                _stream=rig.stream, _frame=rig.screen.frame,
                _sleep=rig.clock.sleep, _clock=rig.clock.now,
                _table=rig.table_fn, _probe=rig.desk.probe(),
                _proof=base.Proven())

    def names(self, rig):
        return [c[0] for c in rig.calls]

    def assertStopped(self, result):
        self.assertTrue(result.startswith("STALLED (stuck: "), result)
        self.assertIn("three actions in a row changed nothing", result)


class Loop(LoopBase):
    def test_three_scrolls_at_the_end_of_a_page_stop(self):
        rig = self.rig(["scroll 5 5 0 3\nscroll 5 5 0 4\nscroll 5 5 0 5\n"
                        "scroll 5 5 0 6"])
        self.assertStopped(self.go(rig))
        self.assertEqual(self.names(rig), ["scroll"] * 3)

    def test_three_different_actions_across_replies_stop(self):
        rig = self.rig(["scroll 5 5 0 3", 'type "a"', "press tab",
                        'done shows "Finished" "ok"'])
        result = self.go(rig)
        self.assertStopped(result)
        self.assertEqual(len(rig.streams), 3)
        self.assertNotIn(result.split(" ")[0], devrun._OK_PREFIXES)
        self.assertEqual(copy.translate_result(result)["text"],
                         "got stuck, nothing changed")
        self.assertIn("couldn't do that", session._spoken_result(result))

    def test_done_straight_after_the_third_stops(self):
        rig = self.rig(['scroll 5 5 0 3\nscroll 5 5 0 4\npress tab\ndone shows "Finished" "ok"'])
        self.assertStopped(self.go(rig))

    def test_wait_and_say_do_not_count(self):
        rig = self.rig(['scroll 5 5 0 3\nwait 100\nsay "hm"\nwait 100\n'
                        'scroll 5 5 0 4', 'done shows "Finished" "ok"'])
        self.assertTrue(self.go(rig).startswith("ACTED"))

    def test_two_quiet_copies_do_not_stop_a_good_task(self):
        def effects(desk, name, arg):
            if name == "type_text":
                desk.paint("echo", 100, 100, 60, 12)
        rig = self.rig(['press ctrl+c\npress ctrl+c\ntype "x"\n'
                        'press ctrl+c\npress ctrl+c', 'done shows "Finished" "ok"'], effects)
        self.assertTrue(self.go(rig).startswith("ACTED"))

    def test_a_change_between_replies_keeps_the_task_going(self):
        rig = self.rig(["scroll 5 5 0 3", "scroll 5 5 0 4",
                        "scroll 5 5 0 5", 'done shows "Finished" "ok"'])
        stream = rig.stream

        def late(*a, **kw):
            if len(rig.streams) == 2:
                rig.desk.paint("page", 0, 100, 200, 100)
            return stream(*a, **kw)
        rig.stream = late
        self.assertTrue(self.go(rig).startswith("ACTED"))

    def test_each_step_carries_the_progress_result(self):
        def effects(desk, name, arg):
            if name == "type_text":
                desk.paint("echo", 100, 100, 60, 12)
        rig = self.rig(['type "hi"\nscroll 5 5 0 3', 'done shows "Finished" "ok"'], effects)
        steps = []
        self.go(rig, steps)
        self.assertEqual(steps[0]["progress"]["changed"], True)
        self.assertEqual(steps[0]["progress"]["rect"], (100, 100, 60, 12))
        self.assertEqual(steps[0]["progress"]["area"], WINDOW)
        self.assertEqual(steps[1]["progress"]["changed"], False)
        self.assertIsNone(steps[1]["progress"]["rect"])

    def test_click_target_maps_image_pixels_at_scale_two(self):
        from wisp import points
        mons = [{"name": "A", "x": 1920, "y": 0, "width": 3840,
                 "height": 2160, "scale": 2.0}]
        rig = self.rig(["click 100 200", 'done shows "Finished" "ok"'])
        rig.desk.window = (1920, 30, 400, 270)
        steps = []
        with mock.patch.object(points, "monitors", return_value=mons),\
             mock.patch.object(points, "SHOT_ORIGIN", (1920, 0)),\
             mock.patch.object(points, "img_space_is_logical",
                               return_value=True):
            self.go(rig, steps)
        self.assertEqual(steps[0]["progress"]["area"],
                         progress.around(2020, 200))

    def test_a_browser_page_target_is_never_judged_from_the_screen(self):
        rig = self.rig(["scroll 5 5 0 3\nscroll 5 5 0 4\nscroll 5 5 0 5\n"
                        "scroll 5 5 0 6", 'done shows "Finished" "ok"'],
                       cfg={"agent": {}, "screen": {"dom_page": "1"}})
        self.assertTrue(self.go(rig).startswith("ACTED"))

    def test_an_element_action_is_judged_at_its_rectangle(self):
        from wisp import elements

        class Row:
            n, rect = 4, (10, 2, 40, 20)

        class Table:
            rows = [Row()]

            def render(self, seq):
                return '#4 button "Save" @10,10'
        rig = self.rig(["press #4", 'done shows "Finished" "ok"'])
        rig.table_fn = None
        steps = []
        with mock.patch.object(elements, "read_table", return_value=Table()):
            self.go(rig, steps)
        self.assertEqual(steps[0]["progress"]["area"], Row.rect)


class Overlayed:
    focus = None
    steps = ()

    def emit_event(self, *a, **kw):
        pass

    def transition(self, *a, **kw):
        pass


class OverlayMark(LoopBase):
    def setUp(self):
        from wisp import points
        for p in (mock.patch.object(points, "img_space_is_logical",
                                    return_value=True),
                  mock.patch.object(points, "monitors", return_value=[]),
                  mock.patch.object(points, "SHOT_ORIGIN", (0, 0))):
            p.start()
            self.addCleanup(p.stop)

    def marked(self, replies, effects=None, **kw):
        def draw(desk, name, arg):
            if name == "click":
                x, y = (int(v) for v in arg.split("@")[0].split(","))
                desk.paint("mark", x - 12, y - 12, 24, 24)
            if effects:
                effects(desk, name, arg)
        return self.rig(replies, draw, **kw)

    def run_marked(self, rig):
        steps = []
        with mock.patch.object(tools, "run", side_effect=rig.run_tool),\
             base.ordinary_window(),\
             mock.patch.object(send, "release_all"):
            result = actloop.run(
                "do it", rig.cfg, state=Overlayed(), initial_image="aGk=",
                steps_out=steps, _stream=rig.stream, _frame=rig.screen.frame,
                _sleep=rig.clock.sleep, _clock=rig.clock.now,
                _table=rig.table_fn, _probe=rig.desk.probe(),
                _proof=base.Proven())
        return result, steps

    def test_a_mark_alone_is_unknown(self):
        rig = self.marked(["click 100 100", 'done shows "Finished" "ok"', 'done shows "Finished" "ok"'],
                          react=True)
        _, steps = self.run_marked(rig)
        self.assertIsNone(steps[0]["progress"]["changed"])
        self.assertIsNone(steps[0]["progress"]["rect"])

    def test_a_change_reaching_outside_the_mark_box_counts(self):
        def effects(desk, name, arg):
            desk.paint("menu", 90, 90, 150, 20)
        rig = self.marked(["click 100 100", 'done shows "Finished" "ok"'], effects, react=True)
        _, steps = self.run_marked(rig)
        self.assertIs(steps[0]["progress"]["changed"], True)

    def test_mark_only_clicks_do_not_reset_earlier_ineffective_actions(self):
        rig = self.marked(["scroll 5 5 0 3\nscroll 5 5 0 4",
                           "click 100 100", "click 250 200", "click 100 200",
                           "scroll 5 5 0 5", 'done shows "Finished" "ok"'], react=True)
        result, _ = self.run_marked(rig)
        self.assertStopped(result)
        self.assertEqual(self.names(rig),
                         ["scroll", "scroll", "click", "click", "click",
                          "scroll"])

    def test_a_coarse_no_change_click_still_refuses_done(self):
        rig = self.marked(['click 100 100\ndone shows "Finished" "clicked"', 'done shows "Finished" "again"'])
        self.run_marked(rig)
        self.assertIn("changed nothing", rig.fed_back(1))
        self.assertIn("done refused", rig.fed_back(1))

    def test_the_previous_mark_leaving_is_not_progress(self):
        def effects(desk, name, arg):
            if name == "scroll":
                desk.rects.pop("mark", None)
        rig = self.marked(["click 100 100\nscroll 5 5 0 3", 'done shows "Finished" "ok"',
                           'done shows "Finished" "ok"'], effects, react=True)
        _, steps = self.run_marked(rig)
        self.assertIsNone(steps[1]["progress"]["changed"])

    def test_the_previous_mark_box_expires(self):
        def effects(desk, name, arg):
            if name == "scroll":
                desk.paint("row", 90, 90, 20, 20, 128)
        rig = self.marked(["click 100 100\nwait 9000\nscroll 5 5 0 3",
                           'done shows "Finished" "ok"'], effects, react=True)
        _, steps = self.run_marked(rig)
        self.assertIs(steps[1]["progress"]["changed"], True)

    def test_without_an_overlay_a_small_change_at_the_target_counts(self):
        def effects(desk, name, arg):
            desk.paint("tick", 95, 95, 10, 10)
        rig = self.rig(["click 100 100", 'done shows "Finished" "ok"'], effects, react=True)
        steps = []
        self.go(rig, steps)
        self.assertIs(steps[0]["progress"]["changed"], True)


class HyprState(unittest.TestCase):
    def test_window_rectangle_title_focus_and_window_list(self):
        from wisp import hypr
        active = {"address": "0x1", "class": "kitty", "title": "a",
                  "at": [10, 40], "size": [800, 600], "workspace": {"id": 1}}
        with mock.patch.object(hypr, "query", side_effect=lambda n: active
                               if n == "activewindow" else [active]):
            identity, rect = progress.hypr_state()
            active = dict(active, title="b")
            other, _ = progress.hypr_state()
        self.assertEqual(rect, (10, 40, 800, 600))
        self.assertNotEqual(identity, other)

    def test_no_compositor_is_unknown(self):
        from wisp import hypr
        with mock.patch.object(hypr, "query", side_effect=hypr.HyprError("x")):
            self.assertEqual(progress.hypr_state(), (None, None))


if __name__ == "__main__":
    unittest.main()
