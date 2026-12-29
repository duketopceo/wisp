import json
import pathlib
import re
import shlex
import shutil
import time
import urllib.parse
import urllib.request

from .. import config
from .. import hypr


def _resolve_apps(cfg: dict, harness: dict | None) -> dict:
    apps = dict(cfg.get("apps", {}))
    if harness:
        apps.update({n: a["launch"] for n, a in harness.get("apps", {}).items()
                     if a.get("launch")})
    from . import adapters
    for n, a in adapters.generic_catalog(cfg).items():
        if a.get("launch"):
            apps.setdefault(n, a["launch"])
    return apps


def _lookup(apps: dict, app: str) -> str:
    hit = apps.get(app)
    if hit:
        return hit
    want = re.sub(r"[\s._-]+", "", app.lower())
    if not want:
        return ""
    norm = {re.sub(r"[\s._-]+", "", k.lower()): v for k, v in apps.items()}
    return norm.get(want, "")


def _wm_down() -> str | None:
    from .. import platform
    if platform.uses_hypr() and not hypr.available():
        return "ERROR tool_failed (hypr_unavailable)"
    return None


def _exec_detached(binname: str) -> bool:
    from .. import platform
    return platform._try(platform.launch_exec_cmds(binname))


def _on_path(binary: str) -> bool:
    return bool(shutil.which(binary)
                or (config.HOME / ".local" / "bin" / binary).exists())


def _browseros_live() -> bool:
    import socket
    try:
        with socket.create_connection(("127.0.0.1", 9200), timeout=0.5):
            return True
    except OSError:
        return False


_BROWSERS = ("browseros", "chromium", "google-chrome", "firefox", "brave")

_LEADING_VERB = re.compile(
    r"^(?:go\s+to|open(?:\s+up)?|check|switch\s+to|show(?:\s+me)?|visit|navigate\s+to)\s+",
    re.I,
)
_LEADING_POSSESSIVE = re.compile(r"^(?:my|the|our|a|an)\s+", re.I)
_PROFILE_QUALIFIER = re.compile(
    r"(?:\b(?:for|on|in)\s+(?:my\s+)?(?:work|personal)(?:\s+(?:profile|account|browser))?\b"
    r"|^(?:work|personal)\s+"
    r"|\s+(?:work|personal)$)",
    re.I,
)

                                                                       
_SERVICE_ALIASES = {
    "email": "mail",
    "emails": "mail",
    "inbox": "mail",
    "gmail": "mail",
    "webmail": "mail",
    "stripe": "stripe",
    "stripedashboard": "stripe",
    "linear": "linear",
    "linearapp": "linear",
    "github": "github",
    "notion": "notion",
    "slack": "slack",
}


def _clean_target(raw: str) -> str:
    s = _LEADING_VERB.sub("", (raw or "").strip()).strip()
    return _LEADING_POSSESSIVE.sub("", s).strip()


def _resolve_service_role(raw: str) -> str:
    cleaned = _clean_target(raw).lower()
    stripped = _LEADING_POSSESSIVE.sub("", _PROFILE_QUALIFIER.sub(" ", cleaned).strip()).strip()
    target = stripped or cleaned
    compact = re.sub(r"[\s._-]+", "", target)
    return _SERVICE_ALIASES.get(target) or _SERVICE_ALIASES.get(compact) or target


def _web_browser(apps: dict, cfg: dict) -> str | None:
    if cfg.get("agent", {}).get("browseros_first", "true") == "true"\
            and shutil.which("browseros") and _browseros_live():
        return "browseros"
    from .. import inventory
    role = inventory.defaults().get("browser")
    binname = _lookup(apps, role) if role else None
    if binname and _on_path(binname.split()[0]):
        return binname
    return None


