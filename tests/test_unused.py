#!/usr/bin/env python3
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import copy as wcopy              

ICON_SRC = ROOT / "assets" / "icons" / "src"
LIB = ROOT / "shell-plugin" / "lib"
CODE = (".py", ".qml", ".js", ".mjs")
PROD_DIRS = ("apps/wisp-gui", "shell-plugin", "shells", "wisp", "wispd", "scripts")
                                                                        
                        
DEFINITIONS = {ROOT / "wisp" / "copy.py", LIB / "copy.js", LIB / "icons.js"}

                                                                         
PREFIXES = (
    "ui.agent.",                                   
    "ui.manage.audit.",                     
    "ui.empty.",                                 
    "ui.page.",                                         
    "ui.onboard.step.",              
    "ui.onboard.state.",                
    "ui.cua.",                         
    "ui.home.",                            
    "ui.tab.",                             
    "ui.settings.",                       
    "ui.rate.",                           
    "set.cat.",                            
    "set.group.",                          
)


def _files(dirs, suffixes=CODE):
    out = []
    for d in dirs:
        out += [p for p in (ROOT / d).rglob("*") if p.suffix in suffixes
                and p.is_file() and "node_modules" not in p.parts]
    return out


def _read(paths):
    return {p: p.read_text(errors="ignore") for p in paths
            if p not in DEFINITIONS}


PROD = _read(_files(PROD_DIRS))
                                             
SURFACES = {p: t for p, t in PROD.items()
            if p.is_relative_to(ROOT / "shell-plugin") or p.is_relative_to(ROOT / "shells")}
                                                                        
                             
TESTS = _read([p for p in _files(["tests"], CODE + (".json",))
               if "snapshots" not in p.parts and "golden" not in p.parts])


def _quoted(name, texts):
    q = (f'"{name}"', f"'{name}'")
    return any(any(x in t for x in q) for t in texts.values())


class TestUnused(unittest.TestCase):
    def test_every_icon_source_is_referenced_by_name(self):
                                                                      
                                                            
        unused = [p.stem for p in sorted(ICON_SRC.glob("*.svg"))
                  if not _quoted(p.stem, SURFACES)]
        self.assertEqual(unused, [], "icon sources nothing draws; remove "
                         "them and rerun scripts/assets/build_icons.py")

    def test_every_copy_key_is_used(self):
        unused = [k for k in wcopy.STRINGS
                  if not k.startswith(PREFIXES)
                  and not _quoted(k, PROD) and not _quoted(k, TESTS)]
        self.assertEqual(unused, [], "copy keys nothing reads; remove them "
                         "from wisp/copy.py and rerun scripts/assets/gen_copy.py")

    def test_every_prefix_family_is_still_built(self):
        for prefix in PREFIXES:
            built = re.compile(r"""["']""" + re.escape(prefix) + r"""["']\s*\+""")
            self.assertTrue(any(built.search(t) for t in PROD.values()),
                            f"nothing builds {prefix}* keys; drop it from PREFIXES")
            self.assertTrue(any(k.startswith(prefix) for k in wcopy.STRINGS), prefix)

    def test_every_lib_function_is_used(self):
        others = {**PROD, **TESTS}
        unused = []
        for lib in sorted(LIB.glob("*.js")):
            src = lib.read_text()
                                            
            code = re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", src)
            for name in re.findall(r"(?m)^function\s+(\w+)\s*\(", src):
                own = len(re.findall(r"(?<![\w$.])" + name + r"\b", code)) - 1
                                                                           
                                                                
                qualified = re.compile(r"\." + name + r"\b|[\"']" + name + r"[\"']")
                if own == 0 and not any(qualified.search(t) for p, t in others.items()
                                        if p != lib):
                    unused.append(f"{lib.name}:{name}")
        self.assertEqual(unused, [], "lib functions nothing calls")


if __name__ == "__main__":
    unittest.main()
