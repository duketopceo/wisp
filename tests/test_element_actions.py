"""U2: element actions (press_el / type_el / focus_el), re-verify before
act, and snap. Fake Atspi only; no bus, no compositor."""
import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wisp import (cancel, cua_safety, element_actions as ea,  # noqa: E402
                  elements as el, grounding, policy, send, tools)
from tests.test_elements import FOCUS, FakeAtspi, Node  # noqa: E402
from wisp import elementtree as et  # noqa: E402

START = 777


class ANode(Node):
    """Node with writable interfaces that record what was done to them."""

    def __init__(self, *a, editable_text=False, **kw):
        super().__init__(*a, **kw)
        self.done, self.inserted, self.focused = [], [], 0
        self.editable_text = editable_text

    def get_action_iface(self):
        if not self.actions:
            return None

        def do_action(i):
            self.done.append(self.actions[i])
            return True
        return SimpleNamespace(
            get_n_actions=lambda: len(self.actions),
            get_action_name=lambda i: self.actions[i], do_action=do_action)

    def get_editable_text_iface(self):
        if not self.editable_text:
            return None

        def insert_text(pos, text, n):
            self.inserted.append((pos, text, n))
            return True
        return SimpleNamespace(insert_text=insert_text)

    def get_component_iface(self):
        base = super().get_component_iface()
        if base is None:
            return None

        def grab_focus():
            self.focused += 1
            return True
        base.grab_focus = grab_focus
        return base


def make(**over):
    """A frame with: 0 Save (click), 1 Plain (no action), 2 Name (entry),
    3 Off (disabled), 4 Label-ish text (editable false)."""
    save = ANode("Save", "push button", (10, 10, 60, 24), actions=["click"])
    plain = ANode("Plain", "push button", (80, 10, 60, 24))
    name = ANode("Name", "entry", (10, 50, 200, 24),
                 states=("showing", "enabled", "editable"),
                 editable_text=True, text="")
    off = ANode("Off", "push button", (150, 10, 60, 24), actions=["click"],
                states=("showing",))
    combo = ANode("Pick", "check box", (220, 10, 60, 24),
                  actions=["activate", "toggle"])
    panel = ANode("", "panel", (0, 0, 800, 600),
                  kids=[save, plain, name, off, combo])
    frame = ANode("main", "frame", (0, 0, 800, 600),
                  states=("showing", "active", "enabled"), kids=[panel])
    return frame, dict(save=save, plain=plain, name=name, off=off,
                       combo=combo)


class Env:
    def __init__(self, frame, pid=4242, start=START):
        self.frame, self.pid = frame, pid
        self.app = Node("Fixture App", "application", pid=pid, kids=[frame])
        self.start = start
        self.focus = dict(FOCUS)

    def tree(self):
        return et.AtspiTree(focused=lambda: dict(self.focus),
                            clients=lambda: [],
                            atspi=FakeAtspi([self.app]), snap=False)

    def table(self, seq=1):
        return el.read_table(seq, tree=self.tree(),
                             proc_start=lambda p: self.start)

    def row(self, name):
        return next(r for r in self.table().rows if r.name == name)

    def call(self, fn, arg, cfg=None, table=None, start=None):
        cfg = {"pointer": {"mode": "drive"}} if cfg is None else cfg
        tab = table or self.table()
        s = self.start if start is None else start
        return fn(arg, cfg, table=tab, tree_factory=self.tree,
                  proc_start=lambda p: s)


def n_of(env, name):
    return f"#{env.row(name).n}"


