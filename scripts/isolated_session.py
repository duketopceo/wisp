#!/usr/bin/env python3
import argparse
import contextlib
import json
import os
import re
import pathlib
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

CONFIG_LUA = HERE / "isolated_session" / "hyprland.lua"
EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2
EXIT_OWNER_CHANGED = 4
                                                                     
                                                                         
OUTPUTS = (
    {"width": 3456, "height": 2160, "scale": 2, "x": 0, "y": 0},
    {"width": 3440, "height": 1440, "scale": 1, "x": 1728, "y": 0},
)
REFRESH_HZ = 60
START_TIMEOUT_S = 30.0
                                                                        
                                                                  
RUNTIME_ROOT = "/tmp"
RUNTIME_PREFIX = "wi-"
MODE_NESTED, MODE_HEADLESS = "nested", "headless"
                                                               
INSTANCE_DISPLAY = "wayland-1"
                                                                           
QUIET_WORKSPACES = (3, 4)
TOKEN_ENV = "HL_EXEC_RULE_TOKEN"
TOKEN_TIMEOUT_S = 5.0
WINDOW_TIMEOUT_S = 15.0
CANARY_TRIES = 3
STILL_S = 0.4
STILL_TIMEOUT_S = 20.0
MONITOR_SETTLE_S = 10.0
A11Y_STATUS = ("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Status",
               "IsEnabled")
OWNER_A11Y = ("org.gnome.desktop.interface", "toolkit-accessibility")
PRIVATE_SETTINGS = {"GSETTINGS_BACKEND": "memory"}
                                                              
AQ_LIB_GLOBS = ("/usr/lib/libaquamarine.so*", "/usr/lib64/libaquamarine.so*",
                "/usr/lib/*/libaquamarine.so*")
                                             
BROWSER_SAFE_FLAGS = ("--password-store=basic",)
SOAK_S = 1800
SOAK_POLL_S = 30.0
ENV_KEYS = ("HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY",
            "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
            "WISP_ISOLATED_SESSION", "WISP_ISOLATED_STATE",
            "WISP_ISOLATED_OUTPUTS", "WISP_LIVE_SIGNATURE")
                                                                        
READY_SETTLE_S = 0.3

                                                                    
MARKER_HTML = (
    "<title>canary-wait</title>"
    "<body style='margin:0'>"
    "<input id=i autofocus style='position:fixed;top:0;left:0;"
    "width:100%;height:8%' oninput=\"document.title='typed-'+this.value\">"
    "<button style='position:fixed;top:8%;left:0;width:100%;height:92%' "
    "onclick=\"window.n=(window.n||0)+1;"
    "document.title='canary-hit'+window.n\">x</button>")
LIVE_SERVICE = "wispd.service"


class SessionError(RuntimeError):


    pass


def default_state_dir(environ=None) -> pathlib.Path:
    e = os.environ if environ is None else environ
    base = e.get("XDG_STATE_HOME") or str(pathlib.Path.home() / ".local"
                                          / "state")
    return pathlib.Path(base) / "wisp-isolated"


def write_env_file(path, env: dict) -> None:
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{k}={shlex.quote(str(env[k]))}"
             for k in ENV_KEYS if k in env]
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, p)


def load_env_file(path) -> dict:
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8")
    except OSError:
        raise SessionError(f"no isolated session env file at {path}; run "
                           "scripts/isolated_session.py start") from None
    env = {}
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep and k in ENV_KEYS:
            parts = shlex.split(v)
            env[k] = parts[0] if parts else ""
    for k in ("HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY",
              "XDG_RUNTIME_DIR"):
        if not env.get(k):
            raise SessionError(f"{path} is missing {k}; run "
                               "scripts/isolated_session.py start")
    return env


def env_file_path(arg=None, environ=None) -> pathlib.Path:
    e = os.environ if environ is None else environ
    if arg:
        return pathlib.Path(arg)
    if e.get("WISP_ISOLATED_ENV"):
        return pathlib.Path(e["WISP_ISOLATED_ENV"])
    return default_state_dir(e) / "isolated.env"


def check_target(state: dict, environ=None) -> None:
    e = os.environ if environ is None else environ
    live = state.get("WISP_LIVE_SIGNATURE") or e.get(
        "HYPRLAND_INSTANCE_SIGNATURE", "")
    if not live:
        raise SessionError("the live session's signature is unknown, so "
                           "the target cannot be proven different")
    if state["HYPRLAND_INSTANCE_SIGNATURE"] == live:
        raise SessionError("the isolated session's signature equals the "
                           "live one; refusing")


def overrides(state: dict) -> dict:
    out = {**PRIVATE_SETTINGS,
           "WISP_ISOLATED_SESSION": "1",
           "XDG_RUNTIME_DIR": state["XDG_RUNTIME_DIR"],
           "WAYLAND_DISPLAY": state["WAYLAND_DISPLAY"],
           "HYPRLAND_INSTANCE_SIGNATURE":
               state["HYPRLAND_INSTANCE_SIGNATURE"]}
    if state.get("DBUS_SESSION_BUS_ADDRESS"):
        out["DBUS_SESSION_BUS_ADDRESS"] = state["DBUS_SESSION_BUS_ADDRESS"]
    return out


def apply_overrides(env: dict, state: dict) -> dict:
    env.pop("DISPLAY", None)
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    env.update(overrides(state))
    return env


