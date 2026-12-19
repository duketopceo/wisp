import os
import pathlib

from . import config

DIR_MODE = 0o700
FILE_MODE = 0o600


def open_append(path, mode: int = FILE_MODE):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT, mode)
    return os.fdopen(fd, "a")


def open_write(path, mode: int = FILE_MODE):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    return os.fdopen(fd, "w")


def text_stdin(text: str):
    import tempfile
    f = tempfile.TemporaryFile()
    f.write(text.encode("utf-8"))
    f.seek(0)
    return f


def _fix(path: pathlib.Path, mode: int) -> bool:
    try:
        if path.is_symlink():
            return False
        cur = path.stat().st_mode & 0o777
        if cur & ~mode & 0o777:
            path.chmod(cur & mode)
            return True
    except OSError:
        pass
    return False


def harden(roots=None) -> int:
    roots = roots if roots is not None else [
        config.DATA_DIR, config.CFG_DIR]
    n = 0
    for root in roots:
        if not root:
            continue
        root = pathlib.Path(root)
        if not root.is_dir() or root.is_symlink():
            continue
        n += _fix(root, DIR_MODE)
        for dirpath, dirs, files in os.walk(root, followlinks=False):
            for d in dirs:
                n += _fix(pathlib.Path(dirpath) / d, DIR_MODE)
            for f in files:
                                                                         
                                                                         
                n += _fix(pathlib.Path(dirpath) / f, FILE_MODE | 0o100)
    return n


def apply(roots=None) -> int:
    os.umask(0o077)
    for root in (roots if roots is not None
                 else [config.DATA_DIR, config.CFG_DIR]):
        if root:
            pathlib.Path(root).mkdir(parents=True, exist_ok=True,
                                     mode=DIR_MODE)
    return harden(roots)
