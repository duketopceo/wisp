import copy
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from harness import runner              

FIXTURE_DIR = runner.FIXTURE_DIR
ASK_WAV = str(FIXTURE_DIR / "ask.wav")


def load(name: str) -> dict:
    return copy.deepcopy(runner.load_fixture(name + ".json"))


def turn(transcript: str, brain: list, *, fakes: dict | None = None,
         config: dict | None = None, expect: dict | None = None,
         name: str = "scenario") -> dict:
    fx = {
        "name": name, "audio": ASK_WAV,
        "endpoints": {
            "whisper": {"transcript": transcript},
            "brain": {"responses": brain},
        },
        "expect": expect or {},
    }
    if fakes:
        fx["fakes"] = fakes
    if config:
        fx["config"] = config
    return fx


def probe_child_env(fx: dict) -> dict:
    import os
    import shutil
    import subprocess
    import tempfile
    from fakes import FakeSet
    with tempfile.TemporaryDirectory(prefix="wisp-probe-") as d:
        fs = FakeSet(fx.get("fakes", {}), d).start()
        try:
            env = runner.child_env(pathlib.Path(d), fs)
            code = ("import json,shutil,os;print(json.dumps({'PATH':"
                    "os.environ['PATH'],'which_ls':shutil.which('ls'),"
                    "'which_notify':shutil.which('notify-send'),"
                    "'which_cua':shutil.which('cua-driver')}))")
            out = subprocess.run([sys.executable, "-c", code], env=env,
                                 capture_output=True, text=True,
                                 timeout=20).stdout
            return json.loads(out)
        finally:
            fs.stop()
