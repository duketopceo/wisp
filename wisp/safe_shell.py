"""Safe shell: single read-only or create-only commands that run without
`[agent] allow_shell` and without a confirmation card.

The act loop asks for `shell` often for things that change nothing (list a
folder, read a file, check a binary) or only add something new (make a
folder). Those used to stop on "shell disabled", and the model then told the
user it could not do the task. This module classifies a command line as
`"read"`, `"create"` or `None` (not safe; the ordinary shell gate applies)
and runs a safe one itself, never through `bash -c`.

A line is safe only when all of these hold (the shape of the gauntlet's
`scripts/gauntlet/rsh`):

- one program from the allowlist, by bare name, resolved from fixed
  directories (never PATH), with only its listed short options;
- no shell syntax at all, except a leading `~` or `~/` on an argument,
  which is expanded to `$HOME` here (the only expansion);
- every path argument, after expansion and `os.path.realpath`, lies under
  `$HOME` or `/tmp`, has no dot-prefixed component below `$HOME` (so
  `~/.ssh`, `~/.config`, `~/.local/share`, browser profiles and shell
  history are out), and matches none of the credential patterns.

Anything else is not safe and goes through the normal `allow_shell` and
confirmation path, where a credential-path read is a hard stop
(`policy.hard_stop`).
"""
import fnmatch
import os
import re
import shlex
import subprocess

from . import framing

READ = ("ls", "pwd", "cat", "head", "tail", "wc", "echo", "date", "stat",
        "uname", "whoami", "grep", "which", "df", "free", "uptime",
        "hostname")
CREATE = ("mkdir", "touch")
# the only short option letters each program accepts (digits are counts,
# as in `head -5`); long options are refused, as in rsh
OPT_LETTERS = {"ls": "alhR1dFtrS", "cat": "n", "head": "nc", "tail": "nc",
               "wc": "lwcm", "echo": "n", "uname": "asrmo", "stat": "",
               "pwd": "", "date": "", "whoami": "", "mkdir": "p",
               "touch": "", "grep": "inwcvlh", "which": "", "df": "hT",
               "free": "hm", "uptime": "p", "hostname": ""}
# programs that take no operands at all (`hostname NAME` would rename)
NO_OPERANDS = ("pwd", "whoami", "hostname", "uptime", "free", "uname")
# programs whose non-option arguments are paths
PATH_ARGS = ("ls", "cat", "head", "tail", "wc", "stat", "mkdir", "touch",
             "grep", "df")
BIN_DIRS = ("/usr/bin", "/bin")
SAFE_ENV = ("LANG", "LC_ALL", "TERM")
# anything that could chain, redirect, substitute or glob, and any control
# character (a NUL would also crash realpath); `~` is handled separately
# (leading position only)
_SYNTAX = re.compile(r"[;&|<>`$*?\[\]{}()\\!\x00-\x1f\x7f]")
# file names that hold credentials wherever they sit
CREDENTIAL_NAMES = (".env", ".env.*", "*.pem", "*.key", "id_*", ".netrc",
                    ".git-credentials", "*.kdbx", "*keyring*",
                    "*credential*", "*secret*", "*password*", "*token*",
                    "*_rsa", "*_ed25519", "*.p12", "*.pfx", "*.gpg", "*.asc",
                    "*apikey*", "*api_key*", "wallet*", "*recovery*")
_ROOTS = ("/tmp",)
OUT_CAP = 200


def _home() -> str:
    return os.path.realpath(os.path.expanduser("~"))


def _expand(arg: str, home: str) -> str | None:
    """`~` or `~/x` -> under $HOME; `~user` and any other tilde -> None."""
    if arg == "~":
        return home
    if arg.startswith("~/"):
        return home + arg[1:]
    if "~" in arg:
        return None
    return arg


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def path_problem(path: str, cwd: str | None = None,
                 home: str | None = None) -> str | None:
    """Why `path` (already tilde-expanded) is not safe to touch, or None.
    Checks the realpath, so a symlink or `..` cannot reach around it."""
    home = home or _home()
    try:
        real = os.path.realpath(os.path.join(cwd or home, path))
    except (ValueError, OSError):
        return "unreadable path"
    root = next((r for r in (home, *_ROOTS) if _under(real, r)), None)
    if root is None:
        return "outside home"
    rel = os.path.relpath(real, root)
    parts = [] if rel == "." else rel.split(os.sep)
    if any(p.startswith(".") for p in parts):
        return "hidden or config path"
    # every component, so a file inside a `secrets/` folder counts too
    if any(fnmatch.fnmatch(p.lower(), pat)
           for p in parts for pat in CREDENTIAL_NAMES):
        return "credential file"
    return None


