"""Let v3 read web pages: one Chromium start flag, added and removed on request.

Wisp writes its own marker line above the flag, so `disable` removes only what
Wisp added and puts the file back byte for byte. Wisp never restarts a browser.
"""
import os
import pathlib
import shlex
import stat
import subprocess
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
_READERS = ("Only a Chromium that reads this file uses it; Google Chrome, "
            "Brave and Firefox do not.")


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
    # The last one wins, and the smaller modes leave out page text.
    modes = [t for t in shlex.split(kept, comments=True)
             if t.partition("=")[0] == FLAG]
    return bool(modes) and modes[-1] in (FLAG, FLAG + "=complete")


def _likely_set(data) -> bool:
    try:
        return _is_set(data)
    except ValueError:
        return any(x.strip() in (FLAG.encode(), FLAG.encode() + b"=complete")
                   for x in data.splitlines())


def _write(target, data, mode) -> None:
    if target.exists() and target.stat().st_nlink > 1:
        raise OSError("the file has a second hard link, so edit it by hand")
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
    for i in range(len(lines) - 1):
        if _mark(lines[i]) and lines[i + 1].rstrip(b"\r\n") == FLAG.encode():
            return i
    return None


def _mark(line):
    """Which marker a line is, whatever its line ending is now."""
    line = line.rstrip(b"\r\n") + b"\n"
    return line if line in _MARKS else None


def status(env=None) -> Result:
    path = flags_path(env)
    try:
        _target, data, _mode = _load(path)
        on = _is_set(data)
    except (OSError, RuntimeError, ValueError) as e:
        return _failed(path, e)
    message = (f"The browser flag is set in {FLAGS_FILE}. A browser that was "
               f"already running must be restarted to use it. {_READERS}"
               if on else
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
                  f"browser to use it. {_READERS}")


def disable(env=None) -> Result:
    path = flags_path(env)
    try:
        target, data, mode = _load(path)
        lines = (data or b"").splitlines(keepends=True)
        at = _our_block(lines)
        if at is None:
            on = _likely_set(data)
            if any(map(_mark, lines)):
                return _failed(path, "the lines Wisp added were edited, so "
                                     "remove them by hand", on)
            return Result(True, on, False, str(path),
                          f"Wisp did not add the flag in {FLAGS_FILE}, so it "
                          "was left alone." if on else
                          f"The browser flag is not set in {FLAGS_FILE}.")
        if not mode & 0o222:
            return _failed(path, "the file is read-only", on=True)
        head, tail = b"".join(lines[:at]), b"".join(lines[at + 2:])
        mark = _mark(lines[at])
        if mark == _BROKE_LINE and not tail:
            head = head.removesuffix(
                b"\r\n" if lines[at].endswith(b"\r\n") else b"\n")
        rest = head + tail
        on = _likely_set(rest)
        if mark == _NEW_FILE and not rest and not path.is_symlink():
            target.unlink()
        else:
            _write(target, rest, mode)
    except (OSError, RuntimeError, ValueError) as e:
        return _failed(path, e)
    note = ("Another line still sets it." if on else
            "Restart the browser to stop using it.")
    return Result(True, on, True, str(path),
                  f"Removed Wisp's browser flag from {FLAGS_FILE}. {note}")

def dom_observation(snapshot_id: str, dom: dict, *,
                    partial: bool = False) -> dict:
    """Build the browser observation shape consumed by wisp-proof."""
    return {
        "id": snapshot_id,
        "source": "browser",
        "partial": bool(partial),
        "title": str(dom.get("title") or ""),
        "app": "",
        "lines": [],
        "fixed": [],
        "terminal": [],
        "fields": [],
        "hidden_child_exposed": False,
        "dom": {
            "ready": bool(dom.get("ready")),
            "url": str(dom.get("url") or ""),
            "title": str(dom.get("title") or ""),
            "text": str(dom.get("text") or ""),
        },
    }


def prove_dom(dom: dict, *, snapshot_id: str, baseline: dict | None = None,
              baseline_snapshot_id: str | None = None,
              text: str | None = None, url: str | None = None,
              title: str | None = None) -> dict:
    """Verify a browser completion claim from DOM evidence only."""
    from . import proof_core
    current = dom_observation(snapshot_id, dom)
    base_obs = None
    if baseline is not None:
        if not baseline_snapshot_id:
            raise ValueError("a baseline DOM proof needs its snapshot id")
        base_obs = dom_observation(baseline_snapshot_id, baseline)
    request = {
        "snapshot_id": snapshot_id,
        "baseline_snapshot_id": baseline_snapshot_id,
        "check": {"kind": "browser_dom", "text": text, "url": url,
                  "title": title},
        "typed": [], "pending": [], "scrolled": False,
        "require_baseline": base_obs is not None,
    }
    return proof_core.verify(request, current, base_obs)