def launch(app: str, cfg: dict, harness: dict | None = None) -> str:
                                                                          
                                                                     
    apps = _resolve_apps(cfg, harness)
                                                                           
                                                                            
    raw_app = (app or "").strip()
    binname = _lookup(apps, raw_app)
    if not binname:
        raw_app = _LEADING_VERB.sub("", raw_app).strip()
        binname = _lookup(apps, raw_app)
    app = raw_app if binname else (_clean_target(app) or app)
    from .. import cua_safety

    def refused(*names) -> str | None:
        for candidate in names:
            why = cua_safety.app_blocked(candidate, cfg)
            if why:
                return f"REFUSED ({why})"
        return None

    block = refused(raw_app, app, binname)
    if block:
        return block
    if app in ("browser", "browser_new_tab")\
            and cfg.get("agent", {}).get("browseros_first",
                                         "true") == "true"\
            and shutil.which("browseros") and _browseros_live():
        block = refused("browseros")
        if block:
            return block
        down = _wm_down()
        if down:
            return down
        _exec_detached("browseros")
        return "LAUNCHED browser -> browseros"
    binname = binname or _lookup(apps, app)
    if not binname:
                                                                    
                                                                  
        from .. import inventory
        defaults = inventory.defaults()
        role_word = _resolve_service_role(app)
        prof_hint = requested_profile(app)
        tab_query = f"{role_word} {prof_hint}".strip() if prof_hint else role_word
        role = defaults.get(role_word)
        web_urls = config.web_settings(cfg)
        url = web_urls.get(role_word)
        if role:
            binname = _lookup(apps, role)
            block = refused(role, binname)
            if block:
                return block
                                                                   
                                                                       
            if binname and url and (role in _BROWSERS
                                    or role == defaults.get("browser")):
                down = _wm_down()
                if down:
                    return down
                switched = _try_switch_open_tab(tab_query, url=url,
                                                browser=binname)
                if switched:
                    return switched
                if not _exec_detached(f"{binname} {shlex.quote(url)}"):
                    return f"SKIP (could not open {url} in {role})"
                return f"OPENED {url} -> {role}"
            if binname:
                app = role
        elif url:
            down = _wm_down()
            if down:
                return down
            via = _web_browser(apps, cfg)
            block = refused(via)
            if block:
                return block
            switched = _try_switch_open_tab(tab_query, url=url,
                                            browser=via or "")
            if switched:
                return switched
            if via:
                if not _exec_detached(f"{via} {shlex.quote(url)}"):
                    return f"SKIP (could not open {url} in {via})"
                return f"OPENED {url} -> {via}"
            if shutil.which("xdg-open"):
                if not _exec_detached(f"xdg-open {shlex.quote(url)}"):
                    return f"SKIP (could not open {url} in default browser)"
                return f"OPENED {url} -> default browser"
            return f"SKIP (no browser to open {url})"
        if not binname:
                                                                       
                                                                     
            cand = app.strip()
            if re.match(r"^(https?://)?[\w][\w.-]*\.[a-zA-Z]{2,}(/\S*)?$",
                        cand) and shutil.which("xdg-open"):
                url = cand if cand.startswith(("http://", "https://"))\
                    else "https://" + cand
                down = _wm_down()
                if down:
                    return down
                                                                        
                                                                      
                via = _web_browser(apps, cfg)
                block = refused(via)
                if block:
                    return block
                if via:
                    if not _exec_detached(f"{via} {shlex.quote(url)}"):
                        return f"SKIP (could not open {url} in {via})"
                    return f"OPENED {url} -> {via}"
                if not _exec_detached(f"xdg-open {shlex.quote(url)}"):
                    return f"SKIP (could not open {url} in default browser)"
                return f"OPENED {url} -> default browser"
            return f"SKIP (unknown app {app!r})"
    binary = binname.split()[0]
    block = refused(app, binname, binary)
    if block:
        return block
                                                                  
    from .. import platform
    win = _find_window(app)
    if win:
        if platform._try([hypr.LuaCmd(hypr.focus_window(
                f"address:{win['address']}"))]):
            return (f"FOCUSED {app} -> {win.get('class', '')} "
                    "(already running)")
    if not _on_path(binary):
                                                                 
                                                                    
        if app == "terminal" and shutil.which("xdg-terminal-exec"):
            binname = binary = "xdg-terminal-exec"
        else:
            return f"SKIP ({app} -> {binary!r} not installed)"
    down = _wm_down()
    if down:
        return down
    _exec_detached(binname)
    return f"LAUNCHED {app} -> {binname}"


