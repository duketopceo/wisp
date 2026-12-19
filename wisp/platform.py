from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import hypr

HOME = Path.home()


def current() -> str:
    o = os.environ.get("WISP_OS", "")
    if o in ("macos", "darwin"):
        return "macos"
    if o == "windows":
        return "windows"
    if o == "linux":
        return "linux"
    return {"darwin": "macos", "win32": "windows"}.get(
        sys.platform, "linux")


def _which(b: str) -> bool:
    return shutil.which(b) is not None


def resolve_exe(argv0):
    if os.name == "nt" and argv0 and os.sep not in str(argv0):
        return shutil.which(str(argv0)) or argv0
    return argv0


def desktop() -> str:
    if current() != "linux":
        return ""
    d = os.environ.get("WISP_DESKTOP", "")
    if d in ("hyprland", "gnome", "kde", "x11"):
        return d
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or _which("hyprctl"):
        return "hyprland"
    cur = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if "gnome" in cur:
        return "gnome"
    if "kde" in cur or "plasma" in cur:
        return "kde"
    if os.environ.get("DISPLAY") and not os.environ.get(
            "WAYLAND_DISPLAY"):
        return "x11"
    return "unknown"


def dirs() -> tuple[Path, Path, Path]:
    os_ = current()
    if os_ == "macos":
        app = HOME / "Library" / "Application Support" / "wisp"
        run = Path(os.environ.get("TMPDIR", "/tmp")) / "wisp"
        return app, app, run
    if os_ == "windows":
        app = Path(os.environ.get(
            "APPDATA", str(HOME / "AppData" / "Roaming"))) / "wisp"
        loc = Path(os.environ.get(
            "LOCALAPPDATA", str(HOME / "AppData" / "Local"))) / "wisp"
        return app, loc, loc / "run"
                                                                         
                                                                    
    xdg_cfg = os.environ.get("XDG_CONFIG_HOME", "")
    cfg_base = Path(xdg_cfg) if xdg_cfg and os.path.isabs(xdg_cfg)\
        else HOME / ".config"
    return (cfg_base / "wisp",
            HOME / ".local" / "share" / "wisp",
            Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
            / "wisp")


def record_cmd(out: Path, seconds: float | None,
               device: str = "") -> list | None:
    os_ = current()
    if os_ == "macos":
        if _which("sox"):
            cmd = ["sox", "-d", "-r", "16000", "-c", "1", "-b", "16",
                   str(out)]
            return cmd + (["trim", "0", str(seconds)] if seconds else [])
        if _which("ffmpeg"):
            cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                   "-f", "avfoundation", "-i", f":{device or '0'}",
                   "-ar", "16000", "-ac", "1"]
            if seconds:
                cmd += ["-t", str(seconds)]
            return cmd + [str(out)]
        return None
    if os_ == "windows":
        if _which("sox"):
            cmd = ["sox", "-t", "waveaudio", device or "default",
                   "-r", "16000", "-c", "1", "-b", "16", str(out)]
            return cmd + (["trim", "0", str(seconds)] if seconds else [])
        if _which("ffmpeg"):
            cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                   "-f", "dshow", "-i",
                   f"audio={device or 'default'}",
                   "-ar", "16000", "-ac", "1"]
            if seconds:
                cmd += ["-t", str(seconds)]
            return cmd + [str(out)]
        return None
    if _which("pw-record"):
        cmd = ["pw-record", "--rate", "16000", "--channels", "1",
               "--format", "s16"]
        if device:
                                                                          
                                                                        
            cmd += ["--target", device,
                    "-P", "{ node.dont-fallback=true }"]
        if seconds:
            cmd += ["--sample-count", str(int(16000 * seconds))]
        return cmd + [str(out)]
    if _which("arecord"):
        cmd = ["arecord", "-D", device or "default", "-r", "16000",
               "-c", "1", "-f", "S16_LE"]
        if seconds:
            cmd += ["-d", str(seconds)]
        return cmd + [str(out)]
    return None


