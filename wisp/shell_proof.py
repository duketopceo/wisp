"""The shell's report on a command Wisp submitted (proof in terminals).

Wisp leaves a request just before it submits a line. The hook in
assets/shell/wisp-proof.bash answers it with the exit statuses of that command
and a hash of its text, never the text or its output. Everything lives in a
directory under $XDG_RUNTIME_DIR that only the user can read. Every doubt is
"no request" or "no answer", which Wisp reports as unproven.

`enable`, `disable` and `status` add, remove and show the one line in
~/.bashrc that loads the hook.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import re
import secrets
import shlex
import stat
import subprocess
import tempfile
import time
from dataclasses import dataclass

DIR_NAME = "wisp-proof"
FRESH_S = 30
WAIT_S = 2.0
POLL_S = 0.05
HOOK = pathlib.Path(__file__).resolve().parent.parent\
    / "assets" / "shell" / "wisp-proof.bash"
MARK = "# wisp-proof"
_ADDED_NEWLINE = " (added newline)"
_CREATED = " (created file)"
_SUFFIXES = ("req", "run", "ans")
_TERMINALS = re.compile(
    r"^(foot|footclient|alacritty|kitty|(com\.mitchellh\.)?ghostty|u?xterm"
    r"|(org\.wezfurlong\.)?wezterm(-gui)?|(org\.kde\.)?konsole|st(-256color)?"
    r"|(org\.gnome\.)?(terminal|console|ptyxis)|gnome-terminal(-server)?|kgx"
    r"|ptyxis|xfce4-terminal|(com\.gexperts\.)?tilix|terminator|u?rxvt|rio"
    r"|contour|hyper|dev\.warp\.warp|warp|org\.omarchy\.[\w.-]+"
    r"|tui\.[\w.-]+)$", re.I)


@dataclass(frozen=True)
class Proc:
    comm: str
    ppid: int
    pgrp: int
    tty: int
    tpgid: int
    start: str


@dataclass(frozen=True)
class Shell:
    pid: int
    start: str


@dataclass(frozen=True)
class Request:
    id: str
    shell: Shell
    line: str
    folder: pathlib.Path

    def path(self, suffix: str) -> pathlib.Path:
        return self.folder / f"{self.shell.pid}.{suffix}"


@dataclass(frozen=True)
class Answer:
    statuses: tuple
    digest: str
    flag: str


def digest(line: str) -> str:
    return hashlib.sha256(line.encode("utf-8", "surrogateescape")).hexdigest()


def directory(env=None) -> pathlib.Path | None:
    base = (os.environ if env is None else env).get("XDG_RUNTIME_DIR")
    return pathlib.Path(base) / DIR_NAME if base else None


def _private(folder) -> bool:
    try:
        info = os.lstat(folder)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()\
        and not info.st_mode & 0o077


def proc_stat(pid, proc="/proc") -> Proc | None:
    try:
        text = pathlib.Path(proc, str(pid), "stat").read_text(
            errors="replace")
        head, _, tail = text.rpartition(")")
        f = tail.split()
        return Proc(head.partition("(")[2], int(f[1]), int(f[2]), int(f[4]),
                    int(f[5]), f[19])
    except (OSError, ValueError, IndexError):
        return None


def _terminals(pid: int, proc="/proc") -> dict:
    """The terminal devices below a window's process, with their members."""
    try:
        names = os.listdir(proc)
    except OSError:
        return {}
    table = {int(n): got for n in names if n.isdigit()
             for got in (proc_stat(n, proc),) if got}
    if pid not in table:
        return {}
    kids: dict = {}
    for n, p in table.items():
        kids.setdefault(p.ppid, []).append(n)
    seen, todo, out = {pid}, list(kids.get(pid, ())), {}
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        todo.extend(kids.get(n, ()))
        tty = table[n].tty
        if tty and tty != table[pid].tty:
            out.setdefault(tty, {})[n] = table[n]
    return out


def is_terminal(app: str) -> bool:
    """A terminal app by its window class. A child terminal device alone does
    not count: an editor keeps one while its terminal panel is open."""
    return bool(_TERMINALS.match(str(app or "")))