class Actions(unittest.TestCase):
    def setUp(self):
        self.frame, self.n = make()
        self.env = Env(self.frame)

    def test_press_calls_doaction_and_never_moves_pointer(self):
        with mock.patch("wisp.tools.system.click") as clk, \
                mock.patch("wisp.tools.system.move") as mv:
            out = self.env.call(ea.press_el, n_of(self.env, "Save"))
        self.assertTrue(out.startswith("PRESSED"), out)
        self.assertEqual(self.n["save"].done, ["click"])
        clk.assert_not_called()
        mv.assert_not_called()

    def test_press_prefers_the_documented_action_order(self):
        out = self.env.call(ea.press_el, n_of(self.env, "Pick"))
        self.assertTrue(out.startswith("PRESSED"), out)
        self.assertEqual(self.n["combo"].done, ["activate"])  # not toggle

    def test_press_goes_through_the_send_boundary(self):
        seen = []
        real = send.send

        def spy(fn, *a, **kw):
            seen.append(fn)
            return real(fn, *a, **kw)
        with mock.patch.object(send, "send", spy):
            self.env.call(ea.press_el, n_of(self.env, "Save"))
        self.assertTrue(seen)

    def test_a_stop_before_send_does_no_action(self):
        tok = cancel.CancelToken()
        tok.cancel()
        with cancel.bind(tok):
            out = self.env.call(ea.press_el, n_of(self.env, "Save"))
        self.assertIn("stopped_before_send", out)
        self.assertEqual(self.n["save"].done, [])

    def test_type_inserts_text_into_an_editable_element(self):
        out = self.env.call(ea.type_el, f"{n_of(self.env, 'Name')} hello")
        self.assertTrue(out.startswith("TYPED"), out)
        self.assertEqual([i[1] for i in self.n["name"].inserted], ["hello"])

    def test_type_on_a_non_editable_element_is_refused(self):
        out = self.env.call(ea.type_el, f"{n_of(self.env, 'Save')} hello")
        self.assertIn("not_editable", out)
        self.assertEqual(self.n["save"].inserted, [])

    def test_focus_grabs_focus(self):
        out = self.env.call(ea.focus_el, n_of(self.env, "Name"))
        self.assertTrue(out.startswith("FOCUSED"), out)
        self.assertEqual(self.n["name"].focused, 1)

    def test_no_action_falls_back_to_a_centre_click_in_normal_mode(self):
        with mock.patch("wisp.tools.system.click",
                        return_value="CLICKED(210,72)") as clk:
            out = self.env.call(ea.press_el, n_of(self.env, "Plain"))
        self.assertEqual(out, "CLICKED(210,72)")
        self.assertEqual(clk.call_args[0][0], "210,72@logical")

    def test_no_action_in_background_mode_never_clicks(self):
        cfg = {"pointer": {"mode": "drive"}, "act": {"mode": "background"}}
        with mock.patch("wisp.tools.system.click") as clk:
            out = self.env.call(ea.press_el, n_of(self.env, "Plain"), cfg)
        clk.assert_not_called()
        self.assertTrue(out.startswith("REFUSED"), out)
        self.assertIn("no_action", out)

    def test_guide_mode_does_nothing_but_point(self):
        cfg = {"pointer": {"mode": "guide"}}
        out = self.env.call(ea.press_el, n_of(self.env, "Save"), cfg)
        self.assertTrue(out.startswith("GUIDE("), out)
        self.assertEqual(self.n["save"].done, [])

    def test_unknown_element_number_fails_without_input(self):
        out = self.env.call(ea.press_el, "#99")
        self.assertTrue(out.startswith("FAIL"), out)

    def test_no_table_fails(self):
        self.assertTrue(ea.press_el("#1", {}).startswith("FAIL"))