@contextlib.contextmanager
def applied_env(state: dict):
    saved = dict(os.environ)
    try:
        apply_overrides(os.environ, state)
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def launch_env(environ: dict, runtime_dir, mode=MODE_NESTED) -> dict:
    env = dict(environ)
    for k in ("DISPLAY", "WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE",
              "HYPRLAND_CMD", "DBUS_SESSION_BUS_ADDRESS", "WAYLAND_SOCKET",
              "XDG_SESSION_ID", "NOTIFY_SOCKET", "AQ_BACKENDS", TOKEN_ENV):
        env.pop(k, None)
    env.update({**PRIVATE_SETTINGS,
                "XDG_RUNTIME_DIR": str(runtime_dir),
                "HYPRLAND_NO_SD_VARS": "1",
                "HYPRLAND_NO_SD_NOTIFY": "1",
                "HYPRLAND_NO_CRASHREPORTER": "1",
                "XDG_SESSION_TYPE": "wayland"})
    if mode == MODE_HEADLESS:
        env["AQ_BACKENDS"] = "headless"
    else:
        env["WAYLAND_DISPLAY"] = INSTANCE_DISPLAY
    return env


DBUS_CONF = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <keep_umask/>
  <listen>unix:path={sock}</listen>
  <auth>EXTERNAL</auth>{servicedirs}
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


A11Y_LAUNCHERS = ("/usr/lib/at-spi-bus-launcher",
                  "/usr/libexec/at-spi-bus-launcher",
                  "/usr/lib/at-spi2-core/at-spi-bus-launcher")
A11Y_SERVICE = "[D-BUS Service]\nName=org.a11y.Bus\nExec={exe}\n"


def write_dbus_conf(runtime_dir) -> str:
    rd = pathlib.Path(runtime_dir)
    exe = next((p for p in A11Y_LAUNCHERS if os.path.isfile(p)), None)
    dirs = ""
    if exe:
        svc = rd / "services"
        svc.mkdir(mode=0o700, exist_ok=True)
        (svc / "org.a11y.Bus.service").write_text(
            A11Y_SERVICE.replace("{exe}", exe), encoding="utf-8")
        dirs = f"\n  <servicedir>{svc}</servicedir>"
    path = rd / "dbus.conf"
    path.write_text(DBUS_CONF.replace("{sock}", str(rd / "bus"))
                    .replace("{servicedirs}", dirs), encoding="utf-8")
    return str(path)


_SHIM = ('rd=$1; parent=$2; shift 2; '
         'printf %s "$DBUS_SESSION_BUS_ADDRESS" > "$rd/bus.addr"; '
         'printf %s "$$" > "$rd/hyprland.pid"; '
         'if [ -n "$parent" ]; then WAYLAND_DISPLAY=$parent; '
         'export WAYLAND_DISPLAY; fi; exec "$@"')


def launch_argv(runtime_dir, config=CONFIG_LUA, mode=MODE_NESTED,
                parent_socket="", dbus_conf="") -> list:
    argv = ["dbus-run-session"]
    if dbus_conf:
        argv.append(f"--config-file={dbus_conf}")
    parent = parent_socket if mode == MODE_NESTED else ""
    argv += ["--", "sh", "-c", _SHIM, "sh", str(runtime_dir), parent,
             "Hyprland", "--config", str(config)]
    return argv


def instance_env(base: dict, state: dict) -> dict:
    return apply_overrides(dict(base), state)


class Deps:

    def __init__(self, environ=None, clock=time.monotonic,
                 sleep=time.sleep):
        self.environ = dict(os.environ if environ is None else environ)
        self.clock, self.sleep = clock, sleep

               
    def spawn(self, argv, env, log_path):
        log = open(log_path, "ab")
        return subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)

    def run(self, argv, env=None, timeout=15, input=None):
        try:
            return subprocess.run(argv, env=env, capture_output=True,
                                  timeout=timeout, input=input)
        except (OSError, subprocess.SubprocessError) as e:
            return subprocess.CompletedProcess(argv, 127, b"",
                                               str(e).encode())

    def pid_alive(self, pid) -> bool:
        try:
            os.kill(int(pid), 0)
        except (OSError, ValueError):
            return False
        return True

    def pid_is_session(self, pid) -> bool:
        try:
            cmd = pathlib.Path(f"/proc/{int(pid)}/cmdline").read_bytes()
            leader = os.getpgid(int(pid)) == int(pid)
        except (OSError, ValueError):
            return False
        return leader and b"dbus-run-session" in cmd

    def kill_group(self, pid, sig) -> None:
        try:
            os.killpg(os.getpgid(int(pid)), sig)
        except (OSError, ValueError):
            pass

    def aq_supports_backends(self) -> bool:
        import glob
        for pat in AQ_LIB_GLOBS:
            for lib in glob.glob(pat):
                try:
                    if b"AQ_BACKENDS" in pathlib.Path(lib).read_bytes():
                        return True
                except OSError:
                    continue
        return False

                
    def mkdtemp(self, parent) -> str:
        d = tempfile.mkdtemp(prefix=RUNTIME_PREFIX, dir=parent)
        os.chmod(d, 0o700)
        return d

    def rmtree(self, path) -> None:
        shutil.rmtree(path, ignore_errors=True)

    def listdir(self, path) -> list:
        try:
            return sorted(os.listdir(path))
        except OSError:
            return []

    def exists(self, path) -> bool:
        return os.path.exists(path)

    def read_text(self, path) -> str:
        try:
            return pathlib.Path(path).read_text(encoding="utf-8")
        except OSError:
            return ""

                                                                   
    def spawn_marker(self, env, profile_dir):
        exe = next((b for b in ("chromium", "google-chrome-stable", "brave")
                    if shutil.which(b)), None)
        if exe is None:
            raise SessionError("no chromium-family browser for the marker "
                               "window")
        argv = [exe, f"--user-data-dir={profile_dir}", "--no-first-run",
                "--no-default-browser-check", "--ozone-platform=wayland",
                *BROWSER_SAFE_FLAGS,
                "--new-window", "--app=data:text/html," + _urlquote(
                    MARKER_HTML)]
        benv = {k: v for k, v in env.items()
                if not any(s in k for s in ("KEY", "TOKEN", "SECRET"))}
        return subprocess.Popen(argv, env=benv, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                start_new_session=True)

    def image_nonblack(self, path) -> bool:
        if shutil.which("magick"):
            r = self.run(["magick", str(path), "-format",
                          "%[fx:maxima]", "info:"])
            try:
                return float(r.stdout.decode().strip()) > 0
            except ValueError:
                raise SessionError("magick could not read the "
                                   "screenshot") from None
        raise SessionError("no image tool (magick) to check the "
                           "screenshot")

    def open_sandbox_apps(self, env, state_dir) -> list:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "gauntlet_sandbox", HERE / "gauntlet" / "sandbox.py")
        sb = importlib.util.module_from_spec(spec)
        sys.modules.setdefault("gauntlet_sandbox", sb)
        spec.loader.exec_module(sb)
        saved = dict(os.environ)
        os.environ.clear()
        os.environ.update(env)
        out = []
        box = sb.Sandbox(pathlib.Path(state_dir) / "smoke-sandbox",
                         base_env=env,
                         dbus=env.get("DBUS_SESSION_BUS_ADDRESS"))
        try:
            box.prepare()
            for app in ("browser", "files"):
                try:
                    w = box.start(app)
                    out.append((app, True, f"window {w.address}"))
                except Exception as e:                                
                    out.append((app, False, str(e)[:120]))
        finally:
            box.close()
            os.environ.clear()
            os.environ.update(saved)
        return out


