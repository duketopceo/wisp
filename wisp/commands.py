"""Streaming line-per-command parser for the act loop's DSL output mode.

The model may answer with one command per line:

    pointer   click X Y [left|right|middle] [xN]  double X Y
              drag X1 Y1 X2 Y2  scroll X Y DX DY
    keyboard  type "text"  press KEY[+KEY]  hold KEY  release [KEY]
    element   press #N  type #N "text"  focus #N
    other     wait MS  inspect X Y W H  open "app|url"  say "text"
              done "summary"  point X Y ["label"]  circle X Y [R]
              arrow X1 Y1 X2 Y2

`brain.chat_stream` calls `on_delta` with the ACCUMULATED text, so a
`LineParser` keeps the length it has consumed, diffs each new accumulated
string against it, and turns every complete line into a `Command` once.
Items land on a thread-safe queue that the loop thread drains; the
callback only parses and enqueues, it never executes anything, so a slow
action cannot stall the SSE read.

A reply is capped at MAX_COMMANDS commands. A line that does not parse
(or arrives past the cap) becomes `Rejected`, whose `feedback` reads
`Rejected: <line> (<why>)`, and costs only that line. A stream with no
content at all yields one `EmptyReply` from `finish`.
"""
import queue
import re
import threading
from dataclasses import dataclass, field

from .act_guards import norm_key

MAX_COMMANDS = 6
MAX_WAIT_MS = 10000
MAX_REPEAT = 5
_MAX_COORD = 100000

_BUTTONS = ("left", "right", "middle")
_NUM = re.compile(r"^-?\d+(?:\.\d+)?$")
_ELREF = re.compile(r"^#(\d+)$")
_KEY = re.compile(r"^[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*$")
_REPEAT = re.compile(r"^[xX](\d+)$")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}

VERBS = ("click", "double", "drag", "scroll", "type", "press", "hold",
         "release", "focus", "wait", "inspect", "open", "say", "done",
         "point", "circle", "arrow")


@dataclass(frozen=True)
class Command:
    verb: str          # press_el / type_el / focus_el for `#N` forms
    args: dict
    raw: str           # the source line, stripped

    def __repr__(self):
        return f"Command({self.verb} {self.args})"


@dataclass(frozen=True)
class Rejected:
    line: str
    why: str

    @property
    def feedback(self) -> str:
        return f"Rejected: {self.line} ({self.why})"


@dataclass(frozen=True)
class EmptyReply:
    """The stream ended with no content: nothing to run, nothing rejected."""


class _Bad(Exception):
    pass


def _tokens(line: str) -> list:
    """[(is_quoted, text)]; double quotes with \\n \\t \\r \\" \\\\ escapes."""
    out, i, end = [], 0, len(line)
    while i < end:
        ch = line[i]
        if ch.isspace():
            i += 1
        elif ch == '"':
            i += 1
            buf = []
            while True:
                if i >= end:
                    raise _Bad("unterminated quote")
                c = line[i]
                if c == "\\" and i + 1 < end:
                    nxt = line[i + 1]
                    buf.append(_ESCAPES.get(nxt, "\\" + nxt))
                    i += 2
                elif c == '"':
                    i += 1
                    break
                else:
                    buf.append(c)
                    i += 1
            out.append((True, "".join(buf)))
        else:
            j = i
            while j < end and not line[j].isspace():
                j += 1
            out.append((False, line[i:j]))
            i = j
    return out


def _num(tok, name, *, minimum=0, maximum=_MAX_COORD):
    quoted, text = tok
    if quoted or not _NUM.match(text):
        raise _Bad(f"{name} must be a number, got {text!r}")
    v = int(round(float(text)))
    if v < minimum or v > maximum:
        raise _Bad(f"{name} out of range ({minimum} to {maximum})")
    return v


def _bare(toks):
    return [t for q, t in toks] if not any(q for q, _ in toks) else None


def _need(toks, n, what):
    if len(toks) != n or any(q for q, _ in toks):
        raise _Bad(f"needs {what}")