class Reverify(unittest.TestCase):
    def setUp(self):
        self.frame, self.n = make()
        self.env = Env(self.frame)
        self.tab = self.env.table()
        self.arg = n_of(self.env, "Save")

    def act(self, **kw):
        return self.env.call(ea.press_el, self.arg, table=self.tab, **kw)

    def test_a_moved_frame_gives_stale_target_and_no_input_ae1(self):
        self.n["save"].ext = (10, 40, 60, 24)        # 30 px lower
        out = self.act()
        self.assertIn("stale_target", out)
        self.assertEqual(self.n["save"].done, [])

    def test_a_small_shift_within_8px_still_acts(self):
        self.n["save"].ext = (14, 14, 60, 24)
        self.assertTrue(self.act().startswith("PRESSED"))

    def test_a_shift_over_8px_is_stale(self):
        self.n["save"].ext = (19, 10, 60, 24)
        self.assertIn("stale_target", self.act())

    def test_a_renamed_element_is_stale(self):
        self.n["save"].name = "Delete"
        out = self.act()
        self.assertIn("stale_target", out)
        self.assertEqual(self.n["save"].done, [])

    def test_a_role_change_is_stale(self):
        self.n["save"].role = "link"
        self.assertIn("stale_target", self.act())

    def test_becoming_disabled_after_the_read_is_stale(self):
        self.n["save"].states = {"showing"}
        self.assertIn("stale_target", self.act())
        self.assertEqual(self.n["save"].done, [])

    def test_an_element_disabled_in_the_table_is_refused(self):
        out = self.env.call(ea.press_el, n_of(self.env, "Off"))
        self.assertIn("element_disabled", out)
        self.assertEqual(self.n["off"].done, [])

    def test_a_vanished_element_is_stale(self):
        self.frame.kids[0].kids.remove(self.n["save"])
        self.assertIn("stale_target", self.act())

    def test_a_different_process_start_is_off_target(self):
        out = self.env.call(ea.press_el, self.arg, table=self.tab,
                            start=START + 1)
        self.assertIn("off_target_element", out)
        self.assertEqual(self.n["save"].done, [])

    def test_a_different_pid_is_off_target(self):
        self.env.app.pid = 9999
        self.assertIn("off_target_element", self.act())
        self.assertEqual(self.n["save"].done, [])

    def test_type_and_focus_reverify_too(self):
        self.n["name"].ext = (10, 200, 200, 24)
        arg = n_of(self.env, "Name")
        for fn, a in ((ea.type_el, f"{arg} x"), (ea.focus_el, arg)):
            self.assertIn("stale_target",
                          self.env.call(fn, a, table=self.tab))
        self.assertEqual(self.n["name"].inserted, [])
        self.assertEqual(self.n["name"].focused, 0)


class Safety(unittest.TestCase):
    NEW = ("press_el", "type_el", "focus_el")

    def test_registered_with_tiers_matching_click_type_text_click(self):
        want = {"press_el": "click", "type_el": "type_text",
                "focus_el": "click"}
        for name, twin in want.items():
            e, t = tools.get(name), tools.get(twin)
            self.assertIsNotNone(e, name)
            self.assertEqual(e[1], t[1])
            self.assertEqual(tools.meta_of(name), tools.meta_of(twin))
            self.assertTrue(callable(e[0]))

    def test_name_keyed_sets(self):
        for n in self.NEW:
            self.assertIn(n, policy.SENSITIVE_MUTATING)
            self.assertIn(n, policy.LOCK_AFTER_HARD_NO)
            self.assertIn(n, cua_safety.GUARDED)
        self.assertIn("type_el", tools.TEXT_INPUT)
        self.assertNotIn("press_el", tools.TEXT_INPUT)
        self.assertIn("type_el", cua_safety.KEYBOARD)
        self.assertIn("press_el", cua_safety.POINTER)
        self.assertIn("focus_el", cua_safety.POINTER)

    def test_schemas_offer_the_tools(self):
        names = {t["function"]["name"]
                 for t in tools.tool_schemas({"act": {"engine": "v3"}})}
        self.assertTrue(set(self.NEW) <= names)

    def test_always_human_trips_each_tool(self):
        for n in self.NEW:
            with self.subTest(n):
                arg = "#2 are you a robot" if n == "type_el" \
                    else "#2 captcha"
                self.assertEqual(policy.hard_stop(n, arg), "always_human")
                self.assertIn("REFUSED", policy.preempted(n, arg, {}) or "")

    def test_live_secret_key_is_refused_for_type_el(self):
        key = "sk_live_" + "a1B2c3D4e5F6g7H8"
        self.assertEqual(policy.hard_stop("type_el", f"#2 {key}"),
                         "credentials")
        self.assertIn("secret key",
                      policy.preempted("type_el", f"#2 {key}", {}) or "")

    def test_hard_decline_locks_each_tool_to_an_ask(self):
        for n in self.NEW:
            with self.subTest(n):
                ctx = policy.gate_ctx()
                ctx["hard_declined"] = True
                tier = {"asked": False}

                def confirm(prompt, kind="confirm", always=False,
                            _t=tier):
                    _t["asked"] = True
                    return False
                confirm.last, confirm.rich = "", True
                policy.gate(n, "#1", {}, confirm, ctx=ctx)
                self.assertTrue(tier["asked"])

    def test_a_risky_element_name_asks_for_press_el(self):
        ctx = policy.gate_ctx()
        ctx["element"] = {"#1": {"name": "Send"}}
        self.assertTrue(policy.floor("press_el", "#1", ctx))
        ctx["element"] = {"#1": {"name": "Save draft notes"}}
        self.assertEqual(policy.floor("press_el", "#1", ctx), "")