def _norm(s: str) -> str:
    return re.sub(r"[\s._:—–-]+", "", (s or "").lower())


def _find_window(name: str) -> dict | None:
    from .. import platform
    if not platform.uses_hypr():
        return None
    want = _norm(name)
    if not want:
        return None
    try:
        clients = hypr.query("clients")
    except Exception:
        return None
    if not isinstance(clients, list):
        return None
    best = None
    for c in clients:
        keys = [c.get("class", ""), c.get("initialClass", ""),
                c.get("title", ""), c.get("initialTitle", "")]
        norms = [_norm(k) for k in keys]
        if want in norms:                                    
            return c
                                                                      
        if best is None and any(want in n or n in want
                                for n in norms if n):
            best = c
    return best


def _class_matches(classname: str) -> list:
    want = (classname or "").strip().lower()
    if not want:
        return []
    try:
        clients = hypr.query("clients")
    except Exception:
        return []
    if not isinstance(clients, list):
        return []
    return [c for c in clients if c.get("address") and any(
        str(c.get(k) or "").lower().startswith(want)
        for k in ("class", "initialClass"))]


def _focus_recent(classname: str):
    from .. import platform
    hits = _class_matches(classname)
    if not hits:
        return None
    best = min(hits, key=lambda c: c.get("focusHistoryID", 1 << 30))
    cls = best.get("class") or classname
    if best.get("focusHistoryID") == 0:
        return f"FOCUSED {classname} -> {cls}"
    platform._try([hypr.LuaCmd(hypr.focus_window(
        f"address:{best['address']}"))])
    try:
        now = hypr.query("activewindow")
    except Exception:
        now = {}
    if isinstance(now, dict) and now.get("address") == best["address"]:
        return f"FOCUSED {classname} -> {cls}"
    return (f"FAILED (focus did not land on {cls} "
            f"{best.get('title', '')!r})")


def focus(classname: str) -> str:
    from .. import platform
    down = _wm_down()
    if down:
        return down
    if platform.uses_hypr():
        out = _focus_recent(classname)
        if out is not None:
            return out
    cmds = platform.focus_cmds(classname)
    if not cmds:
        return (f"SKIP (focus unsupported — "
                f"{platform.missing_deps_hint()})")
    if platform._try(cmds):
        return f"FOCUSED {classname}"
                                                          
                                                                        
    hit = _find_window(classname)
    if hit and hit.get("address") and platform._try(
            [hypr.LuaCmd(hypr.focus_window(
                f"address:{hit['address']}"))]):
        return f"FOCUSED {classname} -> {hit.get('class', hit['address'])}"
    return f"SKIP (no window matching class {classname!r})"


CDP_PORTS = (9108, 9107, 9222, 9100, 9223)
CDP_TIMEOUT_S = 1.0
_PROC_ROOT = pathlib.Path("/proc")
_TAB_FILLER = frozenset({"my", "the", "a", "an", "tab", "tabs", "tablet",
                         "open", "up", "switch", "to", "go", "page",
                         "website", "site", "for", "on", "in", "profile",
                         "account"})
_PROFILE_HINTS = ("personal", "work")
                                                                
                                                                    
_TAB_ALIAS = {"email": "mail", "emails": "mail", "inbox": "mail"}
_BROWSER_CLASSES = frozenset({
    "chromium-browser", "chromium", "browseros", "google-chrome",
    "firefox", "brave", "brave-browser",
})


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (s or "").lower())