def stream_cmd() -> list | None:
    if _which("pw-record"):
        return ["pw-record", "--rate", "16000", "--channels", "1",
                "--format", "s16", "-"]
    if _which("arecord"):
        return ["arecord", "-D", "default", "-r", "16000", "-c", "1",
                "-f", "S16_LE", "-t", "raw"]
    return None


def sampler_cmd(seconds: float | None) -> list | None:
    if _which("arecord"):
        cmd = ["arecord", "-D", "default", "-t", "raw", "-f", "U8",
               "-r", "8000", "-c", "1"]
        if seconds:
            cmd += ["-d", str(seconds)]
        return cmd
    return None


def screenshot_cmd(out: Path, output: str | None = None) -> list | None:
    os_ = current()
    if os_ == "macos":
        return ["screencapture", "-x", str(out)]
    if os_ == "windows":
        p = str(out).replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Windows.Forms,"
              "System.Drawing; "
              "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
              "$bmp=New-Object System.Drawing.Bitmap "
              "$b.Width,$b.Height; "
              "$g=[System.Drawing.Graphics]::FromImage($bmp); "
              "$g.CopyFromScreen($b.Location,"
              "[System.Drawing.Point]::Empty,$b.Size); "
              f"$bmp.Save('{p}')")
        return ["powershell", "-NoProfile", "-Command", ps]
    dt = desktop()
    order = {
        "hyprland": ["grim", "gnome-screenshot", "spectacle",
                     "maim"],
        "gnome": ["gnome-screenshot", "spectacle", "grim", "maim"],
        "kde": ["spectacle", "grim", "gnome-screenshot", "maim"],
        "x11": ["maim", "grim"],
    }.get(dt, ["grim", "gnome-screenshot", "spectacle", "maim"])
    for b in order:
        if _which(b):
            if b == "gnome-screenshot":
                return [b, "-f", str(out)]
            if b == "spectacle":
                return [b, "-b", "-n", "-o", str(out)]
            cmd = [b, str(out)]
            if b == "grim":
                                                                         
                                                                
                cmd = [b, "-l", "1", str(out)]
                                                                  
                                                                      
                if output:
                    cmd = [b, "-l", "1", "-o", output, str(out)]
            return cmd
    return None


def window_screenshot_cmd(out: Path, geometry: tuple | None) -> list | None:
    if not geometry or len(geometry) != 4:
        return None
    x, y, w, h = (int(v) for v in geometry)
    if w < 8 or h < 8:
        return None
    if _which("grim") and desktop() in ("hyprland", "gnome", "kde", ""):
        return ["grim", "-g", f"{x},{y} {w}x{h}", str(out)]
    if _which("maim"):
        return ["maim", "-g", f"{w}x{h}+{x}+{y}", str(out)]
    if _which("grim"):
        return ["grim", "-g", f"{x},{y} {w}x{h}", str(out)]
    return None


class Geometry(tuple):
    monitor = None


def monitor_of(w: dict, mons) -> int | None:
    if not isinstance(mons, list):
        return None
    mons = [m for m in mons if isinstance(m, dict)]
    try:
        cx = int(w["at"][0]) + int(w["size"][0]) / 2.0
        cy = int(w["at"][1]) + int(w["size"][1]) / 2.0
    except (KeyError, TypeError, ValueError, IndexError):
        cx = cy = None
    if cx is not None:
        from . import points
        hit = points.monitor_at(cx, cy, mons)
        if hit is not None:
            return hit
    mid = w.get("monitor")
    for i, m in enumerate(mons, 1):
        if mid is not None and m.get("id") == mid:
            return i
    return None


def _focused_monitor(w: dict) -> int | None:
    try:
        return monitor_of(w, hypr.query("monitors"))
    except (hypr.HyprError, ValueError):
        return None