def _urlquote(s: str) -> str:
    import urllib.parse
    return urllib.parse.quote(s, safe="")


class Session:

    def __init__(self, deps=None, state_dir=None, out=print,
                 mode=MODE_NESTED):
        self.mode = mode
        self.d = deps or Deps()
        self.state_dir = pathlib.Path(
            state_dir or default_state_dir(self.d.environ))
        self.out = out

    @property
    def env_file(self) -> pathlib.Path:
        return self.state_dir / "isolated.env"

    @property
    def meta_file(self) -> pathlib.Path:
        return self.state_dir / "session.json"

                                                                             
    def _meta(self) -> dict:
        try:
            return json.loads(self.d.read_text(self.meta_file) or "{}")
        except ValueError:
            return {}

    def live_signature(self) -> str:
        return self._meta().get("live_signature") or self.d.environ.get(
            "HYPRLAND_INSTANCE_SIGNATURE", "")

    def _live_env(self) -> dict:
        m = self._meta()
        env = dict(self.d.environ)
        if m.get("live_signature"):
            env["HYPRLAND_INSTANCE_SIGNATURE"] = m["live_signature"]
        if m.get("live_runtime_dir"):
            env["XDG_RUNTIME_DIR"] = m["live_runtime_dir"]
        if m.get("live_wayland"):
            env["WAYLAND_DISPLAY"] = m["live_wayland"]
        return env

    def live_hyprctl(self, *args):
        r = self.d.run(["hyprctl", *args], env=self._live_env())
        return r

    def live_cursor(self):
        r = self.live_hyprctl("-j", "cursorpos")
        try:
            j = json.loads(r.stdout.decode())
            return int(j["x"]), int(j["y"])
        except (ValueError, KeyError, TypeError):
            raise SessionError("cannot read the live cursor position "
                               "(hyprctl cursorpos)") from None

    def live_client_infos(self) -> dict:
        r = self.live_hyprctl("-j", "clients")
        try:
            return {c["address"]: c for c in json.loads(r.stdout.decode())}
        except (ValueError, KeyError, TypeError):
            raise SessionError("cannot list the live clients") from None

    def live_clients(self) -> set:
        return set(self.live_client_infos())

    def _live_json(self, what):
        r = self.live_hyprctl("-j", what)
        try:
            return json.loads(r.stdout.decode())
        except ValueError:
            raise SessionError(f"cannot read the live {what}") from None

    def _shown_workspaces(self) -> set:
        try:
            return {m["activeWorkspace"]["id"]
                    for m in self._live_json("monitors")}
        except (KeyError, TypeError):
            raise SessionError("cannot read the live monitors") from None

    def quiet_workspace(self) -> int:
        shown = self._shown_workspaces()
        try:
            live = self._live_json("workspaces")
            count = {w.get("id"): w.get("windows", 0) for w in live}
            # A new window would end the owner's fullscreen there.
            full = {w.get("id") for w in live if w.get("hasfullscreen")}
        except (AttributeError, TypeError):
            raise SessionError("cannot read the live workspaces") from None
        free = [w for w in QUIET_WORKSPACES if w not in shown | full]
        if not free:
            raise SessionError(
                "workspaces %s are all on screen or hold a fullscreen "
                "window; the test window would be in the way"
                % " and ".join(map(str, QUIET_WORKSPACES)))
        return min(free, key=lambda w: count.get(w, 0))

    def live_leaks(self, baseline=None) -> list:
        m = self._meta()
        base = set(m.get("live_baseline") or []) if baseline is None\
            else set(baseline)
        if m.get("hidden_address"):
            base.add(m["hidden_address"])
        out = []
        for a, c in sorted(self.live_client_infos().items()):
            if a not in base:
                out.append(f"{a} class={c.get('class', '?')!r} "
                           f"title={c.get('title', '?')!r}")
        return out

                                                                                 
    def owner_a11y(self):
        r = self.d.run(["gsettings", "get", *OWNER_A11Y],
                       env=self._live_env())
        value = r.stdout.decode().strip()
        ok = r.returncode == 0 and value in ("true", "false")
        return value if ok else None

    def _owner_change(self, before) -> str:
        after = self.owner_a11y()
        if after == before:
            return ""
        return (f"the owner's {OWNER_A11Y[1]} changed: {before} -> "
                f"{after or 'unreadable'}")

    def state(self) -> dict:
        return load_env_file(self.env_file)

    def _ienv(self, state=None) -> dict:
        return instance_env(self.d.environ, state or self.state())

    def hyprctl(self, state, *args, timeout=15):
        return self.d.run(["hyprctl", *args], env=self._ienv(state),
                          timeout=timeout)

    def monitors(self, state) -> list:
        r = self.hyprctl(state, "-j", "monitors", "all")
        try:
            return json.loads(r.stdout.decode())
        except ValueError:
            return []

    def clients(self, state) -> list:
        r = self.hyprctl(state, "-j", "clients")
        try:
            return json.loads(r.stdout.decode())
        except ValueError:
            return []

    def running(self) -> bool:
        pid = self._meta().get("pid")
        return bool(pid) and self.d.pid_alive(pid)\
            and self.d.pid_is_session(pid)

                                                                                 
    def start(self) -> int:
        d, env = self.d, self.d.environ
        if env.get("WISP_ISOLATED_SESSION") == "1":
            self.out("this shell is already inside an isolated session "
                     "env; run start from the owner's own session")
            return EXIT_USAGE
        if self.running():
            self.out("an isolated session is already running; "
                     "`stop` it first")
            return EXIT_USAGE
        parent = env.get("WAYLAND_DISPLAY", "")
        rt = env.get("XDG_RUNTIME_DIR", "")
        wsock = parent if os.path.isabs(parent) else os.path.join(rt, parent)
        if not parent or not rt or not d.exists(wsock)\
                or env.get("XDG_SESSION_TYPE") == "tty":
            self.out("no live Wayland session to start from (a tty would "
                     "contend for DRM master); refusing")
            return EXIT_USAGE
        live_sig = env.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        if not live_sig:
            self.out("no live HYPRLAND_INSTANCE_SIGNATURE; cannot prove "
                     "the instance differs from the live session")
            return EXIT_USAGE
        if self.mode == MODE_HEADLESS and not d.aq_supports_backends():
            self.out("this aquamarine has no AQ_BACKENDS, so a headless "
                     "launch would fall through to DRM; refusing (use the "
                     "default nested mode)")
            return EXIT_USAGE
        self.state_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.state_dir, 0o700)
        rdir = d.mkdtemp(RUNTIME_ROOT)
        meta = {"runtime_dir": rdir, "live_signature": live_sig,
                "live_runtime_dir": rt, "live_wayland": parent,
                "mode": self.mode}
        self.meta_file.write_text(json.dumps(meta))
        try:
                                                                      
            meta["live_baseline"] = sorted(self.live_clients())
            meta["owner_a11y"] = self.owner_a11y()
            if meta["owner_a11y"] is None:
                raise SessionError(
                    f"cannot read the owner's {OWNER_A11Y[1]} (gsettings), "
                    "so it cannot be proven unchanged")
            self.meta_file.write_text(json.dumps(meta))
            self._launch(meta, rdir, live_sig, wsock)
        except (SessionError, OSError) as e:
            self.out(f"start failed: {e}")
            return self.stop() or EXIT_FAIL
        state = self.state()
        self.out(f"isolated session up: {state['WAYLAND_DISPLAY']} "
                 f"(instance {state['HYPRLAND_INSTANCE_SIGNATURE']}); "
                 f"env file {self.env_file}")
        return EXIT_OK

    def _launch(self, meta, rdir, live_sig, parent_socket="") -> None:
        d = self.d
        argv = launch_argv(rdir, mode=self.mode,
                           parent_socket=parent_socket,
                           dbus_conf=write_dbus_conf(rdir))
        env = launch_env(d.environ, rdir, self.mode)
        if self.mode == MODE_NESTED:
            meta["quiet_workspace"] = self.quiet_workspace()
            env[TOKEN_ENV] = self._quiet_token(meta, rdir)
        proc = d.spawn(argv, env, self.state_dir / "hyprland.log")
        meta["pid"] = proc.pid
        self.meta_file.write_text(json.dumps(meta))
        if self.mode == MODE_NESTED:
            self._check_quiet(meta, rdir, proc)
        sig, disp = self._wait_socket(rdir, proc)
        if sig == live_sig:
            raise SessionError("the instance signature equals the live "
                               "one; refusing to touch it")
        if not d.exists(os.path.join(rdir, disp)):
            raise SessionError("the instance has no wayland socket")
        bus = d.read_text(os.path.join(rdir, "bus.addr")).strip()
        if not bus:
            raise SessionError("the instance's private D-Bus address was "
                               "not written")
        state = {"HYPRLAND_INSTANCE_SIGNATURE": sig,
                 "WAYLAND_DISPLAY": disp, "XDG_RUNTIME_DIR": rdir,
                 "DBUS_SESSION_BUS_ADDRESS": bus,
                 "WISP_ISOLATED_SESSION": "1",
                 "WISP_ISOLATED_STATE": str(self.state_dir),
                 "WISP_LIVE_SIGNATURE": live_sig}
        self._enable_a11y(state)
        self._outputs(state)
        write_env_file(self.env_file, state)
        res = self.canary()
        if not res[0]:
            raise SessionError("canary failed: " + res[1])
        changed = self._owner_change(meta["owner_a11y"])
        if changed:
            raise SessionError(changed)

    def _enable_a11y(self, state) -> None:
        busctl = ["busctl",
                  f"--address={state['DBUS_SESSION_BUS_ADDRESS']}"]
        env = self._ienv(state)

        def call(verb, *args):
            r = self.d.run([*busctl, verb, *A11Y_STATUS, *args], env=env,
                           timeout=20)
            if r.returncode != 0:
                raise SessionError(
                    "could not enable accessibility on the private bus "
                    f"({verb}): " + r.stderr.decode().strip()[:120])
            return r.stdout.decode().strip()

        call("set-property", "b", "true")
        if call("get-property") != "b true":
            raise SessionError("accessibility still reads off on the "
                               "private bus after enabling it")

    def _quiet_token(self, meta, rdir) -> str:
        d = self.d
        path = os.path.join(rdir, "launch.token")
        q = shlex.quote(path)
        cmd = f'printf %s "${TOKEN_ENV}" > {q}.new && mv {q}.new {q}'
        lua = ("hl.exec_cmd(%s, { workspace = %s, no_initial_focus = true, "
               "suppress_event = \"activate activatefocus\" })" % (
                   _lua(cmd), _lua(f"{meta['quiet_workspace']} silent")))
        r = self.live_hyprctl("eval", lua)
        if r.returncode != 0 or r.stdout.decode().strip().startswith(
                "error"):
            raise SessionError("could not reserve a quiet launch: "
                               + (r.stdout + r.stderr).decode()[:120])
        end = d.clock() + TOKEN_TIMEOUT_S
        while True:
            token = d.read_text(path).strip()
            if token:
                return token
            if d.clock() > end:
                raise SessionError("the live compositor gave no launch "
                                   "token; not opening a window that could "
                                   "take focus")
            d.sleep(0.05)

    def _check_quiet(self, meta, rdir, proc) -> None:
        d = self.d
        end = d.clock() + WINDOW_TIMEOUT_S
        while True:
            if hasattr(proc, "poll") and proc.poll() is not None:
                raise SessionError("Hyprland exited at startup (see "
                                   f"{self.state_dir / 'hyprland.log'})")
            txt = d.read_text(os.path.join(rdir, "hyprland.pid")).strip()
            hit = [c for a, c in self.live_client_infos().items()
                   if txt.isdigit() and c.get("pid") == int(txt)
                   and a not in meta.get("live_baseline", [])]
            if hit:
                break
            if d.clock() > end:
                raise SessionError("the nested Hyprland's window never "
                                   "appeared on the live session")
            d.sleep(0.1)
        addr = hit[0]["address"]
        meta["hidden_address"] = addr
        self.meta_file.write_text(json.dumps(meta))
        want, ws = meta["quiet_workspace"], hit[0].get("workspace") or {}
        if ws.get("id") != want:
            raise SessionError("the nested window is not on workspace "
                               f"{want} (on {ws.get('name')!r})")
        if want in self._shown_workspaces():
            raise SessionError(f"workspace {want} came on screen during the "
                               "launch")
        active = self._live_json("activewindow")
        if isinstance(active, dict) and active.get("address") == addr:
            raise SessionError("the nested window took the live focus")

    def _wait_socket(self, rdir, proc) -> tuple:
        d = self.d
        end = d.clock() + START_TIMEOUT_S
        while True:
            if hasattr(proc, "poll") and proc.poll() is not None:
                raise SessionError("Hyprland exited at startup (see "
                                   f"{self.state_dir / 'hyprland.log'})")
            sigs = d.listdir(os.path.join(rdir, "hypr"))
            wls = [n for n in d.listdir(rdir)
                   if n.startswith("wayland-") and not n.endswith(".lock")]
            ready = [s for s in sigs if d.exists(
                os.path.join(rdir, "hypr", s, ".socket.sock"))]
            if ready and wls:
                return ready[0], wls[0]
            if d.clock() > end:
                raise SessionError("Hyprland did not open its sockets in "
                                   f"{START_TIMEOUT_S:.0f}s")
            d.sleep(0.25)

    def _outputs(self, state) -> None:
        names = []
                                                                  
        preexisting = [m.get("name") for m in self.monitors(state)
                       if m.get("name")]
        for spec in OUTPUTS:
            before = {m.get("name") for m in self.monitors(state)}
            r = self.hyprctl(state, "output", "create", "headless")
            if r.returncode != 0:
                raise SessionError("hyprctl output create headless failed: "
                                   + r.stderr.decode()[:120])
            new = self._new_output(state, before)
            lua = ("hl.monitor({ output = %s, mode = %s, position = %s, "
                   "scale = %d })" % (
                       _lua(new),
                       _lua(f"{spec['width']}x{spec['height']}"
                            f"@{REFRESH_HZ}"),
                       _lua(f"{spec['x']}x{spec['y']}"), spec["scale"]))
            r = self.hyprctl(state, "eval", lua)
            if r.returncode != 0 or r.stdout.decode().strip().startswith(
                    "error"):
                raise SessionError(f"could not configure {new}: "
                                   + (r.stdout + r.stderr).decode()[:120])
            names.append(new)
        if self.mode == MODE_NESTED:
            for n in preexisting:
                r = self.hyprctl(state, "eval", "hl.monitor({ output = %s, "
                                 "disabled = true })" % _lua(n))
                if r.returncode != 0 or r.stdout.decode().strip(
                        ).startswith("error"):
                    raise SessionError(f"could not disable {n}: "
                                       + (r.stdout + r.stderr).decode()[:120])
        state["WISP_ISOLATED_OUTPUTS"] = ",".join(names)
        self._wait_modes(state, names)

    def _wait_modes(self, state, names) -> None:
        d = self.d
        end = d.clock() + MONITOR_SETTLE_S
        while True:
            wrong = self._wrong_mode(state, names)
            if not wrong:
                return
            if d.clock() > end:
                raise SessionError(wrong)
            d.sleep(0.25)

    def _wrong_mode(self, state, names) -> str:
        got = {m["name"]: m for m in self.monitors(state)
               if m.get("name") in names}
        for name, spec in zip(names, OUTPUTS):
            m = got.get(name) or {}
            if (m.get("width"), m.get("height"), float(
                    m.get("scale", 0))) != (spec["width"], spec["height"],
                                            float(spec["scale"])):
                return (f"{name} came up as {m.get('width')}x"
                        f"{m.get('height')}@{m.get('scale')}, wanted "
                        f"{spec['width']}x{spec['height']}@{spec['scale']}")
        return ""

    def _new_output(self, state, before) -> str:
        d = self.d
        end = d.clock() + 10
        while True:
            new = [m["name"] for m in self.monitors(state)
                   if m.get("name") not in before]
            if new:
                return new[0]
            if d.clock() > end:
                raise SessionError("the new headless output never "
                                   "appeared")
            d.sleep(0.25)

                                                                                 
    def stop(self) -> int:
        d = self.d
        m = self._meta()
        pid = m.get("pid")
        if pid and d.pid_alive(pid) and d.pid_is_session(pid):
            self._graceful_exit()
            if d.pid_alive(pid):
                d.kill_group(pid, signal.SIGTERM)
            end = d.clock() + 5
            while d.pid_alive(pid) and d.clock() < end:
                d.sleep(0.1)
            if d.pid_alive(pid):
                d.kill_group(pid, signal.SIGKILL)
        rd = m.get("runtime_dir") or ""
        if rd and os.path.basename(rd).startswith(RUNTIME_PREFIX)\
                and os.path.dirname(rd) == RUNTIME_ROOT:
            d.rmtree(rd)
        before = m.get("owner_a11y")
        changed = self._owner_change(before) if before else ""
        for f in (self.env_file, self.meta_file):
            try:
                f.unlink()
            except OSError:
                pass
        self.out("isolated session stopped")
        if changed:
            self.out(f"FAILED: {changed}")
            return EXIT_OWNER_CHANGED
        return EXIT_OK

    def _graceful_exit(self) -> None:
        d = self.d
        try:
            st = self.state()
        except SessionError:
            return
        self.hyprctl(st, "eval", "hl.dispatch(hl.dsp.exit())")
        pid = self._meta().get("pid")
        end = d.clock() + 3
        while pid and d.pid_alive(pid) and d.clock() < end:
            d.sleep(0.1)

                                                                                 
    def status(self) -> int:
        up = self.running()
        info = {"running": up, "mode": self._meta().get("mode", self.mode)}
        if up:
            try:
                st = self.state()
                info.update({k: st.get(k, "") for k in (
                    "HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY",
                    "XDG_RUNTIME_DIR", "WISP_ISOLATED_OUTPUTS")})
                info["pid"] = self._meta().get("pid")
            except SessionError as e:
                info["error"] = str(e)
        self.out(json.dumps(info))
        return EXIT_OK if up and "error" not in info else EXIT_FAIL

                                                                                    
    def _marker(self, state, proc_holder):
        d = self.d
                                                                            
                                                                        
        before = {(c["address"], c.get("pid")) for c in self.clients(state)}
        prof = d.mkdtemp(state["XDG_RUNTIME_DIR"])
        proc_holder["profile"] = prof
        proc_holder["proc"] = d.spawn_marker(self._ienv(state), prof)
        end = d.clock() + 20
        while True:
            for c in self.clients(state):
                if (c["address"], c.get("pid")) not in before and str(
                        c.get("title", "")).startswith(
                            ("canary-", "typed-")):
                    return c
            if d.clock() > end:
                raise SessionError("the marker window never appeared in "
                                   "the instance")
            d.sleep(0.5)

    def _marker_title(self, state, address) -> str:
        for c in self.clients(state):
            if c["address"] == address:
                return str(c.get("title", ""))
        return ""

    def _close_marker(self, holder) -> None:
        p = holder.get("proc")
        if p is not None:
            try:
                self.d.kill_group(p.pid, signal.SIGTERM)
                                                                    
                                        
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.d.kill_group(p.pid, signal.SIGKILL)
                    p.wait(timeout=2)
            except Exception:                                         
                pass
        if holder.get("profile"):
            self.d.rmtree(holder["profile"])

    def _wait_title(self, state, address, want, timeout=5.0) -> str:
        d = self.d
        end = d.clock() + timeout
        while True:
            t = self._marker_title(state, address)
            if t == want or d.clock() > end:
                return t
            d.sleep(0.25)

    def _wait_ready(self, state, client, timeout=8.0) -> dict:
        d = self.d
        end = d.clock() + timeout
        last, stable = None, 0
        while True:
            cur = next((c for c in self.clients(state)
                        if c["address"] == client["address"]), None)
            if cur is not None:
                geo = (tuple(cur["at"]), tuple(cur["size"]))
                focused = cur.get("focusHistoryID", 0) == 0
                stable = stable + 1 if (focused and geo == last) else 0
                last, client = geo, cur
                if stable >= 2:
                    d.sleep(READY_SETTLE_S)
                    return client
            if d.clock() > end:
                return client
            d.sleep(0.25)

    def _live_still(self) -> tuple:
        d = self.d
        end = d.clock() + STILL_TIMEOUT_S
        cur = self.live_cursor()
        while True:
            d.sleep(STILL_S)
            now = self.live_cursor()
            if now == cur or d.clock() > end:
                return now
            cur = now

    def _click_marker(self, state, client, turn=0) -> tuple:
        from wisp import points, vpointer
        mons = [m for m in self.monitors(state) if not m.get("disabled")]
        bx, by, bw, bh = points.logical_bbox(mons)
        client = self._wait_ready(state, client)
        at, size = client["at"], client["size"]
        cx = at[0] + size[0] // 2 + turn * size[0] // 10
        cy = at[1] + size[1] // 2 + turn * size[1] // 10
        cursor = self._live_still()
        vpointer.click(cx, cy, (bw, bh), origin=(bx, by),
                       env=vpointer.isolated_env(self._ienv(state)))
        return cursor

                                                                                 
    def canary(self) -> tuple:
        try:
            state = self.state()
            live = self._meta().get("live_signature")
            if not live or live == state["HYPRLAND_INSTANCE_SIGNATURE"]:
                                                                    
                                                                 
                return False, ("cannot tell the live session from the "
                               "instance (no session record from start)")
            cl0 = self.live_clients()
            base = self._meta().get("live_baseline")
            base = cl0 if base is None else set(base)
        except SessionError as e:
            return False, str(e)
        holder = {}
        try:
            client = self._marker(state, holder)
            for turn in range(CANARY_TRIES):
                want = f"canary-hit{turn + 1}"
                cur0 = self._click_marker(state, client, turn)
                title = self._wait_title(state, client["address"], want)
                cur1 = self.live_cursor()
                if title != want or cur1 == cur0:
                    break
                self.out(f"canary: the live cursor moved {cur0} -> {cur1} "
                         f"on click {turn + 1} of {CANARY_TRIES}")
            leaks = self.live_leaks(base)
        except Exception as e:                                        
            return False, f"{type(e).__name__}: {e}"[:200]
        finally:
            self._close_marker(holder)
        if title != want:
            return False, ("the marker window never saw the click "
                           f"(title {title!r})")
        if cur1 != cur0:
            return False, (f"the LIVE cursor moved {cur0} -> {cur1} "
                           "during the canary")
        if leaks:
            return False, ("a new client appeared on the LIVE session "
                           f"since start (reported, not touched): {leaks}")
        return True, "ok"

                                                                                 
    def snapshot_live(self) -> dict:
        e = self._live_env()
        snap = {}
        for key, argv in (
                ("systemd-env", ["systemctl", "--user", "show-environment"]),
                ("wispd", ["systemctl", "--user", "show", LIVE_SERVICE,
                           "-p", "ActiveState", "-p", "MainPID"])):
            r = self.d.run(argv, env=e)
            snap[key] = r.stdout
        return snap

    def smoke(self, soak_s=SOAK_S) -> int:
        results = []

        def check(name, ok, detail=""):
            results.append((name, bool(ok), detail))
            self.out(f"{'PASS' if ok else 'FAIL'} {name}"
                     + (f": {detail}" if detail and not ok else ""))
            return ok

        try:
            before = self.snapshot_live()
        except SessionError as e:
            self.out(f"FAIL live-snapshot: {e}")
            return EXIT_FAIL
        started_here = False
        if not self.running():
            started_here = True
            ok = self.start() == EXIT_OK
            check("session-start", ok,
                  "" if ok else "see the start output above; try a "
                  "fallback mode (weston-nested, then QEMU: KTD5)")
            if not ok:
                return EXIT_FAIL
        else:
            check("session-start", True, "already running")
        try:
            state = self.state()
            self._smoke_checks(state, check, soak_s)
            after = self.snapshot_live()
            same = before == after
            check("live-clients-unchanged", *self._leak_result())
            check("live-environment-unchanged", same,
                  "" if same else "the systemd user environment or "
                  f"{LIVE_SERVICE} changed: "
                  + ",".join(k for k in before if before[k] != after.get(k)))
        except SessionError as e:
            check("smoke", False, str(e))
        finally:
            if started_here:
                stopped = self.stop() == EXIT_OK
                check("owner-settings-unchanged", stopped,
                      "" if stopped else "see the stop output above")
            else:
                base = self._meta().get("owner_a11y")
                changed = (self._owner_change(base) if base else
                           "the session recorded no starting value")
                check("owner-settings-unchanged", not changed, changed)
        failed = [n for n, ok, _ in results if not ok]
        self.out("smoke " + ("FAILED: " + ", ".join(failed) if failed
                             else "passed"))
        return EXIT_FAIL if failed else EXIT_OK

    def _leak_result(self) -> tuple:
        leaks = self.live_leaks()
        return (not leaks, "new live client(s), reported and left alone "
                "(close them yourself): " + "; ".join(leaks))

    def _bus_check(self, state) -> tuple:
        rd = state["XDG_RUNTIME_DIR"]
        conf = self.d.read_text(os.path.join(rd, "dbus.conf"))
        dirs = re.findall(r"<servicedir>(.*?)</servicedir>", conf or "")
        ok_dir = os.path.join(rd, "services")
        bad = ("standard_session_servicedirs" in conf
               or "includedir" in conf or "<include" in conf
               or any(d != ok_dir for d in dirs))
        return (bool(conf) and not bad,
                "the private bus config is missing or lists service dirs "
                "beyond its own accessibility-bus dir")

    def _smoke_checks(self, state, check, soak_s) -> None:
        d = self.d
        check("bus-no-activation", *self._bus_check(state))
        names = [n for n in state.get("WISP_ISOLATED_OUTPUTS", "").split(
            ",") if n]
        mons = {m["name"]: m for m in self.monitors(state)}
        for n, spec in zip(names, OUTPUTS):
            m = mons.get(n) or {}
            got = (m.get("width"), m.get("height"),
                   float(m.get("scale", 0)))
            want = (spec["width"], spec["height"], float(spec["scale"]))
            check(f"mode:{n}", got == want, f"got {got}, want {want}")
        if len(names) != len(OUTPUTS):
            check("outputs", False, f"expected {len(OUTPUTS)} outputs, "
                  f"have {names}")
        for n in names:
            path = os.path.join(state["XDG_RUNTIME_DIR"], f"smoke-{n}.png")
            r = d.run(["grim", "-o", n, path], env=self._ienv(state),
                      timeout=30)
            if r.returncode != 0:
                check(f"grim:{n}", False, r.stderr.decode()[:100])
                continue
            try:
                check(f"grim:{n}", d.image_nonblack(path),
                      "the screenshot is all black")
            except SessionError as e:
                check(f"grim:{n}", False, str(e))
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        ok, detail = self.canary()
        check("canary", ok, "" if ok else detail)
        self._smoke_wtype(state, check)
        try:
            apps = d.open_sandbox_apps(self._ienv(state), self.state_dir)
        except Exception as e:                                        
            apps = [("apps", False, f"{type(e).__name__}: {e}"[:120])]
        for app, ok, detail in apps:
            check(f"sandbox:{app}", ok, detail)
        self._soak(state, check, soak_s)

    def _smoke_wtype(self, state, check) -> None:
        d = self.d
        holder = {}
        try:
            cl0 = self.live_clients()
            titles0 = self._live_titles()
            client = self._marker(state, holder)
            r = d.run(["wtype", "isolated"], env=self._ienv(state))
            title = self._wait_title(state, client["address"],
                                     "typed-isolated")
            reached = r.returncode == 0 and title == "typed-isolated"
            leaked = (self.live_clients() - cl0
                      or any("isolated" in t
                             for a, t in self._live_titles().items()
                             if "isolated" not in titles0.get(a, "")))
            check("wtype-instance-only", reached and not leaked,
                  "" if reached and not leaked else
                  f"instance title {title!r}; leaked to live: "
                  f"{bool(leaked)}")
        except Exception as e:                                        
            check("wtype-instance-only", False,
                  f"{type(e).__name__}: {e}"[:160])
        finally:
            self._close_marker(holder)

    def _live_titles(self) -> dict:
        r = self.live_hyprctl("-j", "clients")
        try:
            return {c["address"]: c.get("title", "")
                    for c in json.loads(r.stdout.decode())}
        except (ValueError, KeyError, TypeError):
            raise SessionError("cannot read the live clients") from None

    def _soak(self, state, check, soak_s) -> None:
        d = self.d
        if soak_s <= 0:
            check("soak", True, "skipped (--soak-seconds 0)")
            return
        end = d.clock() + soak_s
        bad = ""
        while d.clock() < end and not bad:
            d.sleep(min(SOAK_POLL_S, max(0.0, end - d.clock())))
            if not self.running():
                bad = "the instance process died"
                break
            names = [m.get("name") for m in self.monitors(state)]
            want = [n for n in state.get("WISP_ISOLATED_OUTPUTS",
                                         "").split(",") if n]
            if any(n not in names for n in want):
                bad = f"outputs changed: {names}"
        check("soak", not bad, bad or f"{soak_s}s")


