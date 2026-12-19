import os
import re
import shlex

from . import config, policy, tools

                                                                
_INERT_EXTS = {".md", ".markdown", ".txt", ".rst", ".csv", ".log", ".png",
               ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf"}
                                                                         
_EXEC_MARK = "<approved-command>"
_BUILD_NAMES = {"conftest.py", "package.json", "makefile", "pyproject.toml",
                "setup.py", "setup.cfg", "tox.ini", "noxfile.py",
                "opencode.json"}
_BUILD_PARTS = (".git/hooks/", ".opencode/")
                                                                   
_CONFIG_NAMES = {"opencode.json"}

_CRED = re.compile(
    r"auth\.json|(^|[/\s'\"=])\.env\b|\.ori(/|$|\s|'|\")"
    r"|\.local/share/keyrings", re.I)
_BINARIES = {"secret-tool", "omaseal"}
_LOGIN = {"login", "signin", "logout"}
                                                                        
                                                                           
_UNPARSEABLE = ("|", ";", "&", "`", "$", ">", "<", "\n", "{", "*", "?", "[")

                                                        
_READ_CMDS = {"ls", "cat", "head", "tail", "wc", "grep", "rg", "pwd",
              "tree", "stat", "file", "diff", "which", "echo"}
_GIT_READ = {"status", "diff", "log", "show", "blame", "branch"}
_GIT_BRANCH_READ = {"-a", "-r", "--list", "-v", "-vv", "--all", "--remotes"}
                                                                        
                   
_RISKY_FLAGS = {
    "git": {"--output", "-o", "--ext-diff", "--textconv"},
    "rg": {"--pre", "--pre-glob"},
    "grep": {"--file", "-f"},
    "tree": {"-o"},
    "find": {"-fprint", "-fprint0", "-fprintf", "-fls", "-ok", "-okdir"},
    "pytest": {"-p", "-c", "--rootdir", "--confcutdir", "--import-mode",
               "--override-ini", "-o", "--basetemp"},
}
                                                                
_BUILD_CMDS = {
    "pytest": None, "ruff": {"check"}, "mypy": None, "flake8": None,
    "tsc": None, "eslint": None, "pyflakes": None,
    "make": {"test", "build", "check", "lint", "all"},
    "npm": {"test", "t"}, "pnpm": {"test"}, "yarn": {"test"},
    "cargo": {"build", "test", "check", "clippy"},
    "go": {"build", "test", "vet"},
}
_PY = {"python", "python3"}
_PY_MODS = {"pytest", "unittest", "py_compile", "compileall"}
_NPM_RUN = {"test", "build", "lint", "check"}


def _under(path: str, root: str | None) -> bool:
    if not root:
        return False
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def _norm(p: str, cwd: str) -> str:
    return os.path.realpath(os.path.join(cwd, os.path.expanduser(p)))


def _paths(tc: dict, raw: dict) -> list[str]:
    out = [str(loc["path"]) for loc in tc.get("locations") or []
           if isinstance(loc, dict) and isinstance(loc.get("path"), str)]
    for k in ("filePath", "path", "file_path", "filepath"):
        if isinstance(raw.get(k), str):
            out.append(raw[k])
    return out


def _is_build_file(path: str) -> bool:
    if path == _EXEC_MARK:
        return True
    low = path.replace(os.sep, "/").lower()
    base = low.rsplit("/", 1)[-1]
    if (base in _BUILD_NAMES
            or any(p in low + "/" if p.endswith("/") else p in low
                   for p in _BUILD_PARTS)):
        return True
    return os.path.splitext(base)[1] not in _INERT_EXTS


def _is_config(path: str) -> bool:
    low = path.replace(os.sep, "/").lower()
    return (low.rsplit("/", 1)[-1] in _CONFIG_NAMES
            or "/.opencode/" in low or "/.git/" in low)


def _is_build_cmd(argv: list[str]) -> bool:
    if not argv:
        return False
    a0, rest = os.path.basename(argv[0]), argv[1:]
    if a0 in _PY:
        return len(rest) >= 2 and rest[0] == "-m" and rest[1] in _PY_MODS
    if a0 not in _BUILD_CMDS:
        return False
    subs = _BUILD_CMDS[a0]
    if subs is None:
        return True
    sub = rest[0] if rest else ""
    if a0 in ("npm", "pnpm", "yarn") and sub == "run":
        return len(rest) > 1 and rest[1] in _NPM_RUN
    return sub in subs or (a0 == "make" and not rest)


def _refused(text: str, argv: list[str], paths: list[str], cwd: str,
             out_dir: str | None, scratch: str | None = None) -> bool:
    if tools.denied(text) or _CRED.search(text):
        return True
    if any(os.path.basename(a) in _BINARIES for a in argv):
        return True
    if any(a in _LOGIN for a in argv):
        return True
    for p in paths:
        if _CRED.search(p):
            return True
        n = _norm(p, cwd)
        if _under(n, scratch):
                                                                          
                                                                      
            continue
        for d in (config.DATA_DIR, config.CFG_DIR, config.RUN_DIR):
            if _under(n, str(d)) and not _under(n, out_dir):
                return True
    return False


def _command(raw: dict) -> str | None:
    c = raw.get("command")
    if isinstance(c, list) and all(isinstance(x, str) for x in c):
        return shlex.join(c)
    return c if isinstance(c, str) else None


def _shell_class(cmd: str, cwd: str, out_dir: str | None,
                 build_dirty: bool, scratch: str | None = None) -> str:
    if any(t in cmd for t in _UNPARSEABLE):
        return "ask"
    try:
        argv = shlex.split(cmd)
    except ValueError:
        return "ask"
    if not argv or argv[0] == "sudo":
        return "ask"
    a0 = os.path.basename(argv[0])
    tool = "pytest" if a0 in _PY and argv[1:3] == ["-m", "pytest"] else a0
    risky = _RISKY_FLAGS.get(tool, set())
    for a in argv[1:]:
        flag, eq, val = a.partition("=")
        if a.startswith("-") and flag in risky:
            return "ask"
        if a.startswith("-") and not eq:
            continue
        p = val if a.startswith("-") else a
        if "/" in p or p.startswith("~") or ".." in p:
            n = _norm(p, cwd)
            if not (_under(n, cwd) or _under(n, out_dir)
                    or _under(n, scratch)):
                return "ask"
    if a0 in _READ_CMDS:
        return "allow"
    if a0 == "git" and len(argv) > 1 and argv[1] in _GIT_READ:
        if argv[1] == "branch" and not set(argv[2:]) <= _GIT_BRANCH_READ:
            return "ask"                                                  
        return "allow"
    if a0 == "find" and not {"-exec", "-delete", "-execdir"} & set(argv):
        return "allow"
    if _is_build_cmd(argv):
        return "ask" if build_dirty else "allow"
    return "ask"


def classify(tool_call, cwd: str, out_dir: str | None,
             autonomy: str = "autonomous", edited=(),
             scratch: str | None = None) -> str:
    try:
        return _classify(tool_call, cwd, out_dir, autonomy, edited, scratch)
    except Exception:
        return "ask"


def _classify(tc, cwd, out_dir, autonomy, edited, scratch=None) -> str:
    if not isinstance(tc, dict):
        return "ask"
    mode = policy.mode_of({"agent": {"autonomy": autonomy}})
    cwd = os.path.realpath(cwd)
    out_dir = os.path.realpath(out_dir) if out_dir else None
    scratch = os.path.realpath(scratch) if scratch else None
    raw = tc.get("rawInput")
    malformed = raw is not None and not isinstance(raw, dict)
    raw = raw if isinstance(raw, dict) else {}
    kind = tc.get("kind")
    cmd = _command(raw)
    title = tc.get("title") if isinstance(tc.get("title"), str) else ""
    paths = _paths(tc, raw)
    text = " ".join([cmd or title] + paths)
    try:
        argv = shlex.split(cmd) if cmd else []
    except ValueError:
        argv = (cmd or "").split()
    if _refused(text, argv, paths, cwd, out_dir, scratch):
        return "refuse"
    if mode == "always_ask" or malformed:
        return "ask"
    dirty = any(_is_build_file(p) for p in edited)

    if kind in ("read", "search"):
        return _path_class(paths, cwd, out_dir, scratch)
    if kind in ("edit", "delete", "move"):
        r = _path_class(paths, cwd, out_dir, scratch)
        if r == "allow" and mode == "guided":
            return "ask"
        if r == "allow" and any(_is_config(p) for p in paths):
            return "ask"
        return r
    if kind == "execute":
        return (_shell_class(cmd, cwd, out_dir, dirty, scratch) if cmd
                else "ask")
    if kind == "think":
        return "allow"
    return "ask"


def _path_class(paths, cwd, out_dir, scratch=None) -> str:
    if not paths:
        return "ask"
    for p in paths:
        n = _norm(p, cwd)
        if not (_under(n, cwd) or _under(n, out_dir) or _under(n, scratch)):
            return "ask"
        root = cwd if _under(n, cwd) else (
            out_dir if _under(n, out_dir) else scratch)
        rel = os.path.relpath(n, root)
        if any(part.startswith(".") and part not in (".", "..")
               for part in rel.split(os.sep)):
            return "ask"
    return "allow"


class SessionPolicy:

    def __init__(self, cwd: str, out_dir: str | None = None,
                 autonomy: str = "autonomous",
                 scratch: str | None = None):
        self.cwd = cwd
        self.out_dir = out_dir
        self.scratch = scratch
        self.autonomy = autonomy
        self.edited: set[str] = set()

    @classmethod
    def from_cfg(cls, cfg: dict | None, cwd: str,
                 out_dir: str | None = None,
                 scratch: str | None = None) -> "SessionPolicy":
        return cls(cwd, out_dir, policy.mode_of(cfg), scratch)

    def classify(self, tool_call) -> str:
        return classify(tool_call, self.cwd, self.out_dir, self.autonomy,
                        self.edited, self.scratch)

    def note_edit(self, tool_call) -> None:
        if not isinstance(tool_call, dict):
            return
        if tool_call.get("kind") == "execute":
            self.edited.add(_EXEC_MARK)
            return
        raw = tool_call.get("rawInput")
        raw = raw if isinstance(raw, dict) else {}
        paths = list(_paths(tool_call, raw))
        for p in paths:
            self.edited.add(_norm(p, os.path.realpath(self.cwd)))
                                                                         
                                                                     
        if not paths and tool_call.get("kind") not in (
                "read", "search", "think", "fetch"):
            self.edited.add(_EXEC_MARK)