def _extract_profile(text: str) -> str:
    low = (text or "").lower()
    for p in _PROFILE_HINTS:
        if re.search(rf"\b{p}\b", low):
            return p
    return ""


def active_browser_profile() -> str:
    from .. import platform
    try:
        win = platform.active_window() or {}
    except Exception:
        win = {}
    prof = _extract_profile(win.get("title", ""))
    if prof:
        return prof
    return ""


def requested_profile(query: str) -> str:
    explicit = _extract_profile(query)
    if explicit:
        return explicit
    return active_browser_profile()


def _query_words(query: str) -> list[str]:
    raw = [_TAB_ALIAS.get(w, w) for w in _words(query)
           if w not in _TAB_FILLER]
    without_prof = [w for w in raw if w not in _PROFILE_HINTS]
    return without_prof or raw


def _cdp_get(port: int, path: str) -> bytes:
                                                   
    url = f"http://127.0.0.1:{int(port)}{path}"
    with urllib.request.urlopen(url, timeout=CDP_TIMEOUT_S) as r:
        return r.read()


def _cdp_pages() -> tuple[int | None, list[dict]]:
    first_port: int | None = None
    pages: list[dict] = []
    for port in CDP_PORTS:
        try:
            data = json.loads(_cdp_get(port, "/json/list"))
        except (OSError, ValueError):
            continue
        if isinstance(data, list):
            if first_port is None:
                first_port = port
            for t in data:
                if isinstance(t, dict) and t.get("type") == "page" and t.get("id"):
                    item = dict(t)
                    item["_cdp_port"] = port
                    pages.append(item)
    return first_port, pages


def _tab_score(query: list[str], tab: dict, profile: str = "") -> int:
    host = urllib.parse.urlparse(tab.get("url") or "").hostname or ""
    title = tab.get("title", "")
    have = _words(title) + _words(host)
    base = sum(1 for q in query if any(h.startswith(q) for h in have))
    if base > 0 and profile:
        tab_prof = _extract_profile(title) or _extract_profile(str(tab.get("profile", "")))
        if tab_prof != profile:
            return 0
        base += 1
    return base


def _focus_browser(title: str, profile: str = "", browser: str = "") -> None:
    from .. import platform
    if not platform.uses_hypr() or not hypr.available():
        return
                                                                      
                                                                       
    pick, wins = None, []
    prof = (profile or "").lower()
    classes = _BROWSER_CLASSES
    if browser:
        binary = pathlib.Path(shlex.split(browser)[0]).name.lower()
        classes = {"chromium": {"chromium", "chromium-browser"},
                   "brave": {"brave", "brave-browser"}}.get(binary, {binary})
    for _ in range(4):
        try:
            clients = hypr.query("clients")
        except Exception:
            return
        wins = [c for c in clients if isinstance(c, dict)
                and (c.get("class") or "").lower() in classes
                and (not prof or prof in (c.get("title") or "").lower())
                and c.get("address")]
        if title and prof:
            pick = next((c for c in wins
                         if title in (c.get("title") or "")
                         and prof in (c.get("title") or "").lower()), None)
        if not pick and title:
            pick = next((c for c in wins
                         if title in (c.get("title") or "")), None)
        if not pick and prof:
            pick = next((c for c in wins
                         if prof in (c.get("title") or "").lower()), None)
        if pick or len(wins) < 2:
            break
        time.sleep(0.1)
    pick = pick or (wins[0] if wins else None)
    if pick:
        platform._try([hypr.LuaCmd(hypr.focus_window(
            f"address:{pick['address']}"))])