def _only_quoted(toks, verb):
    if len(toks) != 1 or not toks[0][0]:
        raise _Bad(f"{verb} needs one quoted string")
    return toks[0][1]


def _key(text):
    if not _KEY.match(text):
        raise _Bad(f"bad key {text!r}")
    return norm_key(text)


def _el(text):
    m = _ELREF.match(text)
    if not m:
        raise _Bad(f"bad element ref {text!r} (use #N)")
    return int(m.group(1))


def _rest_text(rest, toks, verb, required):
    """say/done: a quoted string, or the bare remainder of the line."""
    if any(q for q, _ in toks):
        text = _only_quoted(toks, verb)
    else:
        text = rest.strip()
    if required and not text:
        raise _Bad(f"{verb} needs text")
    return text


def parse_line(line: str):
    """One stripped line -> Command, or raise _Bad(why)."""
    verb_word, _, rest = line.partition(" ")
    verb = verb_word.lower()
    if verb not in VERBS:
        raise _Bad(f"unknown verb {verb_word!r}")
    toks = _tokens(rest)
    if verb == "click":
        if len(toks) < 2:
            raise _Bad("click needs X Y")
        args = {"x": _num(toks[0], "x"), "y": _num(toks[1], "y"),
                "button": "left", "count": 1}
        for q, t in toks[2:]:
            m = _REPEAT.match(t) if not q else None
            if m:
                args["count"] = int(m.group(1))
                if not 1 <= args["count"] <= MAX_REPEAT:
                    raise _Bad(f"repeat count must be 1 to {MAX_REPEAT}")
            elif not q and t.lower() in _BUTTONS:
                args["button"] = t.lower()
            else:
                raise _Bad(f"unknown button or option {t!r}")
        return verb, args
    if verb == "double":
        _need(toks, 2, "X Y")
        return verb, {"x": _num(toks[0], "x"), "y": _num(toks[1], "y")}
    if verb == "drag":
        _need(toks, 4, "X1 Y1 X2 Y2")
        return verb, {"x1": _num(toks[0], "x1"), "y1": _num(toks[1], "y1"),
                      "x2": _num(toks[2], "x2"), "y2": _num(toks[3], "y2")}
    if verb == "scroll":
        _need(toks, 4, "X Y DX DY")
        lim = dict(minimum=-_MAX_COORD)
        return verb, {"x": _num(toks[0], "x"), "y": _num(toks[1], "y"),
                      "dx": _num(toks[2], "dx", **lim),
                      "dy": _num(toks[3], "dy", **lim)}
    if verb == "type":
        if toks and not toks[0][0] and toks[0][1].startswith("#"):
            if len(toks) != 2 or not toks[1][0]:
                raise _Bad('type #N needs a quoted string')
            return "type_el", {"el": _el(toks[0][1]), "text": toks[1][1]}
        return verb, {"text": _only_quoted(toks, "type")}
    if verb == "press":
        if not toks or len(toks) > 1 or toks[0][0]:
            raise _Bad("press needs a key")
        t = toks[0][1]
        if t.startswith("#"):
            return "press_el", {"el": _el(t)}
        return verb, {"key": _key(t)}
    if verb == "hold":
        _need(toks, 1, "a key")
        return verb, {"key": _key(toks[0][1])}
    if verb == "release":
        if not toks:
            return verb, {"key": ""}
        _need(toks, 1, "a key")
        return verb, {"key": _key(toks[0][1])}
    if verb == "focus":
        if len(toks) != 1 or toks[0][0] or not toks[0][1].startswith("#"):
            raise _Bad("focus needs an element ref like #4")
        return "focus_el", {"el": _el(toks[0][1])}
    if verb == "wait":
        _need(toks, 1, "MS")
        q, t = toks[0]
        if q or not _NUM.match(t):
            raise _Bad("wait must be a number of ms")
        ms = int(round(float(t)))
        if not 0 <= ms <= MAX_WAIT_MS:
            raise _Bad(f"wait must be 0 to {MAX_WAIT_MS} ms")
        return verb, {"ms": ms}
    if verb == "inspect":
        _need(toks, 4, "X Y W H")
        return verb, {"x": _num(toks[0], "x"), "y": _num(toks[1], "y"),
                      "w": _num(toks[2], "w", minimum=1),
                      "h": _num(toks[3], "h", minimum=1)}
    if verb == "open":
        return verb, {"target": _only_quoted(toks, "open")}
    if verb == "say":
        return verb, {"text": _rest_text(rest, toks, "say", True)}
    if verb == "done":
        return verb, {"summary": _rest_text(rest, toks, "done", False)}
    if verb == "point":
        if len(toks) not in (2, 3):
            raise _Bad('point needs X Y ["label"]')
        args = {"x": _num(toks[0], "x"), "y": _num(toks[1], "y"), "label": ""}
        if len(toks) == 3:
            if not toks[2][0]:
                raise _Bad("point label must be quoted")
            args["label"] = toks[2][1]
        return verb, args
    if verb == "circle":
        if len(toks) not in (2, 3):
            raise _Bad("circle needs X Y [R]")
        return verb, {"x": _num(toks[0], "x"), "y": _num(toks[1], "y"),
                      "r": _num(toks[2], "r", minimum=1) if len(toks) == 3
                      else 40}
    # arrow
    _need(toks, 4, "X1 Y1 X2 Y2")
    return verb, {"x1": _num(toks[0], "x1"), "y1": _num(toks[1], "y1"),
                  "x2": _num(toks[2], "x2"), "y2": _num(toks[3], "y2")}


