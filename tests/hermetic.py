import atexit
import os
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile
import time

_MARK = "WISP_TEST_HERMETIC_ROOT"

_XDG = {
    "XDG_DATA_HOME": ".local/share",
    "XDG_STATE_HOME": ".local/state",
    "XDG_CONFIG_HOME": ".config",
    "XDG_CACHE_HOME": ".cache",
}


def real_home() -> str:
    try:
        return pwd.getpwuid(os.getuid()).pw_dir
    except (KeyError, AttributeError):
        return ""


def real_runtime_dir() -> str:
    return f"/run/user/{os.getuid()}" if hasattr(os, "getuid") else ""


def root() -> str:
    return os.environ.get(_MARK, "")


def notify_log() -> str:
    return os.path.join(root(), "notify.log") if root() else ""


def install() -> str:
    if os.environ.get(_MARK):
        return os.environ[_MARK]
                                                                        
    base = "/tmp" if os.path.isdir("/tmp") else None
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="wt-", dir=base))
    os.chmod(tmp, 0o700)
    atexit.register(shutil.rmtree, tmp, True)

    for k in ("HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY", "DISPLAY"):
        os.environ.pop(k, None)

                                                                          
    home = os.path.join(tmp, "u")
    os.makedirs(home)
    os.environ["HOME"] = home
    for var, rel in _XDG.items():
        d = os.path.join(home, rel)
        os.makedirs(d, exist_ok=True)
        os.environ[var] = d
    rt = os.path.join(tmp, "run")
    os.makedirs(rt, mode=0o700)
    os.chmod(rt, 0o700)                                
    os.environ["XDG_RUNTIME_DIR"] = rt

                                                                            
    os.environ["WISP_SKIP_SDK_VENV"] = "1"

                                                                      
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + os.path.join(
        tmp, "no-such-bus")

                                                       
    if os.name == "posix":
        bindir = os.path.join(tmp, "bin")
        os.makedirs(bindir)
        stub = os.path.join(bindir, "notify-send")
        with open(stub, "w") as f:
            f.write('#!/bin/sh\nprintf "%s\\n" "$*" >> '
                    f'"{os.path.join(tmp, "notify.log")}"\n')
        os.chmod(stub, os.stat(stub).st_mode | stat.S_IXUSR)
        os.environ["PATH"] = bindir + os.pathsep + os.environ.get("PATH", "")

    os.environ[_MARK] = tmp
    _start_policy_core(rt)
    return tmp


def _start_policy_core(rt: str) -> None:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = (
        os.path.join(root, "rs", "target", "debug", "wispd"),
        os.path.join(root, "rs", "target", "release", "wispd"),
    )
    binary = next((p for p in candidates if os.path.isfile(p)
                   and os.access(p, os.X_OK)), None)
    if binary is None:
        return
    env = os.environ.copy()
    if sys.platform == "darwin":
        env["TMPDIR"] = rt
    proc = subprocess.Popen([binary, "daemon"], env=env,
                            stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)

    def stop() -> None:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    atexit.register(stop)
    sock = os.path.join(rt, "wisp", "wispd.sock")
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and proc.poll() is None:
        if os.path.exists(sock):
            return
        time.sleep(0.05)


install()