def _cdp_owner_matches(port: int, browser: str) -> bool:
    def profile_args(args: list[str]) -> dict:
        values = {}
        it = iter(args)
        for arg in it:
            key, sep, value = arg.partition("=")
            if key in ("--profile-directory", "--user-data-dir",
                       "--profile", "-profile", "-P"):
                values[key] = value if sep else next(it, "")
            elif key in ("--guest", "--incognito", "--private-window"):
                values[key] = True
        return values

    try:
        command = shlex.split(browser)
        selected = shutil.which(command[0]) if command else None
        if not selected:
            return False
        selected_exe = pathlib.Path(selected).resolve()
        inodes = set()
        for name in ("tcp", "tcp6"):
            try:
                rows = (_PROC_ROOT / "net" / name).read_text().splitlines()[1:]
            except OSError:
                continue
            for row in rows:
                fields = row.split()
                if (len(fields) > 9 and fields[3] == "0A"
                        and int(fields[1].rsplit(":", 1)[1], 16) == port):
                    inodes.add(f"socket:[{fields[9]}]")
        if len(inodes) != 1:
            return False
        owners = []
        for process in _PROC_ROOT.glob("[0-9]*"):
            try:
                if not any(str(fd.readlink()) in inodes
                           for fd in (process / "fd").iterdir()):
                    continue
                owners.append(process)
            except OSError:
                continue
        if len(owners) != 1 or (owners[0] / "exe").resolve() != selected_exe:
            return False
        actual = (owners[0] / "cmdline").read_bytes().decode().split("\0")
        wanted_profiles = profile_args(command[1:])
        actual_profiles = profile_args(actual[1:])
        for mode in ("--guest", "--incognito", "--private-window"):
            if bool(wanted_profiles.get(mode)) != bool(actual_profiles.get(mode)):
                return False
                                                                         
                                                                         
        return actual_profiles == wanted_profiles
    except (OSError, ValueError):
        return False


def _try_switch_open_tab(query: str, *, url: str = "",
                         browser: str = "") -> str | None:
    words = _query_words(query)
    if not words:
        return None
    if not browser:
        return None
    prof = requested_profile(query)
    port, pages = _cdp_pages()
    if port is None or not pages:
        return None
    best, top = None, 0
    owners = {}
    for t in pages:
        if url:
            expected_host = urllib.parse.urlparse(url).hostname
            if (not expected_host or
                    urllib.parse.urlparse(t.get("url") or "").hostname
                    != expected_host):
                continue
        target_port = int(t.get("_cdp_port") or port)
        if target_port not in owners:
            owners[target_port] = _cdp_owner_matches(target_port, browser)
        if not owners[target_port]:
            continue
        sc = _tab_score(words, t, profile=prof)
        if sc > top:
            best, top = t, sc
    if best is None:
        return None
    target_port = int(best.get("_cdp_port") or port)
    try:
        _cdp_get(target_port, "/json/activate/" + str(best["id"]))
    except OSError:
        return None
    title = best.get("title", "")
    _focus_browser(title, profile=prof, browser=browser)
    host = urllib.parse.urlparse(best.get("url") or "").hostname or ""
    return f"SWITCHED tab {title!r} -> {host}"


def tab(query: str) -> str:
    words = _query_words(query)
    prof = requested_profile(query)
    port, pages = _cdp_pages()
    if port is None:
        return ("SKIP (no browser debug port on 127.0.0.1; "
                "open the tab by clicking it)")
    best, top = None, 0
    for t in pages:                                                       
        sc = _tab_score(words, t, profile=prof)
        if sc > top:
            best, top = t, sc
    if best is None:
                                                                       
        return f"SKIP (no open tab matches {query!r})"
    target_port = int(best.get("_cdp_port") or port)
    try:
        _cdp_get(target_port, "/json/activate/" + str(best["id"]))
    except OSError as e:
        return f"SKIP (could not activate tab: {e})"
    title = best.get("title", "")
    if prof:
        _focus_browser(title, profile=prof)
    else:
        _focus_browser(title)
    host = urllib.parse.urlparse(best.get("url") or "").hostname or ""
    return f"SWITCHED tab {title!r} -> {host}"


