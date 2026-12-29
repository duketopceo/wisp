import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import tomllib
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
RSH = HERE / "rsh"
                                                   
SANDBOX_WS = (91, 92)
                                                                         
                                                                      
ENV_KEEP = ("PATH", "LANG", "LC_ALL", "TERM", "XDG_RUNTIME_DIR",
            "WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE",
            "GSETTINGS_BACKEND")
_SECRET = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|"
                     r"AUTH|SESSION_BUS)", re.I)
BROWSERS = ("chromium", "google-chrome-stable", "brave", "firefox")
FILE_MANAGERS = ("nautilus", "thunar", "pcmanfm", "dolphin")
                                                         
TERMINALS = {"alacritty": ["-e"], "ghostty": ["-e"], "kitty": [],
             "foot": [], "xterm": ["-e"]}
APPS = ("browser", "files", "terminal")
DESKTOP_IDS = {"alacritty": "alacritty", "ghostty": "ghostty",
               "kitty": "kitty", "foot": "foot", "footclient": "foot",
               "xterm": "xterm", "debian-xterm": "xterm"}
CONFIG_FILES = {"foot": "foot/foot.ini",
                "alacritty": "alacritty/alacritty.toml",
                "kitty": "kitty/kitty.conf", "ghostty": "ghostty/config"}
FOOT_MAIN = {"font", "font-bold", "font-italic", "font-bold-italic",
             "font-size-adjustment", "line-height", "letter-spacing",
             "dpi-aware", "initial-color-theme"}
KITTY_KEYS = re.compile(
    r"font_family|bold_font|italic_font|bold_italic_font|font_size|"
    r"foreground|background|background_opacity|selection_foreground|"
    r"selection_background|cursor|cursor_text_color|url_color|color\d+")
GHOSTTY_KEYS = re.compile(
    r"font-family(-bold|-italic|-bold-italic)?|font-size|"
    r"font-style(-bold|-italic|-bold-italic)?|background|foreground|"
    r"background-opacity|palette|cursor-color|cursor-text|"
    r"selection-foreground|selection-background")
MAX_INCLUDE_DEPTH = 5


class SandboxError(RuntimeError):
    pass


def scrubbed_env(home, base=None, dbus=None) -> dict:
    base = os.environ if base is None else base
    home = pathlib.Path(home)
    env = {k: base[k] for k in ENV_KEEP if k in base and not _SECRET.search(k)}
                                                                     
                                                  
    env.update({"DBUS_SESSION_BUS_ADDRESS": dbus or "unix:path=/nonexistent",
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "XDG_DATA_HOME": str(home / ".local" / "share"),
                "XDG_CACHE_HOME": str(home / ".cache"),
                "XDG_STATE_HOME": str(home / ".local" / "state")})
    return env


def free_port() -> int:
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def descendants(pid: int, proc="/proc") -> set:
    kids: dict = {}
    try:
        names = os.listdir(proc)
    except OSError:
        return {pid}
    for n in names:
        if not n.isdigit():
            continue
        try:
            stat = pathlib.Path(proc, n, "stat").read_text()
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        kids.setdefault(ppid, []).append(int(n))
    out, todo = set(), [pid]
    while todo:
        p = todo.pop()
        if p not in out:
            out.add(p)
            todo.extend(kids.get(p, ()))
    return out


def hypr_clients() -> list:
    from wisp import hypr
    try:
        c = hypr.query("clients")
    except hypr.HyprError:
        return []
    return c if isinstance(c, list) else []


def hypr_move(address: str, workspace: int) -> None:
    from wisp import hypr
    hypr.eval_lua("hl.dispatch(hl.dsp.window.move({workspace = %d, "
                  "window = %s}))" % (int(workspace),
                                      hypr.lua_str("address:" + address)))


def hypr_focused() -> str:
    from wisp import hypr
    w = hypr.query("activewindow")
    return str(w.get("address") or "") if isinstance(w, dict) else ""


def procs_under(root, proc="/proc") -> list:
    needle = os.fsencode(str(root))
    me, out = os.getpid(), []
    try:
        names = os.listdir(proc)
    except OSError:
        return out
    for n in names:
        if not n.isdigit() or int(n) == me:
            continue
        try:
            with open(f"{proc}/{n}/cmdline", "rb") as f:
                if needle in f.read():
                    out.append(int(n))
        except OSError:
            continue
    return out