@dataclass
class LineParser:
    """Feed accumulated text; each complete line is parsed exactly once.

    `feed(text)` returns the items found in this call and also queues
    them on `self.queue`. `finish(text=None)` flushes a final unterminated
    line and adds `EmptyReply` for a stream with no content. All methods
    are safe to call from the stream thread while another thread drains.
    """
    max_commands: int = MAX_COMMANDS
    queue: "queue.Queue" = field(default_factory=queue.Queue)
    _seen: str = field(default="", repr=False)
    _buf: str = field(default="", repr=False)
    _commands: int = field(default=0, repr=False)
    _content: bool = field(default=False, repr=False)
    _broken: bool = field(default=False, repr=False)
    _in_fence: bool = field(default=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def feed(self, accumulated: str) -> list:
        with self._lock:
            return self._feed(accumulated or "")

    def finish(self, accumulated: str | None = None) -> list:
        with self._lock:
            out = self._feed(accumulated) if accumulated is not None else []
            if self._buf.strip() and not self._broken:
                line, self._buf = self._buf, ""
                out.extend(self._line(line))
            self._buf = ""
            if not self._content and not out and not self._broken:
                item = EmptyReply()
                self.queue.put(item)
                out.append(item)
            return out

    def drain(self) -> list:
        """Everything queued right now, without blocking."""
        out = []
        while True:
            try:
                out.append(self.queue.get_nowait())
            except queue.Empty:
                return out

    def _feed(self, acc: str) -> list:
        if self._broken:
            return []
        if not acc.startswith(self._seen):
            # a stream only ever grows; anything else may replay commands
            self._broken = True
            item = Rejected("<stream>", "reply text changed mid-stream; "
                            "ignoring the rest")
            self.queue.put(item)
            return [item]
        self._buf += acc[len(self._seen):]
        self._seen = acc
        out = []
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            out.extend(self._line(line))
        return out

    def _line(self, raw: str) -> list:
        line = raw.strip()
        if line.startswith("```"):
            self._in_fence = not self._in_fence
            return []
        if not line:
            return []
        self._content = True
        try:
            verb, args = parse_line(line)
            if self._commands >= self.max_commands:
                raise _Bad(f"at most {self.max_commands} commands per reply")
            item = Command(verb, args, line)
            self._commands += 1
        except _Bad as e:
            item = Rejected(line, str(e))
        self.queue.put(item)
        return [item]