def close(classname: str) -> str:
    from .. import platform
    down = _wm_down()
    if down:
        return down
    if platform._try(platform.close_cmds(classname)):
        return f"CLOSED {classname or 'active window'}"
    return f"SKIP (nothing closed for {classname!r})"


def workspace(n: str) -> str:
    from .. import platform
                                                                       
    m = re.search(r"\d+", str(n))
    if not m:
        return f"SKIP (workspace {n!r} has no number)"
    num = int(m.group())
    down = _wm_down()
    if down:
        return down
    cmds = platform.workspace_cmds(num)
    if not cmds:
        return (f"SKIP (workspace {num} unsupported — "
                f"{platform.missing_deps_hint()})")
    platform._try(cmds)
    return f"WORKSPACE {num}"


_SIDES = {"left": "left", "right": "right", "up": "up", "above": "up",
          "top": "up", "down": "down", "below": "down", "bottom": "down"}


def _logical(m: dict) -> tuple:
    s = float(m.get("scale") or 1.0) or 1.0
    return (m.get("x", 0), m.get("y", 0),
            m.get("width", 0) / s, m.get("height", 0) / s)


def _target_monitor(arg: str, mons: list, cur: dict):
    words = re.findall(r"[a-z0-9-]+", (arg or "").lower())
    by_name = {str(m.get("name", "")).lower(): m for m in mons}
    for w in words:
        if w in by_name and by_name[w] is not cur:
            return by_name[w]
    side = next((_SIDES[w] for w in words if w in _SIDES), None)
    others = [m for m in mons if m.get("id") != cur.get("id")]
    if not others:
        return None
    if side is None:
        ids = sorted(m.get("id", 0) for m in mons)
        nxt = ids[(ids.index(cur.get("id", 0)) + 1) % len(ids)]
        return next(m for m in mons if m.get("id") == nxt)
    cx, cy, cw, ch = _logical(cur)
    fits = []
    for m in others:
        x, y, w, h = _logical(m)
        if side == "right" and x >= cx + cw - 1:
            fits.append((x - (cx + cw), m))
        elif side == "left" and x + w <= cx + 1:
            fits.append((cx - (x + w), m))
        elif side == "down" and y >= cy + ch - 1:
            fits.append((y - (cy + ch), m))
        elif side == "up" and y + h <= cy + 1:
            fits.append((cy - (y + h), m))
    return min(fits, key=lambda t: t[0])[1] if fits else None


def move_window(arg: str) -> str:
    from .. import platform
    down = _wm_down()
    if down:
        return down
    if not platform.uses_hypr():
        return "SKIP (moving a window between monitors needs Hyprland)"
    try:
        win = hypr.query("activewindow")
        mons = hypr.query("monitors")
    except hypr.HyprError:
        return "ERROR tool_failed (hypr_unavailable)"
    if not isinstance(win, dict) or not win.get("address"):
        return "SKIP (no focused window to move)"
    mons = mons if isinstance(mons, list) else []
    cur = next((m for m in mons if m.get("id") == win.get("monitor")), None)
    if cur is None:
        return "SKIP (could not tell which monitor the window is on)"
    target = _target_monitor(arg, mons, cur)
    if target is None:
        return (f"SKIP (no monitor {arg!r} of {cur.get('name')})"
                if len(mons) > 1 else "SKIP (only one monitor)")
    platform._try([hypr.LuaCmd(hypr.move_window_monitor(target["name"]))])
    now = next((c for c in clients()
                if c.get("address") == win["address"]), None)
    cls = win.get("class") or "window"
    if now is not None and now.get("monitor") == target.get("id"):
        return f"MOVED {cls} -> {target['name']}"
    return f"FAILED (the {cls} window is still on {cur.get('name')})"


def clients() -> list:
    try:
        clients = hypr.query("clients")
    except hypr.HyprError:
        return []
    return clients if isinstance(clients, list) else []
