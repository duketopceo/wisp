import os
import pathlib
import shutil
import subprocess

from .. import settings_schema
from .registry import CliError, command

WINDOW_TITLE = "Wisp settings"
CATEGORY_ENV = "WISP_SETTINGS_CATEGORY"
IPC_TIMEOUT_S = 3


def shell_dir() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent.parent\
        / "shells" / "settings"


def has_display(env) -> bool:
    return bool(env.get("WAYLAND_DISPLAY") or env.get("DISPLAY"))


def ipc_argv(qs: str, path, category: str) -> list:
    return [qs, "ipc", "-p", str(path), "call", "settings", "open",
            category]


def launch_argv(qs: str, path) -> list:
    return [qs, "-n", "-p", str(path)]


def launch_env(env, category: str) -> dict:
    out = dict(env)
    out.pop(CATEGORY_ENV, None)
    if category:
        out[CATEGORY_ENV] = category
    return out


def focus_lua() -> str:
    from .. import hypr
    return hypr.focus_window("title:^" + WINDOW_TITLE + "$")


def open_window(category: str = "", env=None, run=subprocess.run,
                spawn=subprocess.Popen, which=shutil.which,
                focus=None, path=None) -> dict:
    env = os.environ if env is None else env
    if not has_display(env):
        raise CliError("E_NO_DISPLAY")
    qs = which("quickshell") or which("qs")
    if not qs:
        raise CliError("E_UNHEALTHY", "quickshell is not installed.",
                       "wispd doctor")
    path = shell_dir() if path is None else path
    try:
        r = run(ipc_argv(qs, path, category), capture_output=True,
                text=True, timeout=IPC_TIMEOUT_S, env=dict(env))
        running = r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        running = False
    if not running:
        spawn(launch_argv(qs, path), env=launch_env(env, category),
              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, start_new_session=True)
    focused = _focus(focus) if running else False
    return {"action": "raised" if running else "started",
            "category": category, "focused": focused}


def _focus(focus=None) -> bool:
    if focus is None:
        from .. import hypr
        focus = hypr.eval_lua
    try:
        return focus(focus_lua()) == "ok"
    except Exception:                
        return False


def _args(p):
    p.add_argument("--category", choices=list(settings_schema.SIDEBAR),
                   default="", metavar="NAME",
                   help="page to open (default home): " + ", ".join(
                       settings_schema.SIDEBAR))


@command("settings", "Open the settings window",
         ["wispd settings", "wispd settings --category budget",
          "wispd settings --category health"],
         {"action": "str", "category": "str", "focused": "bool"},
         args=_args)
def settings(ctx, a):
    res = open_window(a.category)
    if res["action"] == "started":
        text = "Opening the settings window."
    elif res["focused"]:
        text = "The settings window is open."
    else:
        text = ("The settings window is already open on another "
                "workspace.")
    return ctx.emit(res, text)