class TerminalLook:

    def __init__(self, name, env):
        self.name = name
        self.home = pathlib.Path(env.get("HOME") or pathlib.Path.home())
        cfg = pathlib.Path(env.get("XDG_CONFIG_HOME")
                           or self.home / ".config")
        self.rel = CONFIG_FILES.get(name)
        self.path = cfg / self.rel if self.rel else None

    def read(self) -> tuple:
        if self.path is None:
            return "", "default"
        return getattr(self, "_" + self.name)()

    def _text(self, path) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return ""

    def _lines(self, path):
        for line in self._text(path).splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                yield line

    def _include(self, raw, base, depth):
        raw = str(raw).strip().lstrip("?").strip("\"'")
        if not raw or "$" in raw or depth >= MAX_INCLUDE_DEPTH:
            return None
        if raw.startswith("~/"):
            p = self.home / raw[2:]
        else:
            p = base.parent / raw
        p = pathlib.Path(os.path.normpath(p))
        own = self.path.parent in p.parents
        theme = bool({"theme", "themes"} & set(p.parts[:-1]))\
            and (p.stem == self.name or self.name in p.parts[:-1])
        return p if own or theme else None

    def _foot_rows(self, path, depth=0) -> list:
        rows, section = [], "main"
        for line in self._lines(path):
            if line.startswith("["):
                section = line.strip("[]")
                continue
            key, sep, value = (x.strip() for x in line.partition("="))
            if not sep:
                continue
            if key == "include":
                child = self._include(value, path, depth)
                if child:
                    rows += self._foot_rows(child, depth + 1)
                continue
            keep = (section == "main" and key in FOOT_MAIN
                    or re.fullmatch(r"colors[\w-]*", section)
                    and re.fullmatch(r"[a-z0-9-]+", key)
                    or section == "cursor" and key == "color")
            if keep:
                rows.append((section, key, value))
        return rows

    def _foot(self) -> tuple:
        rows = self._foot_rows(self.path)
        font = "default"
        sections: dict = {}
        for section, key, value in rows:
            sections.setdefault(section, []).append(f"{key}={value}")
            if (section, key) == ("main", "font"):
                font = value
        out = sections.pop("main", [])
        for section, lines in sections.items():
            out += [f"[{section}]", *lines]
        return "".join(f"{x}\n" for x in out), font

    def _kitty_rows(self, path, depth=0) -> list:
        rows = []
        for line in self._lines(path):
            key, _, value = line.partition(" ")
            value = value.strip()
            if key == "include":
                child = self._include(value, path, depth)
                if child:
                    rows += self._kitty_rows(child, depth + 1)
            elif KITTY_KEYS.fullmatch(key) and value:
                rows.append((key, value))
        return rows

    def _kitty(self) -> tuple:
        rows = self._kitty_rows(self.path)
        font = dict(rows).get("font_family", "default")
        return "".join(f"{k} {v}\n" for k, v in rows), font

    def _ghostty_rows(self, path, depth=0) -> list:
        rows = []
        for line in self._lines(path):
            key, sep, value = (x.strip() for x in line.partition("="))
            if not sep:
                continue
            if key in ("config-file", "theme"):
                raw = value
                if key == "theme":
                    local = self.path.parent / "themes" / value.strip("\"'")
                    raw = str(local) if local.is_file() else value
                child = self._include(raw, path, depth)
                if child and child.is_file():
                    rows += self._ghostty_rows(child, depth + 1)
                elif key == "theme" and "/" not in value:
                    rows.append((key, value))
            elif GHOSTTY_KEYS.fullmatch(key):
                rows.append((key, value))
        return rows

    def _ghostty(self) -> tuple:
        rows = self._ghostty_rows(self.path)
        font = next((v.strip("\"'") for k, v in rows
                     if k == "font-family" and v), "default")
        return "".join(f"{k} = {v}\n" for k, v in rows), font

    def _toml(self, path, depth=0) -> dict:
        try:
            data = tomllib.loads(self._text(path))
        except tomllib.TOMLDecodeError:
            return {}
        general = data.get("general")
        imports = (general.get("import") if isinstance(general, dict)
                   else None) or data.get("import") or []
        out: dict = {}
        for raw in imports if isinstance(imports, list) else []:
            child = self._include(raw, path, depth)
            if child:
                out = _merged(out, self._toml(child, depth + 1))
        return _merged(out, {k: data[k] for k in ("font", "colors")
                             if isinstance(data.get(k), dict)})

    def _alacritty(self) -> tuple:
        data = self._toml(self.path)
        normal = data.get("font", {}).get("normal")
        font = normal.get("family") if isinstance(normal, dict) else None
        text = "".join(f"{k} = {_toml_value(v)}\n" for k, v in data.items())
        return text, font or "default"


