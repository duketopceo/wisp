#!/usr/bin/env python3
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import act_guards, learn, skills

SEED = pathlib.Path(__file__).resolve().parent.parent / "wisp" / \
    "skills_seed" / "apps"
ROUTES = {
    "open_path": {"key": "ctrl+l", "text": "open path: `ctrl+l`, type."},
    "go_up": {"key": "alt+up", "text": "go up: `alt+Up`."},
    "new_folder": {"key": "ctrl+shift+n", "text": "new folder: `ctrl+shift+n`."},
    "rename": {"key": "f2", "text": "rename: `F2`."},
}


class Win:
    def __init__(self, title="Home", text="", cls="org.gnome.Nautilus"):
        self.title, self.text, self.cls = title, text, cls

    def window(self):
        return {"class": self.cls, "title": self.title}

    def read(self):
        return self.text


class Routes(unittest.TestCase):
    def test_seeded_file_managers_carry_routes(self):
        for app in ("nautilus", "thunar", "dolphin"):
            r = act_guards.parse_routes((SEED / app / "SKILL.md").read_text())
            self.assertEqual(
                {k: v["key"] for k, v in r.items()},
                {"open_path": "ctrl+l", "go_up": "alt+up",
                 "new_folder": "ctrl+shift+n", "rename": "f2"}, app)

    def test_routes_resolve_by_window_class_and_stay_in_prompt_budget(self):
        r = act_guards.routes_for_window("org.gnome.nautilus")
        self.assertIn("new_folder", r)
        info = skills.match_app_skill_info("org.gnome.nautilus")
        self.assertIn("Keyboard routes", info["body"])
        self.assertEqual(act_guards.routes_for_window("firefox"), {})

    def test_intents(self):
        i = act_guards.intent_of
        self.assertEqual(i("create a new folder called archive"), "new_folder")
        self.assertEqual(i("go up one level"), "go_up")
        self.assertEqual(i("rename draft.txt to final.txt"), "rename")
        self.assertEqual(i("open /srv/data/photos"), "open_path")
        self.assertEqual(i("open the Videos folder"), "")


class KeyboardRoutes(unittest.TestCase):
    def test_non_file_manager_window_is_untouched(self):
        win = Win(cls="firefox")
        with mock.patch.object(act_guards, "routes_for_window",
                               return_value={}):
            g = act_guards.RunGuards("go up one level", window=win.window,
                                     text=win.read)
            self.assertIsNone(g.pre_dispatch("click", "x"))

    def test_open_path_done_with_the_wrong_title_is_not_confirmed(self):
        g = act_guards.RunGuards("open /srv/data/photos", window=lambda: {
            "class": "x", "title": "Home"}, text=lambda: "", routes=ROUTES)
        g.pre_dispatch("key", "ctrl+l")
        self.assertIn("'photos'", g.unverified_done())

    def test_go_up_unchanged_title_is_unverified(self):
        g = act_guards.RunGuards("go up one level", window=lambda: {
            "class": "x", "title": "Home"}, text=lambda: "", routes=ROUTES)
        g.pre_dispatch("key", "Alt+Up")
        self.assertIn("did not change", g.unverified_done())


class PathGuard(unittest.TestCase):
    def guard(self, task="open my projects", text="", **kw):
        return act_guards.RunGuards(task, window=lambda: {}, text=lambda: text,
                                    routes={}, **kw)

    def test_rejection_reads_as_guessed_input_in_the_category_report(self):
        steps = [{"tool": "type_text", "arg": "/home/zz/Projects",
                  "result": self.guard().invented_path("/home/zz/Projects")}]
        self.assertEqual(learn.categorize("ACTED (1 steps): x", steps=steps),
                         "guessed input")

    def test_existing_path_is_allowed(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(self.guard().invented_path(td))
        self.assertIsNone(self.guard().invented_path("~"))

    def test_path_in_the_task_is_allowed(self):
        g = self.guard(task="open /srv/not-yet/photos please")
        self.assertIsNone(g.invented_path("/srv/not-yet/photos"))

    def test_path_in_window_text_is_allowed(self):
        g = self.guard(text="cwd: /srv/shown/on/screen\n$")
        self.assertIsNone(g.invented_path("/srv/shown/on/screen"))
        self.assertIsNotNone(g.invented_path("/srv/other/place"))

    def test_path_from_an_earlier_tool_result_is_allowed(self):
        steps = [{"tool": "shell", "arg": "pwd",
                  "result": "OUT /srv/from/pwd"}]
        self.assertIsNone(self.guard().invented_path("/srv/from/pwd", steps))

    def test_commands_and_relative_names_are_not_path_checked(self):
        g = self.guard()
        self.assertIsNone(g.invented_path("mkdir -p /srv/new/dir"))
        self.assertIsNone(g.invented_path("Videos"))
        self.assertIsNone(g.invented_path("hello world"))


if __name__ == "__main__":
    unittest.main()
