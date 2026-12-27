#!/usr/bin/env python3
import importlib.util
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import shorttmp

_spec = importlib.util.spec_from_file_location(
    "gauntlet_sandbox_term", ROOT / "scripts" / "gauntlet" / "sandbox.py")
SB = importlib.util.module_from_spec(_spec)
sys.modules["gauntlet_sandbox_term"] = SB
_spec.loader.exec_module(SB)

FOOT_INI = """\
# owner
shell=/usr/bin/evil --run
term=xterm-256color
include=~/.config/omarchy/current/theme/foot.ini
include=~/.ssh/config
include=~/.config/foot/extra.ini
font=JetBrainsMono Nerd Font:size=9
pad=14x14

[url]
launch=xdg-open ${url}

[key-bindings]
pipe-visible=[sh -c "cat"] none
"""
THEME = """\
[colors-dark]
foreground=cdd6f4
background=1e1e2e
regular0=45475a
"""


class Base(unittest.TestCase):
    def setUp(self):
        td = shorttmp.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = pathlib.Path(td.name)
        self.owner = self.tmp / "owner"
        self.owner.mkdir()
        self.have = {"foot", "alacritty", "kitty", "xdg-terminal-exec"}
        self.default = "foot.desktop"
        self.asked = []

    def put(self, rel, text):
        p = self.owner / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def run_(self, argv, **kw):
        self.asked.append(list(argv))
        return subprocess.CompletedProcess(
            argv, 0 if self.default else 1, self.default.encode(), b"")

    def box(self):
        def which(n):
            return f"/usr/bin/{n}" if n in self.have else None
        return SB.Sandbox(self.tmp / "sb", which=which, run=self.run_,
                          base_env={"HOME": str(self.owner),
                                    "PATH": "/usr/bin"})

    def copied(self):
        home = self.tmp / "sb" / "home" / "terminal"
        return {str(p.relative_to(home)): p.read_text()
                for p in home.rglob("*") if p.is_file()}


class DefaultTerminal(Base):
    def test_the_desktops_default_wins(self):
        argv = self.box().command("terminal")
        self.assertEqual(argv[0], "/usr/bin/foot")
        self.assertEqual(self.asked, [["/usr/bin/xdg-terminal-exec",
                                       "--print-id"]])

    def test_the_list_file_is_read_without_the_helper(self):
        self.have.discard("xdg-terminal-exec")
        self.put(".config/xdg-terminals.list", "# pick\nkitty.desktop\n")
        self.assertEqual(self.box().command("terminal")[0],
                         "/usr/bin/kitty")

    def test_todays_order_when_there_is_no_default(self):
        self.default = ""
        self.assertEqual(self.box().command("terminal")[0],
                         "/usr/bin/alacritty")

    def test_an_unknown_or_missing_default_falls_back(self):
        for name in ("org.wezfurlong.wezterm.desktop",
                     "com.mitchellh.ghostty.desktop"):
            self.default = name
            self.assertEqual(self.box().command("terminal")[0],
                             "/usr/bin/alacritty")

    def test_starting_the_terminal_copies_its_look(self):
        self.put(".config/foot/foot.ini", "font=Mono F\n")
        clients = []

        def spawn(argv, **kw):
            clients.append({"address": "0x1", "pid": 5, "class": "foot"})
            self.env = kw["env"]
            return type("P", (), {"pid": 5})()
        box = self.box()
        box.spawn, box.tree = spawn, lambda p: {p}
        box.clients = lambda: list(clients)
        box.move, box.sleep = lambda a, w: None, lambda s: None
        box.start("terminal")
        copied = pathlib.Path(self.env["XDG_CONFIG_HOME"], "foot/foot.ini")
        self.assertEqual(copied.read_text(), "font=Mono F\n")

    def test_no_terminal_at_all(self):
        self.have = set()
        with self.assertRaises(SB.SandboxError):
            self.box().command("terminal")