def credential_path(cmd: str) -> bool:
    """True when a shell line names a path a safe read would refuse as
    hidden or a credential store (`~/.ssh/...`, `.env`, `id_*`, …).
    `policy.hard_stop` treats such a read as a credentials hard stop.
    Unlike `check`, it reads the paths of any program (`rm ~/.ssh/id_rsa`
    too), so it does its own split instead of reusing `check`."""
    try:
        argv = shlex.split(str(cmd or ""))
    except ValueError:
        return False
    home = _home()
    for a in argv[1:]:
        if a.startswith("-"):
            continue
        p = _expand(a, home) or a
        if path_problem(p, home=home) in ("hidden or config path",
                                          "credential file"):
            return True
    return False


def check(cmd: str) -> tuple:
    """(kind, argv, why): kind is "read" or "create" with the expanded
    argv, or None with the reason the line is not safe."""
    line = str(cmd or "").strip()
    if not line:
        return None, None, "empty"
    if _SYNTAX.search(line):
        return None, None, "shell syntax"
    try:
        argv = shlex.split(line)
    except ValueError:
        return None, None, "unbalanced quotes"
    prog, args = argv[0], argv[1:]
    if "/" in prog or prog not in READ + CREATE:
        return None, None, f"{prog} is not a safe program"
    if any(not a for a in args):
        return None, None, "empty argument"
    home = _home()
    out = [prog]
    for a in args:
        e = _expand(a, home)
        if e is None:
            return None, None, "tilde form"
        if e.startswith("-") and e != "-" and prog != "date":
            if not re.fullmatch(r"-[A-Za-z0-9]+", e) or any(
                    ch not in OPT_LETTERS[prog] + "0123456789"
                    for ch in e[1:]):
                return None, None, f"option {e}"
        out.append(e)
    if prog in NO_OPERANDS and any(not a.startswith("-") for a in args):
        return None, None, f"{prog} takes no operands"
    letters = "".join(a[1:] for a in args if a.startswith("-"))
    if prog == "ls" and "a" in letters and "R" in letters:
        return None, None, "ls may not list hidden folders recursively"
    if prog == "date" and any(not a.startswith("+") for a in args):
        return None, None, "date takes only a +FORMAT"
    if prog in PATH_ARGS:
        paths = [a for a in out[1:] if not a.startswith("-")]
        if prog == "grep" and paths:
            paths = paths[1:]          # the first operand is the pattern
        if prog in CREATE and not paths:
            return None, None, "nothing to create"
        for p in paths:
            why = path_problem(p, home=home)
            if why:
                return None, None, why
    return ("create" if prog in CREATE else "read"), out, None


def classify(cmd: str) -> str | None:
    """"read", "create" or None."""
    return check(cmd)[0]


def _resolve(prog: str) -> str | None:
    for d in BIN_DIRS:
        p = os.path.join(d, prog)
        if os.access(p, os.X_OK):
            return p
    return None


def run(cmd: str, cfg: dict | None = None) -> str:
    """Run a safe line and return the `shell` tool's result text. Fails
    closed: a line that is not safe is refused, never handed to a shell.
    A create obeys `[cua] dry_run` and the kill switch, as input does."""
    kind, argv, why = check(cmd)
    if kind is None:
        return f"REFUSED (not a safe shell command: {why})"
    if kind == "create":
        from . import cua_safety
        if cua_safety.killed(cfg):
            return "REFUSED (kill switch armed)"
        if cua_safety.settings(cfg)["dry_run"]:
            return f"DRYRUN (shell {cmd})"
    exe = _resolve(argv[0])
    if exe is None:
        return f"SKIP ({argv[0]} is not installed)"
    env = {k: os.environ[k] for k in SAFE_ENV if k in os.environ}
    env["HOME"] = _home()
    try:
        r = subprocess.run([exe, *argv[1:]], cwd=_home(), env=env,
                           capture_output=True, text=True, timeout=30,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"SKIP (shell failed: {type(e).__name__})"
    out = (r.stdout or r.stderr).strip()[:OUT_CAP]
    if not out:
        return f"SHELL rc={r.returncode}"
    body, _ = framing.clean(out, OUT_CAP)
    return f"SHELL rc={r.returncode} " + framing.data_block(
        "shell", "Output of a read-only command.", body,
        source="a command on this computer")