def active_geometry() -> tuple | None:
    try:
        w = hypr.query("activewindow")
    except hypr.HyprError:
        return None
    if not isinstance(w, dict):
        return None
    at, size = w.get("at"), w.get("size")
    try:
        g = Geometry((int(at[0]), int(at[1]), int(size[0]), int(size[1])))
    except (TypeError, ValueError, IndexError):
        return None
    g.monitor = _focused_monitor(w)
    return g


def type_text_cmd(isolated: bool = False) -> list | None:
    order = {"hyprland": ["wtype", "ydotool"],
             "x11": ["xdotool"],
             }.get(desktop(), ["ydotool", "wtype", "xdotool"])
    if isolated:
                                                                        
                                                                    
        from . import vpointer
        if not _which("wtype"):
            vpointer.refuse("typing without wtype (no uinput fallback)")
        return ["wtype", "-"]
    for b in order:
        if _which(b):
            if b == "wtype":
                return [b, "-"]
            if b == "ydotool":
                return [b, "type", "--file", "-"]
            return [b, "type", "--clearmodifiers", "--file", "-"]
    return None


def tts_binary() -> str | None:
    os_ = current()
    if os_ == "macos":
        return "say" if _which("say") else None
    if os_ == "windows":
        return "powershell" if _which("powershell") else None
    for b in ("espeak-ng", "espeak"):
        if _which(b):
            return b
    return None


def audio_player() -> list | None:
    os_ = current()
    if os_ == "macos":
        return ["afplay"] if _which("afplay") else None
    if os_ == "windows":
        return None
    for argv in (["pw-play"], ["paplay"], ["aplay", "-q"]):
        if _which(argv[0]):
            return argv
    return None


ESPEAK_WPM = 175                                       


def tts_argv(speed: float = 1.0, voice: str = "") -> list | None:
    os_ = current()
    if os_ == "macos":
        if not _which("say"):
            return None
        pre = ["say", "-v", voice] if voice else ["say"]
        if abs(speed - 1.0) >= 1e-9:
            pre += ["-r", str(round(ESPEAK_WPM * speed))]
        return pre + ["-f", "-"]
    if os_ == "windows":
        if not _which("powershell"):
            return None
        ps = ("Add-Type -AssemblyName System.Speech; "
              "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$s.Speak([Console]::In.ReadToEnd())")
        return ["powershell", "-NoProfile", "-Command", ps]
    b = tts_binary()
    if not b:
        return None
    pre = [b, "-v", voice] if voice else [b]
    if abs(speed - 1.0) < 1e-9:
        return pre + ["--stdin"]
    return pre + ["-s", str(round(ESPEAK_WPM * speed)), "--stdin"]


def notify_cmd(title: str, body: str) -> list | None:
    os_ = current()
    if os_ == "macos":
        t = title.replace('"', '\\"')
        b = body.replace('"', '\\"')
        return ["osascript", "-e",
                f'display notification "{b}" with title "{t}"']
    if os_ == "windows":
        return None
    return ["notify-send", title, body]


def _env(extra: dict | None = None) -> dict:
    e = dict(os.environ)
    if ("HYPRLAND_INSTANCE_SIGNATURE" not in e
            and e.get("WISP_ISOLATED_SESSION") != "1"):
        hypr = Path(e.get("XDG_RUNTIME_DIR", "/tmp")) / "hypr"
        if hypr.is_dir():
            kids = sorted(hypr.iterdir())
            if kids:
                e["HYPRLAND_INSTANCE_SIGNATURE"] = kids[0].name
    e.update(extra or {})
    return e


def wm_ok(p: subprocess.CompletedProcess) -> bool:
    out = p.stdout if isinstance(p.stdout, str) else ""
    return "ok" in out or p.returncode == 0


def uses_hypr() -> bool:
    return desktop() in ("hyprland", "unknown")


def _try(cmds: list, timeout: int = 8) -> bool:
    for c in cmds:
        if isinstance(c, hypr.LuaCmd):
            if hypr.run_lua(c):
                return True
            continue
        try:
            p = subprocess.run(c, capture_output=True, text=True,
                               timeout=timeout, env=_env())
        except Exception:
            continue
        if wm_ok(p):
            return True
    return False