class Snap(unittest.TestCase):
    def tree(self, *els):
        t = SimpleNamespace()
        t.at_point = lambda x, y: next(
            (e for e in els if et.contains(e.rect, x, y)), None)
        return t

    def tgt(self, x, y, source="model"):
        return grounding.Target(x, y, "global", 1.0, source)

    def test_snap_moves_to_the_centre_of_the_element_under_the_point(self):
        e = et.Element("Save", "push button", (100, 100, 60, 24))
        out = grounding.snap_target(self.tgt(105, 103), tree=self.tree(e))
        self.assertEqual((out.x, out.y), (130, 112))
        self.assertTrue(out.snapped)
        self.assertEqual((out.snapped_from), (105, 103))

    def test_snap_alone_is_not_evidence(self):
        e = et.Element("Save", "push button", (100, 100, 60, 24))
        out = grounding.snap_target(self.tgt(105, 103), tree=self.tree(e))
        self.assertFalse(out.element_backed)
        self.assertEqual(out.source, "model")
        self.assertIsNone(out.rect)

    def test_snap_leaves_positional_roles_alone(self):
        for role in ("text", "slider", "scroll bar", "terminal"):
            e = et.Element("x", role, (100, 100, 200, 24))
            out = grounding.snap_target(self.tgt(105, 103),
                                        tree=self.tree(e))
            self.assertEqual((out.x, out.y), (105, 103), role)
            self.assertFalse(out.snapped, role)

    def test_snap_never_moves_onto_a_different_element(self):
        big = et.Element("Wide", "push button", (100, 100, 200, 24))
        small = et.Element("Tiny", "push button", (195, 105, 10, 10))
        # point in Wide only; Wide's centre (200,112) lies inside Tiny
        out = grounding.snap_target(self.tgt(110, 104),
                                    tree=self.tree(small, big))
        self.assertEqual((out.x, out.y), (110, 104))
        self.assertFalse(out.snapped)

    def test_no_element_means_no_snap(self):
        out = grounding.snap_target(self.tgt(5, 5), tree=self.tree())
        self.assertEqual((out.x, out.y, out.snapped), (5, 5, False))

    def test_element_backed_targets_are_left_alone(self):
        t = grounding.Target(105, 103, "global", 0.9, "a11y", "Save", "",
                             (100, 100, 60, 24))
        e = et.Element("Save", "push button", (100, 100, 60, 24))
        self.assertIs(grounding.snap_target(t, tree=self.tree(e)), t)

    def test_unavailable_tree_leaves_the_target(self):
        t = self.tgt(1, 1)
        u = et.UnavailableTree("none")
        self.assertIs(grounding.snap_target(t, tree=u), t)


