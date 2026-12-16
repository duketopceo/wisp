#!/usr/bin/env python3
"""Window-free QML components (W20, Ember U4): static rules.

Every file under shell-plugin/components/ is a visual part that W21 to W23
mount inside their own windows. The rules keep it that way: no window or
process or file access, no hex literals or named colors (tokens come from
service.tokens), copy only through service.ui() / Copy, and every
`service.X` a component reads must exist on WispService and on the
harness FixtureService, so a fixture render can never drift from the real
service.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "shell-plugin"
COMP = PLUGIN / "components"
FIXTURE_SERVICE = ROOT / "tests" / "qml" / "harness" / "FixtureService.qml"

EXPECTED = ["AskChips", "Answer", "AgentRow", "AgentsTab", "BarActions", "BarMark", "BarPill", "Beacon", "Bubble", "Buddy", "Card", "Chip",
            "Composer", "ConfirmPill", "Creature", "DevTab", "DrawLayer", "EmptyState", "FirstRunCard",
            "HealthSection", "Icon", "Mark", "MemoryTab", "ModelCard", "NowTab", "OverlayLayer",
            "PanelTab", "Pill", "RateNote", "RateRow", "RunCard", "ScribbleLayer", "StatusLine", "StepRow",
            "StopControl", "TeachChip", "Transcript", "WeeklyRecapCard", "WhatsNewCard",
            # settings window controls (overhaul U3)
            "ScrollPage", "SectionHeader", "SettingRow", "ToggleControl",
            "SelectControl", "InputControl", "SearchControl",
            # settings window body (overhaul U4)
            "SettingsHost",
            # settings pages and search (overhaul U5)
            "SettingsPage",
            # management app views
            "AuditView", "BindsView", "HealthView", "SpendView",
            # Panel body and Quick tab (one-surface U2)
            "PanelBody", "QuickTab",
            # settings window Status and management pages (one-surface U3)
            "ManagePage", "HomeView", "ActivityView", "MemoryView", "AgentsView"]

FORBIDDEN = [
    (r"\bimport\s+Quickshell", "Quickshell import"),
    (r"\bimport\s+qs\.", "qs import"),
    (r"\b(PanelWindow|FloatingWindow|PopupWindow|Window|LazyLoader|"
     r"Variants|WlrLayershell)\s*\{", "window item"),
    (r"\b(Process|FileView|Socket|SplitParser|DataStream)\s*\{",
     "process or io item"),
    (r"state\.json|wispd\.sock|colors\.toml|shell\.toml", "direct file read"),
    (r"\bStyle\.|\bColor\.", "Omarchy Style/Color singleton"),
    (r"XMLHttpRequest", "xhr"),
]

_BLOCK = re.compile(r"/\*.*?\*/", re.S)
_LINE = re.compile(r"(?m)(^|[^:\"'\\])//.*$")
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
NAMED = re.compile(
    r"\"(red|green|blue|white|black|gray|grey|yellow|orange|purple|pink|"
    r"cyan|magenta|brown|silver|gold)\"", re.I)


def strip_comments(text):
    return _LINE.sub(lambda m: m.group(1), _BLOCK.sub("", text))


def code(path):
    return strip_comments(path.read_text())


# R2 / one-surface U4: metrics.js lost its old `font` and `spacing` blocks.
# These find a definition of either in metrics.js, and a read of either
# through the name a file imports metrics.js as.
OLD_BLOCKS = "font|spacing"
_METRICS_ALIAS = re.compile(
    r"""import\s+["'][^"']*metrics\.js["']\s+as\s+(\w+)""")
_OLD_DEF = re.compile(
    rf"(?m)^\s*(?:var|let|const|function)\s+({OLD_BLOCKS})\b")


def old_block_defs(text):
    """Names of old blocks that metrics.js source `text` defines."""
    return _OLD_DEF.findall(strip_comments(text))


def _drop_comment_lines(text):
    return re.sub(r"(?m)^\s*(//|\*|/\*).*$", "", text)


def metrics_aliases(text):
    """Names QML/JS `text` imports metrics.js as, ignoring commented lines."""
    return _METRICS_ALIAS.findall(_drop_comment_lines(text))


def old_block_reads(text):
    """(alias, block) for each read of an old block in QML/JS `text`."""
    # strip_comments() does not know about strings, so a read after "//"
    # inside a string would vanish; also search the raw text with only
    # whole-line comments removed
    stripped, raw = strip_comments(text), _drop_comment_lines(text)
    found = []
    for a in metrics_aliases(text):
        dot = rf"\b{a}\.({OLD_BLOCKS})\b"
        bracket = rf"""\b{a}\[\s*["']({OLD_BLOCKS})["']\s*\]"""
        for src in (stripped, raw):
            for pattern in (dot, bracket):
                found += [(a, m) for m in re.findall(pattern, src)]
    return sorted(set(found))


def service_members(text):
    names = set()
    for m in re.finditer(
            r"(?:property\s+(?:readonly\s+)?\w+(?:<[^>]*>)?\s+|"
            r"function\s+|signal\s+)(\w+)", text):
        names.add(m.group(1))
    return names


def used_service_members(src):
    return set(re.findall(r"\bservice\.(\w+)", src))


def _load_snap():
    """scripts/ui/snap.py as a module, without adding scripts/ui to
    sys.path (reuses the copy test_snap already imported, if any)."""
    import importlib.util
    import sys
    if "snap" in sys.modules:
        return sys.modules["snap"]
    spec = importlib.util.spec_from_file_location(
        "snap", ROOT / "scripts" / "ui" / "snap.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["snap"] = mod  # dataclasses resolve their module here
    spec.loader.exec_module(mod)
    return mod


class TestComponentSet(unittest.TestCase):
    def test_expected_components_exist(self):
        have = {p.stem for p in COMP.glob("*.qml")}
        self.assertEqual(set(EXPECTED) - have, set())
        self.assertEqual(have - set(EXPECTED), set(),
                         "new component: add it to EXPECTED and scenes.json")

    def test_every_component_has_a_scene(self):
        import json
        scenes = json.loads(
            (ROOT / "tests/qml/harness/scenes.json").read_text())
        # the layer is snapshotted by the Companion scene; Icon is an
        # asset glyph, BarActions is non-visual
        layers = {"Icon", "BarActions", "OverlayLayer"}
        self.assertEqual(set(EXPECTED) - layers - set(scenes), set())
        self.assertIn("Companion", scenes)

    def test_every_scene_has_goldens_in_both_themes(self):
        # one-surface U7: snap.py renders every case in light and dark, but
        # CI does not run it, so a missing golden must fail here. The case
        # list is snap.py's own, so each case keeps its own scale (laptop
        # viewports are 2x only; scale2 adds 2x in dark only).
        snap = _load_snap()
        cases = snap.cases()
        self.assertTrue(cases)
        missing = [c["id"] for c in cases
                   if not (snap.GOLDEN / f"{c['id']}.png").exists()]
        self.assertEqual(missing, [], "run scripts/ui/snap.py update")
        themes = {}
        for c in cases:
            scene = c["id"].split("/", 2)[2]   # drop <theme>/<scale>x/
            themes.setdefault(scene, set()).add(c["theme"])
        self.assertEqual(
            sorted(k for k, t in themes.items() if t != set(snap.THEMES)), [])

    def test_every_settings_page_and_panel_tab_has_a_scene(self):
        # one-surface U7: a new settings page, category or Panel tab cannot
        # ship without a snapshot scene of the real window body
        scenes = json.loads(
            (ROOT / "tests/qml/harness/scenes.json").read_text())
        schema = code(PLUGIN / "lib" / "settings_schema.js")
        sidebar = json.loads(
            re.search(r"var SIDEBAR = (\[.*?\])", schema).group(1))
        shown = {v.get("category") for name in ("SettingsHost",
                                                "SettingsHostMinimum")
                 for v in scenes[name]["variants"].values()}
        self.assertEqual([p for p in sidebar if p not in shown], [])
        panel = code(PLUGIN / "Panel.qml")
        tabs = json.loads(re.search(
            r"baseTabs: (\[.*?\])", panel).group(1).replace("'", '"'))
        tabs.append("devtab")   # Panel.qml adds it with the dev flag
        variants = scenes["PanelBody"]["variants"].values()
        covered = set()
        for v in variants:
            keys = v.get("tabKeys", tabs[:-1])
            covered.add(keys[v.get("tab", 0)])
        self.assertEqual([t for t in tabs if t not in covered], [])

    def test_metrics_lib_has_no_colors(self):
        src = code(PLUGIN / "lib" / "metrics.js")
        self.assertIsNone(HEX.search(src))
        self.assertIn(".pragma library", src)


class TestComponentRules(unittest.TestCase):
    def test_forbidden_constructs(self):
        for p in sorted(COMP.glob("*.qml")):
            src = code(p)
            for rx, what in FORBIDDEN:
                self.assertIsNone(re.search(rx, src), f"{p.name}: {what}")

    def test_tokens_only(self):
        for p in sorted(COMP.glob("*.qml")):
            src = code(p)
            self.assertIsNone(HEX.search(src), f"{p.name}: hex literal")
            self.assertIsNone(NAMED.search(src), f"{p.name}: named color")
            self.assertNotRegex(src, r"Qt\.(rgba|hsla|hsva)\(\s*[\d.]+\s*,",
                                p.name)

    def test_every_component_has_a_header_comment(self):
        for p in sorted(COMP.glob("*.qml")):
            lines = [ln for ln in p.read_text().splitlines()
                     if ln.strip()]
            body = [ln for ln in lines if not ln.startswith("import")]
            self.assertTrue(body[0].startswith("//"), p.name)

    def test_looping_animation_only_in_creature_and_gated(self):
        for p in sorted(COMP.glob("*.qml")):
            src = code(p)
            if re.search(r"Animation\.Infinite|loops:\s*Animation", src):
                # the bar pill's thinking arc is the one other loop (U3):
                # gated the same way, and only while thinking
                self.assertIn(p.stem, ("Creature", "BarPill"))
                self.assertIn("motionMode", src)
                self.assertIn("Motion.loops", src)
                if p.stem == "BarPill":
                    self.assertRegex(src, r'kind === "thinking"')

    def test_old_type_and_spacing_blocks_stay_gone(self):
        """R2 / one-surface U4: every surface reads the one scale
        (M.scale, M.fontSize). The old font and spacing blocks are deleted
        from metrics.js, and no QML or JS file in the plugin, the shells,
        the tests or the scripts reads them through whatever name it
        imports metrics.js as."""
        self.assertEqual(old_block_defs((PLUGIN / "lib" / "metrics.js").read_text()), [])
        files = [p for d in (PLUGIN, ROOT / "shells", ROOT / "tests", ROOT / "scripts")
                 for p in sorted(d.rglob("*")) if p.suffix in (".qml", ".js")]
        # the floors guard against a walk that silently finds nothing; the
        # plugin and shells alone hold under 100 files, so 120 also proves
        # tests/ and scripts/ were walked
        self.assertGreater(len(files), 120)
        seen = 0
        for p in files:
            text = p.read_text()
            seen += bool(metrics_aliases(text))
            self.assertEqual(old_block_reads(text), [],
                             f"{p.relative_to(ROOT)} reads an old metrics block")
        self.assertGreater(seen, 58)

    def test_old_block_guard_catches_planted_reads(self):
        """The guard above is not blind: planted reads in every form are
        reported, and lookalikes are not."""
        imp = 'import "../lib/metrics.js" as M\n'
        planted = {
            'M.font.body': [("M", "font")],
            'M["font"]': [("M", "font")],
            "M['spacing']": [("M", "spacing")],
            'M[ "font" ]': [("M", "font")],
            'M.fontSize("body", 1)': [],
            'M["fontSize"]': [],
            'XM["font"]': [],
            'other.font': [],
        }
        for line, want in planted.items():
            self.assertEqual(old_block_reads(imp + line + "\n"), want, line)
        self.assertEqual(
            old_block_reads('import "metrics.js" as Metrics\nMetrics[\'spacing\'].md\n'),
            [("Metrics", "spacing")])
        # no metrics.js import: nothing to read through
        self.assertEqual(old_block_reads('x["font"]\nx.spacing\n'), [])

    def test_old_block_guard_catches_planted_definitions(self):
        for src in ("var font = {}", "let font = 1", "const spacing = {}",
                    "function font() {}", "  var spacing = { sm: 8 }"):
            self.assertTrue(old_block_defs(src + "\n"), src)
        for src in ("var fontSize = 1", "function fontSize(n) {}",
                    "// var font = {}", "var scale = { font: {} }"):
            self.assertEqual(old_block_defs(src + "\n"), [], src)

    def test_motion_respects_service_mode(self):
        for p in sorted(COMP.glob("*.qml")):
            src = code(p)
            if re.search(r"\b(Behavior|NumberAnimation|ColorAnimation|"
                         r"SpringAnimation|SequentialAnimation)\b", src):
                self.assertIn("motionMode", src, p.name)


class TestCompanionRules(unittest.TestCase):
    """W21: no timers, no polling and no process spawns in components; the
    creature ships its baked shader and a plain-item fallback."""

    def test_no_timers_in_components(self):
        for p in sorted(COMP.glob("*.qml")):
            self.assertNotRegex(code(p), r"\bTimer\s*\{", p.name)

    def test_no_hyprctl_or_polling(self):
        for p in sorted(COMP.glob("*.qml")):
            self.assertNotRegex(code(p), r"hyprctl|cursorpos|setInterval",
                                p.name)

    def test_creature_ships_shader_and_fallback(self):
        src = code(COMP / "Creature.qml")
        m = re.search(r'resolvedUrl\("\.\./shaders/([\w.]+)"\)', src)
        self.assertIsNotNone(m)
        self.assertTrue((PLUGIN / "shaders" / m.group(1)).is_file())
        self.assertIn("GraphicsInfo.Software", src)
        self.assertIn("visible: !root.shaderOk", src)

    def test_buddy_label_pill_text_meets_contrast_in_every_theme(self):
        import json
        import sys
        sys.path.insert(0, str(ROOT))
        from wisp import theme
        fixtures = sorted((ROOT / "tests" / "fixtures" / "themes").glob(
            "*/expected.json"))
        self.assertTrue(fixtures)
        for f in fixtures:
            t = json.loads(f.read_text())["tokens"]
            self.assertGreaterEqual(
                theme.contrast(t["ink"], t["raised"]), 4.5, f.parent.name)

    def test_window_free_libs_have_no_colors(self):
        for name in ("creature", "cursor", "companion", "buddy"):
            src = code(PLUGIN / "lib" / f"{name}.js")
            self.assertIsNone(HEX.search(src), name)
            self.assertIn(".pragma library", src)


class TestServiceSurface(unittest.TestCase):
    def test_service_members_exist_on_real_and_fixture_service(self):
        real = service_members((PLUGIN / "WispService.qml").read_text())
        fix = service_members(FIXTURE_SERVICE.read_text())
        used = set()
        for p in sorted(COMP.glob("*.qml")):
            used |= used_service_members(code(p))
        self.assertTrue(used, "components read nothing from service")
        self.assertEqual(used - real, set(), "missing on WispService")
        self.assertEqual(used - fix, set(), "missing on FixtureService")

    def test_fixture_service_mirrors_view_fields(self):
        real = service_members((PLUGIN / "WispService.qml").read_text())
        fix = service_members(FIXTURE_SERVICE.read_text())
        mirrored = {"status", "transcript", "answer", "result", "choices",
                    "promptId", "points", "drawings", "steps", "actions", "suggestion",
                    "goal",
                    "level", "tasks", "error", "errorCode", "health",
                    "offline", "stale", "tokens", "motionMode", "fontFamily",
                    "statusWord", "statusTone", "resultView", "notice",
                    "busy", "ui", "pickLabel", "errorMessage", "errorHint", "spend"}
        self.assertEqual(mirrored - real, set())
        self.assertEqual(mirrored - fix, set())


class TestPanelW22(unittest.TestCase):
    """W22, one-surface U2: Panel is four tabs (Quick last), no timers, no
    literal copy; the Quick tab writes only through the service (wispd
    config set); "Open settings" starts the settings window detached."""

    PANEL = PLUGIN / "Panel.qml"
    BODY = COMP / "PanelBody.qml"

    def test_four_tabs(self):
        # four tabs with `[dev] panel` off, five (Dev last) with it on
        src = code(self.PANEL)
        self.assertIn('["now", "agents", "memory", "quick"]', src)
        self.assertIn('baseTabs.concat(["devtab"])', src)
        self.assertIn("service.devTab", src)

    def test_no_timer_or_polling(self):
        src = code(self.PANEL)
        self.assertNotRegex(src, r"\bTimer\s*\{")
        self.assertNotRegex(src, r"setInterval|repeat:\s*true")

    def test_panel_reads_state_only_through_the_service(self):
        src = code(self.PANEL)
        self.assertNotIn("state.json", src)
        self.assertNotIn("hostWidget.status", src)
        self.assertIn("hostWidget.service", src)

    def test_settings_write_through_service_config_set(self):
        quick = code(COMP / "QuickTab.qml")
        self.assertIn("service.configSet", quick)
        svc = code(PLUGIN / "WispService.qml")
        self.assertIn("Settings.setCommand", svc)
        self.assertNotRegex(quick, r"config\.toml|\"config\", \"set\"")

    def test_open_settings_is_detached_not_run_action(self):
        src = code(self.PANEL)
        self.assertIn('var argv = [service.wispd, "settings"]', src)
        self.assertIn('argv = argv.concat(["--category", category])', src)
        self.assertIn("Quickshell.execDetached(argv)", src)
        self.assertNotIn("runAction", src)
        self.assertIn("onOpenSettings: (category) => wisp.openSettings(category)", src)
        # the Quick tab's health summary opens the Health page (U3)
        body = code(COMP / "PanelBody.qml")
        self.assertIn('onOpenHealth: root.openSettings("health")', body)

    def test_settings_tab_plumbing_is_gone(self):
        # connectors and the cua/spend reads live in the settings window
        src = code(self.PANEL)
        for gone in ("connListProc", "connRunProc", "loadSettings",
                     "connectors"):
            self.assertNotIn(gone, src)
        self.assertFalse((COMP / "SettingsTab.qml").exists())

    def test_catcher_keeps_focus_and_forwards_keys_to_the_page(self):
        # the page must not take focus from PanelKeyCatcher (a sibling of
        # the body), or Escape and Tab stop reaching it
        src = code(self.PANEL)
        self.assertIn("Keys.forwardTo: content.item ? [content.item.page] : []", src)
        self.assertNotIn("forceActiveFocus", src)
        self.assertNotIn("focusPage", src)
        self.assertNotIn("forceActiveFocus", code(self.BODY))

    def test_body_holds_tabs_in_a_scrolling_page(self):
        src = code(self.BODY)
        self.assertIn("ScrollPage", src)
        self.assertNotIn("StackLayout", src)
        self.assertIn("onTabChanged: page.scrollTo(0)", src)

    def test_settings_keys_exist_in_default_config(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from wisp import config
        import re as _re
        js = (PLUGIN / "lib" / "settings_schema.js").read_text()
        keys = _re.findall(r'"key": "([a-z_]+\.[a-z_]+)"', js)
        self.assertGreaterEqual(len(keys), 8)
        for k in keys:
            sec, _, name = k.partition(".")
            self.assertRegex(config.DEFAULT_CONFIG,
                             r"(?m)^(?:# )?%s\s*=" % _re.escape(name), k)


class TestPureLibs(unittest.TestCase):
    """metrics.js and steps.js run under node (skipped without it)."""

    def setUp(self):
        import sys
        sys.path.insert(0, str(ROOT / "tests"))
        import jsnode
        if not jsnode.NODE:
            self.skipTest("node not installed")
        self.call = jsnode.call

    def test_step_rows(self):
        rows = self.call(
            "Steps.rows(['focus Settings -> ok', 'click rename -> ERROR x',"
            " 'run_shell rm -> BLOCKED (risk=0.9)', 'verify toggle'], true)",
            Steps="steps")
        self.assertEqual([r["state"] for r in rows],
                         ["done", "failed", "confirm", "running"])
        self.assertEqual(rows[0]["text"], "focus Settings")
        self.assertEqual(rows[0]["raw"], "focus Settings -> ok")

    def test_step_rows_idle_last_step_is_done(self):
        rows = self.call("Steps.rows(['verify toggle'], false)",
                         Steps="steps")
        self.assertEqual(rows[0]["state"], "done")

    def test_step_arrow_glyph_is_split(self):
        rows = self.call("Steps.rows(['click ok \\u2192 ERROR x'], false)",
                         Steps="steps")
        self.assertEqual(rows[0]["text"], "click ok")
        self.assertEqual(rows[0]["state"], "failed")

    def test_step_rows_tolerate_junk(self):
        self.assertEqual(self.call("Steps.rows(null, true)", Steps="steps"),
                         [])
        r = self.call("Steps.rows([null, 5], false)", Steps="steps")
        self.assertEqual(len(r), 2)

    def test_action_rows_map_the_lifecycle(self):
        # stream statuses -> row states; live daemon keeps open states
        rows = self.call(
            "Steps.actionRows(["
            " {label:'route', status:'done', target:'act'},"
            " {label:'click', status:'in_flight'},"
            " {label:'run close?', status:'awaiting'},"
            " {label:'type', status:'failed', reason:'ERROR x'},"
            " {label:'launch', status:'cancelled', reason:'denied'},"
            " {label:'click', status:'queued'}], 'acting')",
            Steps="steps")
        self.assertEqual([r["state"] for r in rows],
                         ["done", "running", "confirm", "failed",
                          "cancelled", "pending"])
        self.assertEqual(rows[0]["text"], "route act")
        self.assertEqual(rows[4]["raw"], "launch -> denied")
        self.assertEqual(rows[1]["text"], "click")

    def test_action_rows_stale_open_states_read_cancelled(self):
        # the turn ended but an entry never resolved — show it stopped,
        # not forever-running/queued
        rows = self.call(
            "Steps.actionRows([{label:'click', status:'in_flight'},"
            " {label:'click', status:'queued'},"
            " {label:'run?', status:'awaiting'},"
            " {label:'ok', status:'done'}], 'done')", Steps="steps")
        self.assertEqual([r["state"] for r in rows],
                         ["cancelled", "cancelled", "cancelled", "done"])
        # and an awaiting row for a prompt that isn't the live one is
        # stale even while another prompt waits
        rows = self.call(
            "Steps.actionRows(["
            " {label:'old?', status:'awaiting', promptId:'p6'},"
            " {label:'live?', status:'awaiting', promptId:'p7'}],"
            " 'awaiting_choice', 'p7')", Steps="steps")
        self.assertEqual([r["state"] for r in rows],
                         ["cancelled", "confirm"])

    def test_action_rows_tail_and_junk(self):
        # the tab shows the last 8 of the 50-entry stream
        entries = ", ".join(f"{{label:'a{i}',status:'done'}}"
                            for i in range(1, 11))
        rows = self.call(f"Steps.actionRows([{entries}], 'acting')",
                         Steps="steps")
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0]["text"], "a3")
        self.assertEqual(self.call("Steps.actionRows(null, 'acting')",
                                   Steps="steps"), [])
        r = self.call("Steps.actionRows([null, 5, {label:'x'}], 'idle')",
                      Steps="steps")
        self.assertEqual(len(r), 3)

    def test_every_status_has_a_mark_and_token(self):
        statuses = ["idle", "listening", "transcribing", "deciding",
                    "awaiting_choice", "acting", "speaking", "suggestion",
                    "done", "error", "offline"]
        icons = self.call(f"{statuses}.map(M.markIcon)", M="metrics")
        self.assertTrue(all(i.startswith("bar-") for i in icons))
        for i in icons:
            self.assertIn(f"{i}", (ROOT / "shell-plugin/lib/icons.js")
                          .read_text())
        toks = self.call(f"{statuses}.map(M.markToken)", M="metrics")
        self.assertTrue(all(t for t in toks))
        self.assertEqual(self.call("M.markIcon('nope')", M="metrics"),
                         "bar-offline")

    def test_elapsed(self):
        self.assertEqual(self.call("[0, 47, 83, 301, -4, 'x'].map(M.elapsed)",
                                   M="metrics"),
                         ["0s", "47s", "1m 23s", "5m 01s", "0s", "0s"])

    def test_energy_is_bounded(self):
        self.assertAlmostEqual(
            self.call("M.energy('listening', 9)", M="metrics"), 0.9)
        self.assertEqual(self.call("M.energy('nope', 0)", M="metrics"),
                         0.25)

    def test_pill_radius_square_theme(self):
        self.assertEqual(self.call("M.pillRadius(30, 0)", M="metrics"), 0)
        self.assertEqual(self.call("M.pillRadius(30, 8)", M="metrics"), 15)

    def test_type_scale_meets_the_readability_minimums(self):
        """R12: body at least 14, every other step at least 12."""
        fonts = self.call("M.scale.font", M="metrics")
        mins = self.call("M.scale.minimum", M="metrics")
        self.assertEqual(mins["body"], 14)
        self.assertEqual(mins["secondary"], 12)
        for name, px in fonts.items():
            self.assertGreaterEqual(px, mins["secondary"], name)
        for name in ("body", "answer", "title", "heading"):
            self.assertGreaterEqual(fonts[name], mins["body"], name)
        # resolved at every supported text scale, no step falls under 12
        for ts in (0.5, 1, 1.25, 2, 9, "x"):
            for name in fonts:
                px = self.call(f"M.fontSize({name!r}, {ts!r})", M="metrics")
                self.assertGreaterEqual(px, 12, (name, ts))

    def test_space_scale_is_a_four_pixel_rhythm(self):
        space = self.call("M.scale.space", M="metrics")
        self.assertEqual(sorted(space.values()),
                         [4, 8, 12, 16, 24, 32, 48])

    def test_text_scale_grows_text_not_the_hit_target(self):
        self.assertEqual(self.call("M.fontSize('body', 1.25)", M="metrics"),
                         18)
        self.assertEqual(self.call("M.controlHeight(false)", M="metrics"), 32)
        self.assertEqual(self.call("M.controlHeight(true)", M="metrics"), 28)

    def test_chip_class_controls_keep_their_minimum_height(self):
        """R13: a control is never under 28 (overlay, bar) or 32 (window)."""
        mins = self.call("M.scale.minimum", M="metrics")
        self.assertGreaterEqual(self.call("M.size.control", M="metrics"),
                                mins["control"])
        self.assertGreaterEqual(
            self.call("M.scale.control.window", M="metrics"),
            mins["windowControl"])
        for name in ("Chip", "StopControl"):
            src = code(COMP / f"{name}.qml")
            # the hit target, or M.fitControl: the hit target as the floor
            # when a large text scale grows the control to hold its words
            self.assertRegex(
                src, r"(?m)implicitHeight:\s*(M\.size\.control\s*$"
                     r"|M\.fitControl\()", name)
            for m in re.finditer(r"(?<!implicit)[hH]eight:\s*(\d+)\s*$",
                                 src, re.M):
                self.assertGreaterEqual(int(m.group(1)), mins["control"],
                                        name)


class TestTeachOverlayRules(unittest.TestCase):
    """U10: the step marks and chip are click-through, never focus, no emoji."""

    FILES = [COMP / "TeachChip.qml", PLUGIN / "lib" / "teach.js",
             COMP / "DrawLayer.qml"]

    def test_no_input_or_focus_handlers(self):
        src = code(COMP / "TeachChip.qml")
        for rx in (r"\bMouseArea\b", r"\bTapHandler\b", r"\bHoverHandler\b",
                   r"\bPointHandler\b", r"\bKeys\.", r"\bFocusScope\b",
                   r"focus:\s*true", r"activeFocusOnTab:\s*true",
                   r"forceActiveFocus"):
            self.assertIsNone(re.search(rx, src), rx)

    def test_no_emoji(self):
        emoji = re.compile("[\u2190-\u21ff\u2600-\u27bf\U0001f000-\U0001faff]")
        for p in self.FILES:
            self.assertIsNone(emoji.search(p.read_text()), p.name)

    def test_copy_comes_from_the_copy_table(self):
        from wisp import copy as wcopy
        for key in ("ui.teach.say_continue", "ui.teach.of"):
            self.assertIn(key, wcopy.STRINGS)
        self.assertNotIn("say continue", code(COMP / "TeachChip.qml"))


class TestPillTable(unittest.TestCase):
    def test_every_state_fixture_is_in_the_pill_table(self):
        src = (ROOT / "tests/qml/lib/tst_pill.qml").read_text()
        listed = set(re.findall(r'\["(\w+)", "[^"]+", "\w+"\]', src))
        fixtures = {p.stem for p in
                    (ROOT / "tests/fixtures/states").glob("*.json")}
        self.assertEqual(fixtures - listed, set(),
                         "add the fixture to tst_pill.qml table()")
        self.assertEqual(listed - fixtures, set())


QMLLINT = shutil.which("qmllint") or (
    "/usr/lib/qt6/bin/qmllint"
    if os.path.exists("/usr/lib/qt6/bin/qmllint") else None)


@unittest.skipUnless(QMLLINT, "qmllint not installed")
class TestQmllint(unittest.TestCase):
    def test_components_lint_without_errors(self):
        # Components import only QtQuick and sibling files, so no qs shims
        # are needed. (WispService.qml, which does, is linted with the
        # Commons shim in test_wisp_service.py.)
        files = sorted(str(p) for p in COMP.glob("*.qml"))
        self.assertTrue(files)
        for f in files:
            p = subprocess.run([QMLLINT, f], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, f"{f}\n{p.stdout}{p.stderr}")
            self.assertNotRegex(p.stdout + p.stderr, r"(?m)^Error", f)


if __name__ == "__main__":
    unittest.main()