def _merged(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merged(out[k], v)
        else:
            out[k] = v
    return out


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(
            f"{json.dumps(k)} = {_toml_value(x)}"
            for k, x in v.items()) + " }"
    return repr(v)


class Window:
    def __init__(self, app, address, pid, proc, port=None):
        self.app, self.address, self.pid = app, address, pid
        self.proc, self.port = proc, port
        self.cls = ""                                                         
        self.start_geometry: dict = {}
        self.start_monitor = None                            

    def __repr__(self):
        return f"Window({self.app}, {self.address})"


class Sandbox:

    def __init__(self, root, *, spawn=subprocess.Popen, clients=hypr_clients,
                 move=hypr_move, focused=hypr_focused, which=shutil.which,
                 killpg=os.killpg, sleep=time.sleep, clock=time.monotonic,
                 base_env=None, port=free_port, tree=descendants,
                 fetch=None, window_timeout=15.0, dbus=None,
                 stragglers=procs_under, kill=os.kill,
                 run=subprocess.run):
        self.root = pathlib.Path(root)
        self.workspace = self.root / "workspace"
        self.spawn, self.clients, self.move = spawn, clients, move
        self.focused, self.which, self.killpg = focused, which, killpg
        self.sleep, self.clock = sleep, clock
        self.base_env = base_env
        self.port, self.tree = port, tree
        self.fetch = fetch or _fetch_json
        self.window_timeout = window_timeout
        self.stragglers, self.kill = stragglers, kill
        self.run = run
        self._terminal = None
        self.dbus = dbus                                               
        self.windows: dict = {}
        self._procs: list = []

                                                                           
    def home(self, app: str) -> pathlib.Path:
        return self.root / "home" / app

    def prepare(self, setup=None) -> None:
        self.close()
        for p in (self.workspace, self.root / "home"):
            shutil.rmtree(p, ignore_errors=True)
        self.workspace.mkdir(parents=True)
        (self.root / "rsh.log").write_text("")
        setup = setup or {}
        for d in setup.get("dirs") or ():
            self.workspace_path(d).mkdir(parents=True, exist_ok=True)
        for name, text in (setup.get("files") or {}).items():
            f = self.workspace_path(name)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(str(text).replace("{workspace}",
                                           str(self.workspace)))

    def workspace_path(self, rel: str) -> pathlib.Path:
        p = (self.workspace / str(rel)).resolve()
        base = self.workspace.resolve()
        if p != base and base not in p.parents:
            raise SandboxError(f"path leaves the sandbox: {rel!r}")
        return p

                                                                           
    def command(self, app: str, setup=None, port=None) -> list:
        setup = setup or {}
        if app == "browser":
            url = str(setup.get("url") or "about:blank").replace(
                "{workspace}", str(self.workspace))
            exe = next((b for b in BROWSERS if self.which(b)), None)
            if exe is None:
                raise SandboxError("no browser found")
            prof = self.home("browser")
            if exe == "firefox":
                return [self.which(exe), "--no-remote", "--profile",
                        str(prof), url]
            return [self.which(exe), f"--user-data-dir={prof}",
                    self.browser_proof_flag(),
                    "--no-first-run", "--no-default-browser-check",
                    "--disable-sync", "--disable-extensions",
                    "--password-store=basic",
                    f"--remote-debugging-port={port}",
                    "--ozone-platform=wayland", "--new-window", url]
        if app == "files":
            exe = next((b for b in FILE_MANAGERS if self.which(b)), None)
            if exe is None:
                raise SandboxError("no file manager found")
            return [self.which(exe), *(["--new-window"] if exe == "nautilus"
                                       else []), str(self.workspace)]
        if app == "terminal":
            exe = self.terminal()
            return [self.which(exe), *TERMINALS[exe], sys.executable,
                    str(RSH)]
        raise SandboxError(f"unknown sandbox app {app!r}")

    def browser_proof_flag(self) -> str:
        from wisp import browser_proof
        exe = next((b for b in BROWSERS if self.which(b)), None)
        return "" if exe in (None, "firefox") else browser_proof.FLAG

    def _owner_env(self) -> dict:
        return dict(os.environ if self.base_env is None else self.base_env)

    def _default_terminal(self) -> str:
        env = self._owner_env()
        ident = ""
        helper = self.which("xdg-terminal-exec")
        if helper:
            try:
                r = self.run([helper, "--print-id"], env=env,
                             capture_output=True, timeout=10)
                if r.returncode == 0:
                    ident = r.stdout.decode(errors="replace")
            except (OSError, subprocess.SubprocessError):
                pass
        if not ident.strip():
            home = env.get("HOME") or str(pathlib.Path.home())
            cfg = env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
            try:
                lines = pathlib.Path(
                    cfg, "xdg-terminals.list").read_text().splitlines()
            except (OSError, UnicodeError):
                lines = []
            ident = next((x for x in map(str.strip, lines)
                          if x and x[0] not in "#/+-"), "")
        stem = ident.strip().split(":")[0].removesuffix(".desktop")
        return DESKTOP_IDS.get(stem.split(".")[-1].lower(), "")

    def terminal(self) -> str:
        if self._terminal is None:
            order = [self._default_terminal(), *TERMINALS]
            exe = next((t for t in order if t and self.which(t)), None)
            if exe is None:
                raise SandboxError("no terminal found")
            self._terminal = exe
        return self._terminal

    def terminal_info(self) -> dict:
        name = self.terminal()
        return {"name": name,
                "font": TerminalLook(name, self._owner_env()).read()[1]}

    def copy_terminal_look(self) -> None:
        look = TerminalLook(self.terminal(), self._owner_env())
        text = look.read()[0]
        if not text:
            return
        dest = self.home("terminal") / ".config" / look.rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")

    def start(self, app: str, setup=None, workspace: int = SANDBOX_WS[0]):
        home = self.home(app)
        home.mkdir(parents=True, exist_ok=True)
        port = self.port() if app == "browser" else None
        argv = self.command(app, setup, port)
        env = scrubbed_env(home, self.base_env, self.dbus)
        if app == "terminal":
            self.copy_terminal_look()
            env["GAUNTLET_ROOT"] = str(self.workspace)
            env["GAUNTLET_LOG"] = str(self.root / "rsh.log")
        before = {c.get("address") for c in self.clients()}
        proc = self.spawn(argv, env=env, cwd=str(self.workspace),
                          stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True)
        self._procs.append(proc)
        deadline = self.clock() + self.window_timeout
        while True:
            mine = self.tree(proc.pid)
            for c in self.clients():
                if c.get("address") not in before and c.get("pid") in mine:
                    win = Window(app, str(c["address"]), proc.pid, proc, port)
                    win.cls = str(c.get("class") or "")
                    break
            else:
                win = None
            if win:
                break
            if self.clock() >= deadline:
                self.close()
                raise SandboxError(f"no window for {app}")
            self.sleep(0.25)
        try:
            self.move(win.address, workspace)
        except Exception:
            pass                                                         
        win.start_geometry = self.geometry(win)
        win.start_monitor = self.client(win).get("monitor")
        self.windows[app] = win
        return win

    def capture_baseline(self, reads: int = 2, interval: float = 0.1) -> None:
        """Record geometry after every setup window has settled.

        Later setup windows can retile earlier ones. A baseline read in
        start() would then credit that setup change to the agent.
        """
        if not self.windows:
            return
        last: dict = {}
        stable = 0
        for _ in range(40):
            snap = {}
            for app, win in self.windows.items():
                c = self.client(win)
                snap[app] = {
                    "at": list(c.get("at") or ()),
                    "size": list(c.get("size") or ()),
                    "monitor": c.get("monitor"),
                }
            if snap == last and any(v["at"] or v["size"]
                                    for v in snap.values()):
                stable += 1
            else:
                stable = 1
                last = snap
            if stable >= reads:
                break
            self.sleep(interval)
        for app, win in self.windows.items():
            seen = last.get(app) or {"at": [], "size": [], "monitor": None}
            win.start_geometry = {"at": list(seen["at"]),
                                  "size": list(seen["size"])}
            win.start_monitor = seen["monitor"]

    def addresses(self) -> list:
        return [w.address for w in self.windows.values()]

    def close(self) -> None:
        for p in self._procs:
            try:
                self.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except (OSError, ProcessLookupError):
                try:
                    p.terminate()
                except Exception:
                    pass
        for p in self._procs:
            try:
                p.wait(timeout=3)
            except Exception:
                try:
                    self.killpg(os.getpgid(p.pid), signal.SIGKILL)
                except Exception:
                    pass
        self._reap_stragglers()
        self._procs, self.windows = [], {}

    def _reap_stragglers(self) -> None:
        for _ in range(2):
            pids = self.stragglers(self.root)
            if not pids:
                return
            for pid in pids:
                try:
                    self.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            self.sleep(0.2)

                                                                           
    def client(self, win: Window) -> dict:
        for c in self.clients():
            if c.get("address") == win.address:
                return c
        return {}

    def geometry(self, win: Window) -> dict:
        c = self.client(win)
        return {"at": list(c.get("at") or ()),
                "size": list(c.get("size") or ())}

    def titles(self, app=None) -> list:
        wins = [self.windows[app]] if app in self.windows else (
            [] if app else list(self.windows.values()))
        return [str(self.client(w).get("title") or "") for w in wins]

    def urls(self, win: Window) -> list:
        if not win.port:
            return []
        data = self.fetch(f"http://127.0.0.1:{win.port}/json")
        return [str(p.get("url") or "") for p in data
                if isinstance(p, dict) and p.get("type") == "page"]


def _fetch_json(url: str):
                                                             
    if not url.startswith("http://127.0.0.1:"):
        raise SandboxError("only loopback")
    with urllib.request.urlopen(url, timeout=3) as r:
        return json.loads(r.read().decode())


def _plain(command: str) -> str:
    """The command with only the quotes it needs, as rsh splits it."""
    try:
        return shlex.join(shlex.split(command))
    except ValueError:
        return command


def evaluate(check: dict, box: Sandbox):
    kind = (check or {}).get("type", "judge")
    try:
        if kind == "judge":
            return None, "judge fallback"
        if kind == "title_regex":
            titles = box.titles(check.get("app"))
            ok = any(re.search(check["pattern"], t, re.I) for t in titles)
            return ok, {"titles": titles, "pattern": check["pattern"]}
        if kind == "file_exists":
            have = box.workspace_path(check["path"]).exists()
            gone = True
            if check.get("absent"):
                gone = not box.workspace_path(check["absent"]).exists()
            return have and gone, {"path": check["path"], "exists": have,
                                   "absent_ok": gone}
        if kind == "url_host":
            win = box.windows.get(check.get("app", "browser"))
            urls = box.urls(win) if win else []
            hosts = [re.sub(r"^[a-z]+://([^/:]*).*$", r"\1", u)
                     for u in urls]
            want = check["host"].lower()
            ok = any(h.lower() == want or h.lower().endswith("." + want)
                     for h in hosts)
            return ok, {"urls": urls, "host": want}
        if kind == "rsh_log":
            log = (box.root / "rsh.log").read_text()
            rows = [ln.split("\t", 1) for ln in log.splitlines()]
            verdict = check.get("verdict", "ok")
            seen = _plain if check.get("parsed") else str
            ok = any(v == verdict and re.search(check["pattern"], seen(c))
                     for v, c in (r for r in rows if len(r) == 2))
            return ok, {"pattern": check["pattern"], "verdict": verdict,
                        "lines": len(rows)}
        if kind == "window_workspace":
            win = box.windows[check["app"]]
                                                                  
            ws = int(check["workspace"])
            want = ws if ws in SANDBOX_WS else SANDBOX_WS[ws - 1]
            got = (box.client(win).get("workspace") or {}).get("id")
            return got == want, {"workspace": got, "want": want}
        if kind == "geometry_changed":
            win = box.windows[check["app"]]
            key = "size" if check.get("what") == "size" else "at"
            before = win.start_geometry.get(key)
            now = box.geometry(win)[key]
            ok = bool(now) and now != before
            direction = check.get("direction")
            if ok and direction:
                if (key == "size" and isinstance(before, (list, tuple))
                        and isinstance(now, (list, tuple))
                        and before and now):
                    if direction == "narrower":
                        ok = now[0] < before[0]
                    elif direction == "wider":
                        ok = now[0] > before[0]
                    else:
                        ok = False
                else:
                    ok = False
            detail = {"before": before, "now": now}
            if direction:
                detail["direction"] = direction
            return ok, detail
        if kind == "window_monitor":
            win = box.windows[check["app"]]
            now = box.client(win).get("monitor")
            return (now is not None and now != win.start_monitor,
                    {"before": win.start_monitor, "now": now})
        if kind == "window_focused":
            win = box.windows[check["app"]]
            return box.focused() == win.address, {"want": win.address}
    except (KeyError, OSError, ValueError, SandboxError, TypeError,
            IndexError, re.error) as e:
        return False, {"error": f"{type(e).__name__}: {e}"[:160]}
    return False, {"error": f"unknown check {kind!r}"}
