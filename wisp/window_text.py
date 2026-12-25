import dataclasses
import os
import shutil
import subprocess
import tempfile
import time

TEXT_BUDGET_S = 0.3
OCR_BUDGET_S = 0.7
MAX_CHARS = 6000
LINE_CAP = 1000

ATSPI, CUA, OCR, NONE = "atspi", "cua", "ocr", "none"


@dataclasses.dataclass(frozen=True)
class Result:
    text: str
    source: str
    elapsed: float
    partial: bool = False
    fixed: str = ""
    terminal: str = ""
    field: bool = False


def clipped(parts, cap: int = MAX_CHARS, line_cap: int = LINE_CAP) -> bool:
    lines = {" ".join(x.split()) for p in parts for x in str(p).splitlines()}
    lines.discard("")
    return sum(len(x) + 1 for x in lines) - 1 > cap\
        or any(len(x) > line_cap for x in lines)


def tidy(parts, cap: int = MAX_CHARS, line_cap: int = LINE_CAP) -> str:
    seen, lines = set(), []
    for p in parts:
        for line in str(p).splitlines():
            line = " ".join(line.split())
            if not line or line in seen:
                continue
            seen.add(line)
            lines.append(line[:line_cap])
    return "\n".join(lines)[:cap]


def _sensitive(cfg, win) -> bool:
    from . import cua_safety
    win = dict(win or {})
    win["app"] = str(win.get("app") or win.get("class") or "").lower()
    try:
        return bool(cua_safety.capture_blocked(cfg, window=win)
                    or cua_safety.sensitive_surface(cfg, window=win))
    except Exception:
        return True                                           


def _default_tree():
    from . import elementtree
    return elementtree.default_tree()


def _default_cua(win) -> str:
    from . import blank
    return blank.window_text(win)


def _default_capture(win):
    from . import platform
    geo = platform.active_geometry()
    fd, path = tempfile.mkstemp(prefix="wisp-wt-", suffix=".png")
    os.close(fd)
    cmd = platform.window_screenshot_cmd(path, geo)
    if cmd:
        try:
            r = subprocess.run(cmd, capture_output=True,
                               timeout=OCR_BUDGET_S)
            if r.returncode == 0 and os.path.getsize(path) > 0:
                return path
        except (OSError, subprocess.SubprocessError):
            pass
    _remove(path)
    return None


def _remove(path) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def _tesseract(path) -> str:
    try:
        r = subprocess.run(["tesseract", str(path), "stdout"],
                           capture_output=True, text=True,
                           timeout=OCR_BUDGET_S)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def _read_tree(tree_factory, cap: int, line_cap: int) -> tuple:
    try:
        tree = tree_factory()
        if tree.state()[0] != "ok":                             
            return "", False, {}
        texts = tree.texts()
        extra = {
            "fixed": tidy(getattr(tree, "fixed_texts", list)(), cap, line_cap),
            "terminal": tidy(getattr(tree, "terminal_texts", list)(), cap,
                             line_cap),
            "field": bool(getattr(tree, "has_field", False))}
        return (tidy(texts, cap, line_cap),
                clipped(texts, cap, line_cap)
                or bool(getattr(tree, "truncated", False)),
                extra)
    except Exception:
        return "", False, {}


def collect(cfg=None, *, window=None, tree=None, cua=None, capture=None,
            ocr=None, which=shutil.which, clock=time.monotonic,
            cap: int = MAX_CHARS, line_cap: int = LINE_CAP) -> Result:
    cfg = cfg or {}
    t0 = clock()

    def done(text="", source=NONE, partial=True, **extra) -> Result:
        return Result(text, source if text else NONE, clock() - t0,
                      bool(text) and partial, **extra)

    if window is None:
        try:
            from . import platform
            window = platform.active_window() or {}
        except Exception:
            window = {}
    if _sensitive(cfg, window):
        return done()

    text, partial, extra = _read_tree(tree or _default_tree, cap, line_cap)
    if clock() - t0 > TEXT_BUDGET_S:
        return done()
    if text:
        return done(text, ATSPI, partial, **extra)

    try:
        text = tidy([(cua or _default_cua)(window)])
    except Exception:
        text = ""
    if clock() - t0 > TEXT_BUDGET_S:
        return done()
    if text:
        return done(text, CUA)

    if ocr is None:
        if not which("tesseract"):
            return done()
        ocr = _tesseract
    cap = capture or (lambda: _default_capture(window))
    t1 = clock()
    path = None
    try:
        path = cap()
        text = tidy([ocr(path)]) if path else ""
    except Exception:
        text = ""
    finally:
        if path and capture is None:
            _remove(path)
    if clock() - t1 > OCR_BUDGET_S:
        return done()
    return done(text, OCR)