def focus_cmds(cls: str) -> list[list]:
    dt = desktop()
    if dt in ("hyprland", "unknown"):
        return [hypr.LuaCmd(hypr.focus_class(cls))]
    if dt == "kde":
        if _which("kdotool"):
            return [["sh", "-c",
                     f"kdotool search --name '{cls}' "
                     "windowactivate %@"]]
        if _which("wmctrl"):
            return [["wmctrl", "-a", cls]]
        return []
    if dt == "x11":
        return [["wmctrl", "-a", cls]] if _which("wmctrl") else []
    return []                            


def close_cmds(cls: str) -> list[list]:
    dt = desktop()
    if dt in ("hyprland", "unknown"):
        return [hypr.LuaCmd(hypr.close_window(cls))]
    if dt in ("kde", "x11"):
        if not cls:
            return ([["xdotool", "getactivewindow", "windowclose"]]
                    if _which("xdotool") else [])
        return ([["wmctrl", "-c", cls]]
                if _which("wmctrl") else [])
    return []                 


def workspace_cmds(n: int) -> list[list]:
    dt = desktop()
    if dt in ("hyprland", "unknown"):
        return [hypr.LuaCmd(hypr.focus_workspace(n))]
    if dt == "kde":
        return ([["qdbus", "org.kde.KWin", "/KWin",
                  "setCurrentDesktop", str(n)]]
                if _which("qdbus") else [])
    if dt == "x11":
        return ([["wmctrl", "-s", str(n - 1)]]           
                if _which("wmctrl") else [])
    return []                         


def launch_exec_cmds(cmdline: str) -> list[list]:
    if desktop() in ("hyprland", "unknown"):
        return [hypr.LuaCmd(hypr.exec_cmd(cmdline))]
    return [["setsid", "sh", "-c", cmdline]]                  


def monitors() -> list[dict]:
    dt = desktop()
    if dt in ("hyprland", "unknown"):
        try:
            return hypr.query("monitors")
        except hypr.HyprError:
            return []
    if dt in ("kde", "x11"):
                                                               
        if not _which("xrandr"):
            return []
        try:
            p = subprocess.run(["xrandr", "--query"],
                               capture_output=True, text=True,
                               timeout=5)
            mons = []
            for line in p.stdout.splitlines():
                if " connected" not in line:
                    continue
                for tok in line.split():
                    if "x" in tok and "+" in tok:
                        wh, _, xy = tok.partition("+")
                        w, _, h = wh.partition("x")
                        x, _, y = xy.partition("+")
                        try:
                            mons.append({
                                "x": int(x), "y": int(y),
                                "width": int(w),
                                "height": int(h), "scale": 1})
                        except ValueError:
                            pass
                        break
            return mons
        except Exception:
            return []
    return []                               


def supports_hotkey_install() -> bool:
    return desktop() == "hyprland"


def missing_deps_hint() -> str:
    return ("need pw-record/arecord + espeak; wm ops need Hyprland "
            "(hyprctl), KDE (kdotool/qdbus/wmctrl) or X11 "
            "(wmctrl/xdotool); typing: wtype or ydotool; "
            "shots: grim/gnome-screenshot/spectacle/maim")


