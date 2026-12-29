import dataclasses
import os
import shutil
import subprocess
import tempfile
import time

TEXT_BUDGET_S = 0.3
TREE_TEXT_BUDGET_S = 1.5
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
    fields: str = ""


def clipped(parts, cap: int = MAX_CHARS, line_cap: int = LINE_CAP,
            unique: bool = True) -> bool:
    lines = [" ".join(x.split()) for p in parts for x in str(p).splitlines()]
    lines = [x for x in (set(lines) if unique else lines) if x]
    return sum(len(x) + 1 for x in lines) - 1 > cap\
        or any(len(x) > line_cap for x in lines)


def tidy(parts, cap: int = MAX_CHARS, line_cap: int = LINE_CAP,
         unique: bool = True) -> str:
    seen, lines = set(), []
    for p in parts:
        for line in str(p).splitlines():
            line = " ".join(line.split())
            if not line or unique and line in seen:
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


def _text_tree():
    from . import elementtree
    return elementtree.default_tree(read_text=True,
                                    budget_s=TREE_TEXT_BUDGET_S)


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


class _Private(Exception):
    """The window may not be read, by any source."""


def _read_tree(tree_factory, cap: int, line_cap: int,
               tree_text: bool, address=None, private=None) -> tuple:
    try:
        tree = tree_factory()
        if private is not None and hasattr(tree, "refuses"):
            tree.refuses = private
        # state() walks the window, so it takes its time for every caller.
        state = tree.state()[0]
        if getattr(tree, "refused", False):
            raise _Private
        if state != "ok" or not tree_text:
            return "", False, {}
        reads_window = getattr(tree, "reads_window", None)
        if reads_window is not None and not reads_window(address):
            return "", False, {}
        # The window may have changed since the caller was allowed to read it.
        bound = getattr(tree, "bound_window", dict)()
        if bound and private is not None and private(bound):
            raise _Private
        texts = tree.texts()
        terminal = getattr(tree, "terminal_texts", list)()
        extra = {
            "fixed": tidy(getattr(tree, "fixed_texts", list)(), cap, line_cap),
            # Repeats stay, so a wrapped command keeps all its lines.
            "terminal": tidy(terminal, cap, line_cap, unique=False),
            "fields": tidy(getattr(tree, "field_texts", list)(), cap,
                           line_cap),
            "field": bool(getattr(tree, "has_field", False))}
        return (tidy(texts, cap, line_cap),
                clipped(texts, cap, line_cap)
                or clipped(terminal, cap, line_cap, unique=False)
                or bool(getattr(tree, "truncated", False)),
                extra)
    except _Private:
        raise
    except Exception:
        return "", False, {}


def collect(cfg=None, *, window=None, tree=None, cua=None, capture=None,
            ocr=None, which=shutil.which, clock=time.monotonic,
            cap: int = MAX_CHARS, line_cap: int = LINE_CAP,
            tree_text: bool = False) -> Result:
    """The focused window's words, from the first source that has any.

    Only a caller that passes tree_text gets the accessibility tree's text;
    the others go straight on to CUA and OCR.
    """
    cfg = cfg or {}
    t0 = clock()
    budget = TREE_TEXT_BUDGET_S if tree_text else TEXT_BUDGET_S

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

    factory = tree or (_text_tree if tree_text else _default_tree)
    try:
        text, partial, extra = _read_tree(factory, cap, line_cap, tree_text,
                                          window.get("address"),
                                          lambda w: _sensitive(cfg, w))
    except _Private:
        return done()
    late = clock() - t0 > budget
    if text:
        # The walk has its own deadline: a late read is kept, as partial.
        return done(text, ATSPI, partial or late, **extra)
    if late:
        return done()

    try:
        text = tidy([(cua or _default_cua)(window)])
    except Exception:
        text = ""
    if clock() - t0 > budget:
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