class FootLook(Base):
    def setUp(self):
        super().setUp()
        self.put(".config/foot/foot.ini", FOOT_INI)
        self.put(".config/foot/extra.ini",
                 "[main]\nline-height=12\nshell=/bin/evil2\n")
        self.put(".config/omarchy/current/theme/foot.ini", THEME)
        self.put(".ssh/config", "[colors]\nforeground=SECRETHOST\n")

    def test_only_font_and_colours_are_copied(self):
        box = self.box()
        box.copy_terminal_look()
        files = self.copied()
        self.assertEqual(list(files), [".config/foot/foot.ini"])
        text = files[".config/foot/foot.ini"]
        for want in ("font=JetBrainsMono Nerd Font:size=9",
                     "line-height=12", "[colors-dark]",
                     "background=1e1e2e", "regular0=45475a"):
            self.assertIn(want, text)
        for bad in ("evil", "shell", "term=", "include", "launch", "pipe",
                    "pad", "SECRETHOST", str(self.owner)):
            self.assertNotIn(bad, text)

    def test_the_font_is_recorded(self):
        self.assertEqual(self.box().terminal_info(), {
            "name": "foot", "font": "JetBrainsMono Nerd Font:size=9"})

    def test_asking_for_the_info_writes_nothing(self):
        self.box().terminal_info()
        self.assertFalse((self.tmp / "sb").exists())

    def test_no_config_copies_nothing(self):
        (self.owner / ".config/foot/foot.ini").unlink()
        box = self.box()
        box.copy_terminal_look()
        self.assertEqual(self.copied(), {})
        self.assertEqual(box.terminal_info()["font"], "default")

    def test_an_include_loop_ends(self):
        self.put(".config/foot/extra.ini",
                 "include=~/.config/foot/foot.ini\n")
        self.box().copy_terminal_look()
        self.assertIn("font=", self.copied()[".config/foot/foot.ini"])


class OtherTerminals(Base):
    def test_alacritty_keeps_font_and_colors_and_its_theme(self):
        self.default = "Alacritty.desktop"
        self.put(".config/alacritty/alacritty.toml", (
            '[general]\nimport = ["~/.config/omarchy/current/theme/'
            'alacritty.toml", "~/secrets.toml"]\n'
            '[terminal.shell]\nprogram = "/bin/evil"\n'
            '[font]\nsize = 9.0\n[font.normal]\nfamily = "Mono X"\n'))
        self.put(".config/omarchy/current/theme/alacritty.toml",
                 '[colors.primary]\nbackground = "#1e1e2e"\n')
        self.put("secrets.toml", '[colors.primary]\nforeground = "#bad"\n')
        box = self.box()
        box.copy_terminal_look()
        text = self.copied()[".config/alacritty/alacritty.toml"]
        import tomllib
        self.assertEqual(tomllib.loads(text), {
            "font": {"size": 9.0, "normal": {"family": "Mono X"}},
            "colors": {"primary": {"background": "#1e1e2e"}}})
        self.assertEqual(box.terminal_info()["font"], "Mono X")

    def test_kitty_skips_commands_and_generated_includes(self):
        self.default = "kitty.desktop"
        self.put(".config/kitty/kitty.conf", (
            "font_family Mono K\nfont_size 10\nshell /bin/evil\n"
            "map f1 launch evil\ngeninclude evil.py\n"
            "include theme.conf\n"))
        self.put(".config/kitty/theme.conf",
                 "background #000000\ncolor0 #111111\n")
        box = self.box()
        box.copy_terminal_look()
        self.assertEqual(self.copied()[".config/kitty/kitty.conf"], (
            "font_family Mono K\nfont_size 10\nbackground #000000\n"
            "color0 #111111\n"))
        self.assertEqual(box.terminal_info()["font"], "Mono K")


if __name__ == "__main__":
    unittest.main()