def canary_for(state: dict) -> tuple:
    return Session(state_dir=state.get("WISP_ISOLATED_STATE")
                   or None).canary()


def _lua(s) -> str:
    from wisp import hypr
    return hypr.lua_str(s)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Start, check and stop the isolated Hyprland test "
                    "session (docs/ISOLATED_SESSION.md).")
    ap.add_argument("command", choices=("start", "status", "stop",
                                        "smoke", "canary"))
    ap.add_argument("--state-dir", default="",
                    help="where the env file and session record live "
                         "(default: $XDG_STATE_HOME/wisp-isolated)")
    ap.add_argument("--mode", choices=(MODE_NESTED, MODE_HEADLESS),
                    default=MODE_NESTED,
                    help="nested (default): a hidden client of the live "
                         "compositor; headless: only when aquamarine "
                         "supports AQ_BACKENDS (detected, else refused)")
    ap.add_argument("--soak-seconds", type=int, default=SOAK_S,
                    help="smoke: how long the soak runs (default 1800; "
                         "0 skips it)")
    return ap


def main(argv=None, deps=None, out=print) -> int:
    args = build_parser().parse_args(argv)
    s = Session(deps, args.state_dir or None, out, args.mode)
    try:
        if args.command == "start":
            return s.start()
        if args.command == "status":
            return s.status()
        if args.command == "stop":
            return s.stop()
        if args.command == "canary":
            ok, detail = s.canary()
            out(("canary ok" if ok else f"canary FAILED: {detail}"))
            return EXIT_OK if ok else EXIT_FAIL
        return s.smoke(args.soak_seconds)
    except SessionError as e:
        out(f"isolated_session: {e}")
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
