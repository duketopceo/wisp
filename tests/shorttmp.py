import os
import tempfile

_BASE = "/tmp" if os.name == "posix" and os.path.isdir("/tmp") else None


def mkdtemp(prefix: str = "w-") -> str:
    return tempfile.mkdtemp(prefix=prefix, dir=_BASE)


def TemporaryDirectory(prefix: str = "w-") -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix=prefix, dir=_BASE)
