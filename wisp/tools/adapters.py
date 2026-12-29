import configparser
import pathlib
import shutil

from .. import config

                                                                           
DESKTOP_DIRS = [
    config.HOME / ".local" / "share" / "applications",
    pathlib.Path("/usr/share/applications"),
]

                                                           
_SKIP_PREFIXES = ("org.gnome.Settings", "org.kde.", "avahi", "bvi",
                  "cmake", "cups", "gcr-", "gnome-", "java-", "krb5",
                  "nm-", "octopi", "org.freedesktop", "qv4l2", "xdg-")


def dayflow_harness() -> dict | None:
    return config.load_harness()


def generic_catalog(cfg: dict | None = None) -> dict:
    return _linux_catalog(cfg)


def _linux_catalog(cfg: dict | None = None) -> dict:
    apps = {}
    from .. import cua_safety
    deny = cua_safety.settings(cfg)
    for d in DESKTOP_DIRS:
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            if f.stem.lower().startswith(_SKIP_PREFIXES):
                continue
            entry = _parse_desktop(f)
            if not entry:
                continue
            name, cmd = entry
            key = f.stem.lower().replace("org.gnome.", "").replace(".", "-")
            if deny["safety"] and any(cua_safety._match(x, "", deny)
                                      for x in (name, cmd, key)):
                continue
            if not shutil.which(cmd.split()[0]):
                continue
            entry_v = {"launch": cmd, "cues": f"the {name} application"}
            apps.setdefault(name, entry_v)
                                                                       
                                                             
            short = f.stem.lower().rsplit(".", 1)[-1]
            if short and short != name and short != "application":
                apps.setdefault(short, entry_v)
                                                     
    for b in ("ghostty", "kitty", "alacritty", "chromium", "firefox",
              "code", "nautilus", "spotify", "discord", "slack"):
        if shutil.which(b) and b not in apps:
            apps[b] = {"launch": b, "cues": f"the {b} application"}
    return apps


def _parse_desktop(f: pathlib.Path) -> tuple | None:
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(f, encoding="utf-8")
        e = cp["Desktop Entry"]
        if e.get("NoDisplay", "false").lower() == "true"\
                or e.get("Type") != "Application":
            return None
        name = e.get("Name", f.stem).strip()
        exec_ = e.get("Exec", "").split(" %")[0].strip()
        if not exec_:
            return None
        key = f.stem.lower().replace("org.gnome.", "").replace(".", "-")
        return key, exec_
    except (configparser.Error, KeyError):
        return None


def best_catalog(cfg: dict | None = None) -> dict:
    h = dayflow_harness()
    if h and h.get("apps"):
        return h["apps"]
    return generic_catalog(cfg)


def context() -> str:
    h = dayflow_harness()
    if h:
        return h.get("context", "")
    return ""
