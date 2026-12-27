"""Let v3 read web pages: one Chromium start flag, added and removed on request.

Wisp writes its own marker line above the flag, so `disable` removes only what
Wisp added and puts the file back byte for byte. Wisp never restarts a browser.
"""
import os
import pathlib
import shlex
import stat
import tempfile
from dataclasses import dataclass

FLAG = "--force-renderer-accessibility"
FLAGS_FILE = "chromium-flags.conf"
COST = ("Chromium will do extra work for every page, and any program running "
        "as you that uses accessibility will be able to read page text. "
        "Restart the browser for the change to apply.")

_MARK = b"# added by wisp for page proof"
_PLAIN = _MARK + b"\n"
_BROKE_LINE = _MARK + b" (after a new line break)\n"
_NEW_FILE = _MARK + b" (in a new file)\n"
_MARKS = (_PLAIN, _BROKE_LINE, _NEW_FILE)
_NEW_MODE = 0o644


@dataclass(frozen=True)
class Result:
    ok: bool
    on: bool
    changed: bool
    path: str
    message: str


def flags_path(env=None) -> pathlib.Path:
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or ""
    if not os.path.isabs(base):
        base = os.path.join(env.get("HOME") or os.path.expanduser("~"),
                            ".config")
    return pathlib.Path(base) / FLAGS_FILE


def _load(path):
    target = path.resolve()
    try:
        mode = stat.S_IMODE(target.stat().st_mode)
    except FileNotFoundError:
        return target, None, _NEW_MODE
    return target, target.read_bytes(), mode


def _is_set(data) -> bool:
    text = (data or b"").decode("utf-8", errors="surrogateescape")
    kept = "\n".join(x for x in text.split("\n")
                     if x.strip() and not x.startswith("#"))
    return any(t == FLAG or t.startswith(FLAG + "=")
               for t in shlex.split(kept, comments=True))


def _write(target, data, mode) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".wisp-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    finally:
        pathlib.Path(tmp).unlink(missing_ok=True)


def _failed(path, why, on=False) -> Result:
    return Result(False, on, False, str(path),
                  f"Could not use {FLAGS_FILE}: {why}. Nothing was changed.")


def _our_block(lines):
    flag = FLAG.encode() + b"\n"
    for i in range(len(lines) - 1):
        if lines[i] in _MARKS and lines[i + 1] in (flag, FLAG.encode()):
            return i
    return None


def status(env=None) -> Result:
    path = flags_path(env)
    try:
        _target, data, _mode = _load(path)
        on = _is_set(data)
    except (OSError, RuntimeError, ValueError) as e:
        return _failed(path, e)
    message = (f"The browser flag is set in {FLAGS_FILE}. A browser that was "
               "already running must be restarted to use it." if on else
               f"The browser flag is not set in {FLAGS_FILE}. A browser that "
               "was already running keeps its old setting until restarted.")
    return Result(True, on, False, str(path), message)


def enable(env=None) -> Result:
    path = flags_path(env)
    try:
        target, data, mode = _load(path)
        if _is_set(data):
            return Result(True, True, False, str(path),
                          f"The browser flag was already set in {FLAGS_FILE}. "
                          "Restart the browser if it was running before that.")
        if not mode & 0o222:
            return _failed(path, "the file is read-only")
        if data is None:
            head, mark = b"", _NEW_FILE
        elif data and not data.endswith(b"\n"):
            head, mark = data + b"\n", _BROKE_LINE
        else:
            head, mark = data, _PLAIN
        _write(target, head + mark + FLAG.encode() + b"\n", mode)
    except (OSError, RuntimeError, ValueError) as e:
        return _failed(path, e)
    return Result(True, True, True, str(path),
                  f"Added the browser flag to {FLAGS_FILE}. Restart the "
                  "browser to use it.")


def disable(env=None) -> Result:
    path = flags_path(env)
    try:
        target, data, mode = _load(path)
        lines = (data or b"").splitlines(keepends=True)
        at = _our_block(lines)
        if at is None:
            on = _is_set(data)
            return Result(True, on, False, str(path),
                          f"Wisp did not add the flag in {FLAGS_FILE}, so it "
                          "was left alone." if on else
                          f"The browser flag is not set in {FLAGS_FILE}.")
        if not mode & 0o222:
            return _failed(path, "the file is read-only", on=True)
        head, tail = b"".join(lines[:at]), b"".join(lines[at + 2:])
        if lines[at] == _BROKE_LINE and not tail:
            head = head.removesuffix(b"\n")
        rest = head + tail
        on = _is_set(rest)
        if lines[at] == _NEW_FILE and not rest:
            target.unlink()
        else:
            _write(target, rest, mode)
    except (OSError, RuntimeError, ValueError) as e:
        return _failed(path, e)
    note = ("Another line still sets it." if on else
            "Restart the browser to stop using it.")
    return Result(True, on, True, str(path),
                  f"Removed Wisp's browser flag from {FLAGS_FILE}. {note}")