class SnapContract(unittest.TestCase):
    """The click guard in tools.system._pointer."""

    CFG = {"pointer": {"mode": "drive"}}

    def run_click(self, hit, snapped=True, human=False):
        from wisp.tools import system
        t = grounding.Target(130, 112, "global", 1.0, "model",
                             snapped=snapped, snapped_from=(105, 103))
        reg = mock.MagicMock()
        reg.click.return_value = SimpleNamespace(
            ok=True, backend="ydotool", delivery="pointer")
        seen = []

        def at_point(x, y, cfg=None):
            seen.append((x, y))
            return hit
        with mock.patch.object(system, "_resolve_target", return_value=t), \
                mock.patch.object(grounding, "target_at_point", at_point), \
                mock.patch.object(grounding, "pixel_grounded_ok",
                                  return_value=False), \
                mock.patch.object(grounding, "snap_target",
                                  side_effect=lambda tg, *a, **k: tg), \
                mock.patch("wisp.points.monitors", return_value=[
                    {"name": "A", "x": 0, "y": 0, "width": 800,
                     "height": 600, "scale": 1}]), \
                mock.patch("wisp.points.on_screen", return_value=True), \
                mock.patch("wisp.delivery.resolve_backend",
                           return_value="ydotool"), \
                mock.patch("wisp.pointer.Registry", return_value=reg), \
                mock.patch.object(system, "_human_coordinates",
                                  return_value=human), \
                mock.patch.object(system._vp, "is_isolated",
                                  return_value=False):
            out = system.click("105,103", self.CFG)
        return out, reg, seen

    def test_a_snapped_click_with_no_independent_evidence_is_refused(self):
        out, reg, seen = self.run_click(hit=None)
        self.assertTrue(out.startswith("REFUSED"), out)
        reg.click.assert_not_called()
        self.assertEqual(seen, [(105, 103)])   # asked at the ORIGINAL point

    def test_a_snapped_click_with_independent_evidence_runs(self):
        hit = grounding.Target(105, 103, "global", 0.9, "a11y", "Save", "",
                               (100, 100, 60, 24))
        out, reg, seen = self.run_click(hit=hit)
        self.assertEqual(out, "CLICKED(130,112)")
        reg.click.assert_called_once()
        self.assertEqual(seen, [(105, 103)])


class Norm1000(unittest.TestCase):
    def test_gemini_reply_converts_on_a_3440x1440_monitor(self):
        self.assertTrue(grounding.model_wants_norm1000("google/gemini-2.5"))
        self.assertFalse(grounding.model_wants_norm1000("gpt-5"))
        self.assertEqual(grounding.norm1000_to_px(500, 500, 3440, 1440),
                         (1720, 720))
        self.assertEqual(grounding.norm1000_to_px(1000, 0, 3440, 1440),
                         (3439, 0))
        self.assertIsNone(grounding.norm1000_to_px(1001, 5, 3440, 1440))

    def test_no_second_model_table(self):
        self.assertFalse(hasattr(ea, "_NORM1000_MODELS"))
        self.assertEqual(grounding._NORM1000_MODELS[0], "gemini")


class V2Surface(unittest.TestCase):
    def test_element_tools_stay_out_of_v2(self):
        from wisp import tools
        names = lambda cfg: {t["function"]["name"]
                             for t in tools.tool_schemas(cfg)}
        self.assertFalse(tools.V3_ONLY & names({"act": {"engine": "v2"}}))
        self.assertFalse(tools.V3_ONLY & names(None))
        self.assertTrue(tools.V3_ONLY <= names({"act": {"engine": "v3"}}))
        self.assertFalse(tools.V3_ONLY & set(tools.describe()))



if __name__ == "__main__":
    unittest.main()