def _marker(folder, pid: int):
    try:
        kind, start = (folder / f"{pid}.hook").read_text().split()
    except (OSError, ValueError, UnicodeError):
        return None
    return kind, start


def find(pid, env=None, proc="/proc") -> Shell | None:
    """The one shell, waiting at its prompt with the hook, in this window."""
    folder = directory(env)
    if not pid or folder is None or not _private(folder):
        return None
    ttys = _terminals(int(pid), proc)
    if len(ttys) != 1:
        return None
    members = next(iter(ttys.values()))
    front = {p.tpgid for p in members.values()}
    if len(front) != 1:
        return None
    leader = front.pop()
    found = members.get(leader)
    if found is None or found.pgrp != leader:
        return None
    marker = _marker(folder, leader)
    if marker is None or marker[1] != found.start:
        return None
    if marker[0] == "bash" and found.comm == "bash"\
            or marker[0] == "rsh" and found.comm.startswith("python"):
        return Shell(leader, found.start)
    return None


def _write(path: pathlib.Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".new-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        pathlib.Path(tmp).unlink(missing_ok=True)
        raise


def _clear(folder, pid) -> None:
    for suffix in _SUFFIXES:
        (folder / f"{pid}.{suffix}").unlink(missing_ok=True)


def ask(shell: Shell, line: str, env=None) -> Request | None:
    folder = directory(env)
    if folder is None or not _private(folder) or not line.strip()\
            or "\n" in line or "\r" in line:
        return None
    req = Request(secrets.token_hex(16), shell, line, folder)
    try:
        _clear(folder, shell.pid)
        _write(req.path("req"), f"{req.id}\n{int(time.time())}\n")
    except OSError:
        return None
    return req


def _lines(path) -> list:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return []


def _parse(rows: list, rid: str) -> Answer | None:
    got = dict(r.split(" ", 1) for r in rows if " " in r)
    if len(rows) != 4 or got.get("id") != rid:
        return None
    statuses = got.get("status", "").split()
    if not statuses or not all(x.isdigit() for x in statuses)\
            or "hash" not in got or "flag" not in got:
        return None
    return Answer(tuple(map(int, statuses)), got["hash"], got["flag"])


def read(req: Request, wait: float = WAIT_S, proc="/proc",
         sleep=time.sleep, clock=time.monotonic) -> tuple:
    """("ok", Answer), or ("running" | "gone" | "missing" | "stale", None)."""
    if not _private(req.folder):
        return "missing", None
    end = clock() + wait
    while True:
        rows = _lines(req.path("ans"))
        if rows:
            answer = _parse(rows, req.id)
            return ("ok", answer) if answer else ("stale", None)
        now = proc_stat(req.shell.pid, proc)
        if now is None or now.start != req.shell.start:
            return "gone", None
        if clock() >= end:
            break
        sleep(POLL_S)
    running = _lines(req.path("run"))[:1] == [req.id]
    return ("running" if running else "missing"), None


def close(req: Request) -> None:
    """Remove what this request left, unless a newer one took its place."""
    try:
        for suffix in _SUFFIXES:
            if _lines(req.path(suffix))[:1] in ([req.id], [f"id {req.id}"]):
                req.path(suffix).unlink(missing_ok=True)
    except OSError:
        pass


class Scripted:
    """The hook's side for a shell written in Python (the gauntlet's rsh)."""

    def __init__(self, env=None, pid=None, proc="/proc"):
        self.pid = pid or os.getpid()
        self.folder = directory(env)
        self.on = False
        me = proc_stat(self.pid, proc)
        if self.folder is None or me is None:
            return
        try:
            self.folder.mkdir(mode=0o700, exist_ok=True)
            if not _private(self.folder):
                return
            _write(self.folder / f"{self.pid}.hook", f"rsh {me.start}\n")
        except OSError:
            return
        self.on = True

    def _path(self, suffix):
        return self.folder / f"{self.pid}.{suffix}"

    def start(self) -> None:
        if not self.on:
            return
        try:
            self._path("ans").unlink(missing_ok=True)
            self._path("run").unlink(missing_ok=True)
            rows = _lines(self._path("req"))
            if len(rows) == 2 and rows[1].isdigit()\
                    and abs(time.time() - int(rows[1])) <= FRESH_S:
                os.replace(self._path("req"), self._path("run"))
            else:
                self._path("req").unlink(missing_ok=True)
        except OSError:
            pass

    def prompt(self, status=None, line: str = "") -> None:
        if not self.on:
            return
        try:
            rid = _lines(self._path("run"))[:1]
            if rid and status is not None:
                _write(self._path("ans"), f"id {rid[0]}\nstatus {int(status)}"
                       f"\nhash {digest(line)}\nflag -\n")
                self._path("run").unlink(missing_ok=True)
            self._path("req").unlink(missing_ok=True)
        except OSError:
            pass


def _bashrc() -> pathlib.Path:
    return pathlib.Path.home() / ".bashrc"


def _line(extra: str = "") -> str:
    path = shlex.quote(str(HOOK))
    return f"[ -f {path} ] && . {path} {MARK}{extra}"


def _ours(row: str) -> bool:
    body = row.rstrip("\n")
    for extra in ("", _ADDED_NEWLINE, _CREATED):
        if body.endswith(MARK + extra):
            return body.startswith("[ -f ") and HOOK.name in body
    return False


def _load(path) -> str | None:
    try:
        return path.read_bytes().decode("utf-8", "surrogateescape")
    except FileNotFoundError:
        return None


def _save(path: pathlib.Path, text: str) -> None:
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(prefix=".wisp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8", "surrogateescape"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        pathlib.Path(tmp).unlink(missing_ok=True)
        raise


def _check_shell() -> None:
    shell = os.environ.get("SHELL", "")
    if os.path.basename(shell) != "bash":
        raise ValueError("Shell proof needs bash as your login shell; "
                         f"yours is {os.path.basename(shell) or 'unknown'}. "
                         "Nothing was changed.")
    try:
        r = subprocess.run(
            [shell, "--norc", "--noprofile", "-c",
             'printf "%s %s" "${BASH_VERSINFO[0]}" "${BASH_VERSINFO[1]}"'],
            capture_output=True, text=True, timeout=10)
        version = tuple(int(x) for x in r.stdout.split())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        version = ()
    if version < (5, 1):
        raise ValueError("Shell proof needs bash 5.1 or later. Nothing was "
                         "changed.")


def enabled() -> bool:
    text = _load(_bashrc())
    return text is not None and any(map(_ours, text.splitlines(True)))


def status() -> str:
    if enabled():
        return (f"shell proof is on: {_bashrc()} loads the hook. Shells "
                "opened before it was turned on do not have it.")
    return "shell proof is off."


def enable() -> str:
    _check_shell()
    if not HOOK.is_file():
        raise ValueError("The hook file is missing from this install. "
                         "Nothing was changed.")
    if enabled():
        rows = (_load(_bashrc()) or "").splitlines()
        if any(r.startswith(_line()) for r in rows):
            return status()
        disable()
    path = pathlib.Path(os.path.realpath(_bashrc()))
    text = _load(path)
    if text is None:
        new = _line(_CREATED) + "\n"
    elif text and not text.endswith("\n"):
        new = text + "\n" + _line(_ADDED_NEWLINE) + "\n"
    else:
        new = text + _line() + "\n"
    _save(path, new)
    return (f"shell proof is on: added one line to {_bashrc()}. Open a new "
            "terminal for it to take effect. Put it after your prompt setup "
            "if you add more to that file.")


def disable() -> str:
    if not enabled():
        return "shell proof is off; nothing was changed."
    path = pathlib.Path(os.path.realpath(_bashrc()))
    rows = (_load(path) or "").splitlines(True)
    out: list = []
    created = False
    for i, row in enumerate(rows):
        if not _ours(row):
            out.append(row)
            continue
        body = row.rstrip("\n")
        created = created or body.endswith(_CREATED)
        if body.endswith(_ADDED_NEWLINE) and i == len(rows) - 1 and out:
            out[-1] = out[-1].removesuffix("\n")
    text = "".join(out)
    if created and not text and not _bashrc().is_symlink():
        path.unlink()
    else:
        _save(path, text)
    return f"shell proof is off: removed its line from {_bashrc()}."