def active_window() -> dict:
    os_ = current()
    if os_ == "macos":
        sc = ('tell application "System Events"\n'
              '  set p to first application process whose frontmost is true\n'
              '  set c to name of p\n'
              '  set t to ""\n'
              '  try\n'
              '    set t to name of front window of p\n'
              '  end try\n'
              '  return c & "\\n" & t\n'
              'end tell')
        try:
            r = subprocess.run(["osascript", "-e", sc],
                               capture_output=True, text=True, timeout=3)
            if r.returncode == 0 and r.stdout.strip():
                lines = r.stdout.splitlines()
                return {"class": lines[0].strip(),
                        "title": lines[1].strip() if len(lines) > 1 else ""}
        except Exception:
            pass
        return {}
    if os_ == "windows":
        ps = ("Add-Type @'\n"
              "using System;\n"
              "using System.Runtime.InteropServices;\n"
              "using System.Text;\n"
              "public class W {\n"
              "  [DllImport(\"user32.dll\")] public static extern IntPtr GetForegroundWindow();\n"
              "  [DllImport(\"user32.dll\")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);\n"
              "  [DllImport(\"user32.dll\")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);\n"
              "}\n"
              "'@\n"
              "$h=[W]::GetForegroundWindow(); "
              "$sb=New-Object System.Text.StringBuilder 512; "
              "[void][W]::GetWindowText($h,$sb,512); "
              "$p=0; [void][W]::GetWindowThreadProcessId($h,[ref]$p); "
              "$n=(Get-Process -Id $p -ErrorAction SilentlyContinue).ProcessName; "
              "@{class=[string]$n;title=$sb.ToString()} | ConvertTo-Json -Compress")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                               capture_output=True, text=True, timeout=4)
            if r.returncode == 0 and r.stdout.strip():
                d = json.loads(r.stdout.strip())
                return {"class": d.get("class") or "",
                        "title": d.get("title") or ""}
        except Exception:
            pass
        return {}
    try:
        w = hypr.query("activewindow")
    except hypr.HyprError:
        return {}
    if not isinstance(w, dict):
        return {}
    return {"class": w.get("class", ""), "title": w.get("title", ""),
            "monitor": _focused_monitor(w)}


_CUA_NEG_TTL = 2.0
_cua_neg: dict = {}                                                      


def _cua_probe_reset() -> None:
    _cua_neg.clear()


def _cua_probe(path: str, timeout: float = 0.2) -> bool:
    import socket
    if not hasattr(socket, "AF_UNIX"):
        return os.path.exists(path)                                  
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(timeout)
        s.connect(path)
        return True
    except OSError:
        return False
    finally:
        s.close()


def _cua_live() -> bool:
    if not _which("cua-driver"):
        return False
    import time
    path = os.path.expanduser("~/.cache/cua-driver/cua-driver.sock")
    if not os.path.exists(path):
        return False
    t = _cua_neg.get(path)
    if t is not None and time.monotonic() - t < _CUA_NEG_TTL:
        return False
    if _cua_probe(path):
        _cua_neg.pop(path, None)
        return True
    _cua_neg[path] = time.monotonic()
    return False


def pointer_backend(cfg: dict | None = None,
                    exclude: tuple = ()) -> str | None:
    from . import pointer
    b = pointer.Registry(cfg).select(exclude=exclude)
    return b.name if b else None


def pointer_cmds(x: int, y: int, backend: str,
                 click: bool = True) -> list:
    if backend == "cua":
        import json as _json
        from . import cua as _c
                                                                     
                                                                      
        if click:
            return [["cua-driver", "call", "click",
                     _json.dumps({"x": x, "y": y,
                                  "coordinate_frame": "desktop",
                                  "scope": "desktop",
                                  "session": _c.SESSION})]]
        return [["cua-driver", "call", "move_cursor",
                 _json.dumps({"x": x, "y": y, "scope": "desktop",
                              "session": _c.SESSION})]]
    if backend == "hyprcursor":
        cmds = [["hyprctl", "dispatch",
                 f"hl.dsp.cursor.move({{x={x},y={y}}})"]]
        if click:
            cmds.append(["ydotool", "click", "0xC0"])
        return cmds
    if backend == "ydotool":
        cmds = [["ydotool", "mousemove", "--absolute",
                 "-x", str(x), "-y", str(y)]]
        if click:
            cmds.append(["ydotool", "click", "0xC0"])
        return cmds
    if backend == "wlrctl":
        cmds = [["wlrctl", "pointer", "move", str(x), str(y)]]
        if click:
            cmds.append(["wlrctl", "pointer", "click", "left"])
        return cmds
    return []
