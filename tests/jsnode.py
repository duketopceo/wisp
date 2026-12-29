import json
import pathlib
import shutil
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIB = ROOT / "shell-plugin" / "lib"
NODE = shutil.which("node")

_DRIVER = """
const fs = require('fs'), vm = require('vm');
const libs = JSON.parse(process.argv[1]);
const expr = process.argv[2];
const ctx = {};
vm.createContext(ctx);
const path = require('path');
// `.import "x.js" as Name` (QML library syntax): load x.js beside this
// file into its own scope and expose it as Name.
function load(file) {
  let src = fs.readFileSync(file, 'utf8').replace(/^\\.pragma library/m, '');
  const scope = {};
  vm.createContext(scope);
  src = src.replace(/^\\.import\\s+"([^"]+)"\\s+as\\s+(\\w+)\\s*$/gm, (_m, rel, name) => {
    scope[name] = load(path.join(path.dirname(file), rel));
    return '';
  });
  vm.runInContext(src, scope);
  return scope;
}
for (const [name, p] of Object.entries(libs)) ctx[name] = load(p);
process.stdout.write(JSON.stringify(vm.runInContext(expr, ctx)));
"""


def call(expr: str, **libs) -> object:
    paths = {}
    for k, v in libs.items():
        p = pathlib.Path(v)
        paths[k] = str(p if p.is_absolute() else LIB / f"{p}.js")
    p = subprocess.run([NODE, "-e", _DRIVER, json.dumps(paths), expr],
                       capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        raise RuntimeError(p.stderr)
    return json.loads(p.stdout)
