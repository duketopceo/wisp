"""Which successful command proves a request (KTD13): whole request forms only.

Every word of the request must belong to a form, slots keep their role, and
the form lists the exact commands that do it. Anything else is unproven. Forms
come from what programs do and how people ask, never from benchmark cases.
"""
from __future__ import annotations

import itertools
import re
import shlex
import unicodedata

NOT_FITTING = "succeeded, but I cannot tell it is the command you asked for"
_SYNTAX = re.compile(r"[;&|<>`$(){}#\\*?\[\]!~\r\n]")
_PRINTS = frozenset("echo printf true false yes test [ :".split())
_STAYS = frozenset("ls cat head tail wc grep pwd date whoami mkdir touch cp "
                   "mv rm rmdir".split())
_AROUND = (r"please|for me|thanks|thank you|(?:in|using) (?:the |a |my )?"
           r"terminal")
_BEFORE = re.compile(rf"^(?:{_AROUND}|hey wisp|wisp|can you|could you|would "
                     r"you|will you|i want you to|i need you to|go ahead and)"
                     r",?\s+", re.I)
_AFTER = re.compile(rf",?\s+(?:{_AROUND})$", re.I)
_RUN = re.compile(r"(?:run|execute|type) (.+)", re.I)

_RESERVED = frozenset(
    "a an the it this that these those them one all any some everything "
    "anything nothing file files folder folders directory here there current "
    "same other another parent previous next home root main my new old first "
    "last whole entire empty contents content".split())
_NUMBERS = {w: str(i) for i, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), 1)}
_UNITS = {"lines": "-l", "words": "-w", "characters": "-m", "bytes": "-c"}
# Their text is packed, so reading, counting or searching the raw file is not
# what was asked.
_NOT_TEXT = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|od[tsp]|png|jpe?g|gif|webp"
                       r"|bmp|mp[34]|mkv|mov|avi|wav|flac|zip|tar|gz|7z|iso)$",
                       re.I)
_LOOKS_FILE = re.compile(r"/|^\.\w|\.(?=\w{0,7}$)\w*[A-Za-z]\w*$")

_ANY = r"""(?:"[^"]+"|'[^']+'|/?[\w.+@=%][\w.+@=%-]*(?:/[\w.+@=%-]+)*/?)"""
_DIR = r"(?:folder|directory)"


def _file(slot):
    """"a file called X" takes any name; otherwise X must look like a file."""
    return (rf"(?:(?:the|my) )?(?:file (?P<{slot}_called>(?:called|named) )?)?"
            rf"(?P<{slot}>{_ANY})")


_SLOTS = {
    "a": _file("a"), "b": _file("b"), "name": rf"(?P<a>{_ANY})",
    "at": rf"(?: (?:in|from|inside) (?:(?:the )?(?:current|this) {_DIR}|"
          rf"(?:the )?(?P<at>{_ANY}) {_DIR}))?",
    "to": rf" (?:(?:to|into) (?:the )?(?P<into>{_ANY}) {_DIR}|"
          rf"(?:to|as) {_file('b')})",
    "dir": _DIR, "new": r"(?:a |an )?(?:new )?", "see":
    r"(?:show|print|display|read)(?: me)?", "show": r"(?:show|print)(?: me)?",
    "n": rf"(?:(?P<n>\d{{1,4}}|{'|'.join(_NUMBERS)}) lines|line)",
    "unit": rf"(?P<unit>{'|'.join(_UNITS)})",
    "word": r"""(?:the )?(?:word|text|string) (?P<word>"[\w -]+"|'[\w -]+'|"""
            r"""[\w-]+)""",
    "quoted": r"""(?P<word>"[\w -]+"|'[\w -]+')""",
}


def _forms(*rows):
    """(pattern, commands) pairs; {x} in a pattern is a slot, in a command
    its value."""
    return tuple((re.compile(re.sub(r"\{([a-z]+)\}",
                                    lambda m: _SLOTS[m.group(1)], pattern),
                             re.I), commands.split(", "))
                 for pattern, commands in rows)


_GREP = "grep {word} {a}, grep -n {word} {a}, grep -w {word} {a}"
_HEAD = "head -n {n} {a}, head -n{n} {a}, head -{n} {a}, head {ten}"
_LS = "ls {dir}, ls -l {dir}, ls -1 {dir}, ls -a {dir}, ls -la {dir}"
_FILES = (r"(?:of )?(?:the )?files(?: here| in (?:the )?(?:current|this) {dir}"
          r"| in (?:the )?(?P<d>" + _ANY + r") {dir})?")
_FORMS = _forms(
    (r"(?:delete|remove|erase) {a}{at}", "rm {a}, rm -v {a}"),
    (r"(?:delete|remove|erase) (?:the )?{dir} (?:(?:called|named) )?{name}"
     r"{at}", "rm -r {a}, rm -R {a}, rmdir {a}"),
    (r"(?:make|create) {new}{dir} (?:called|named) {name}{at}", "mkdir {a}"),
    (r"(?:make|create) {new}(?:empty )?{b}{at}", "touch {b}"),
    (r"(?:copy|duplicate) {a}{at}{to}", "cp {a} {b}"),
    (r"move {a}{at}{to}", "mv {a} {b}"),
    (r"rename {a}{at} (?:to|as) {b}", "mv {a} {renamed}"),
    (r"(?:(?:show|display|read|cat)(?: me)?(?: (?:the )?contents of)?|what is "
     r"in|what's in) {a}{at}", "cat {a}"),
    (r"{see} (?:the )?(?:first|top) {n} (?:of|in|from) {a}{at}", _HEAD),
    (r"{see} (?:the )?(?:last|bottom) {n} (?:of|in|from) {a}{at}",
     _HEAD.replace("head", "tail")),
    (r"count (?:the )?(?:number of )?{unit} (?:in|of) {a}{at}",
     "wc {unit} {a}"),
    (r"how many {unit} (?:are )?(?:there )?in {a}{at}", "wc {unit} {a}"),
    (r"how many {unit} does {a}{at} have", "wc {unit} {a}"),
    (r"(?:search|look in) {a}{at} for {word}", _GREP),
    (r"(?:search|look in) {a}{at} for {quoted}", _GREP),
    (r"(?:search for|look for|find) {word} in {a}{at}", _GREP),
    (r"(?:search for|look for|find) {quoted} in {a}{at}", _GREP),
    (r"(?:list|show(?: me)?) " + _FILES, _LS),
    (r"(?:list|show(?: me)?) all " + _FILES,
     "ls -a {dir}, ls -A {dir}, ls -la {dir}"),
    (r"where am i|(?:{show}|what is|what's) (?:the |my )?(?:current|present|"
     r"working|present working|current working) {dir}|what {dir} am i in",
     "pwd"),
    (r"what time is it|what (?:day|date) is it(?: today)?|(?:what is|what's) "
     r"(?:the (?:current )?|today's )(?:date|time)(?: today)?|{show} the "
     r"(?:current )?(?:date|time)", "date"),
    (r"who am i|(?:{show}|what is|what's) (?:my|the current) user ?name",
     "whoami"),
)


def _values(got: dict) -> dict:
    """The possible words for each command slot; ValueError for a name that
    cannot be trusted."""
    def name(key, plain=False):
        raw = got[key]
        quoted = raw[0] in "\"'"
        value = raw[1:-1] if quoted else raw
        if value.startswith("-") or not quoted and (
                value.casefold() in _RESERVED or not (
                    plain or got.get(f"{key}_called")
                    or _LOOKS_FILE.search(value))):
            raise ValueError(value)
        return value.removeprefix("./")

    def inside(value):
        if not got.get("at"):
            return value
        if "/" in value:
            raise ValueError(value)
        return f"{name('at', True).rstrip('/')}/{value}"

    out: dict = {"{dir}": [""]}
    if got.get("d"):
        out["{dir}"] = [name("d", True).rstrip("/") + "/"]
    if got.get("a"):
        out["{a}"] = [inside(name("a", got["folder"]))]
        if got["folder"]:
            bare = out["{a}"][0].rstrip("/")
            out["{a}"] = [bare, bare + "/"]
    if got.get("into"):
        out["{b}"] = [name("into", True).rstrip("/") + "/"]
    elif got.get("b"):
        out["{b}"] = [name("b") if got.get("a") else inside(name("b"))]
    if "{a}" in out and "{b}" in out:
        folder, slash, _ = out["{a}"][0].rpartition("/")
        new = out["{b}"][0]
        out["{renamed}"] = [new if "/" in new else folder + slash + new]
    n = got.get("n")
    out["{n}"] = [_NUMBERS.get(n.casefold(), n) if n else "1"]
    out["{ten}"] = out.get("{a}", []) if out["{n}"] == ["10"] else []
    if got.get("unit"):
        out["{unit}"] = [_UNITS[got["unit"].casefold()]]
    if got.get("word"):
        word = got["word"].strip("\"'")
        if word.startswith("-"):
            raise ValueError(word)
        out["{word}"] = [word]
    return out


def _accepted(command: str, values: dict):
    """Every argv a command template stands for."""
    choices = []
    for token in command.split():
        slot = re.search(r"\{[a-z]+\}", token)
        choices.append([token] if slot is None else
                       [token.replace(slot[0], v) for v in values[slot[0]]])
    return (tuple(filter(None, x)) for x in itertools.product(*choices))


def _does(request: str, line: str, argv: tuple) -> bool:
    run = _RUN.fullmatch(request)
    if run:
        asked = run[1]
        if len(asked) > 2 and asked[0] == asked[-1] and asked[0] in "\"'`":
            asked = asked[1:-1]
        return line == asked and argv[0] not in _PRINTS
    for pattern, commands in _FORMS:
        match = pattern.fullmatch(request)
        if not match:
            continue
        folder = commands[0].startswith(("rm -r", "mkdir"))
        try:
            values = _values(dict(match.groupdict(), folder=folder))
        except ValueError:
            continue
        if commands[0].split()[0] in ("cat", "head", "tail", "wc", "grep")\
                and _NOT_TEXT.search(values["{a}"][0]):
            continue
        if any(argv in _accepted(c, values) for c in commands):
            return True
    return False


def _request(line: str) -> str:
    """The request without its closing mark and the politeness around it."""
    text = " ".join(unicodedata.normalize("NFC", line).split())
    while True:
        cut = re.sub(r"(?<=[\w\"'`])[.!?,]$", "", text)
        cut = _AFTER.sub("", _BEFORE.sub("", cut))
        if cut == text:
            return text
        text = cut


def stays(line: str) -> bool:
    """Whether this line surely leaves the shell in the same folder."""
    words = line.split()
    return bool(words) and words[0] in _STAYS and not _SYNTAX.search(line)


def command_misfit(line: str, goal: str) -> str:
    """Why this successful command does not show the request was done, or "".

    Every line of the goal (the task and the user's own words) must ask for it.
    """
    line = line.strip(" \t")
    if _SYNTAX.search(line):
        return "used shell syntax that can hide a failure"
    try:
        argv = tuple(shlex.split(line))
    except ValueError:
        argv = ()
    requests = {_request(x) for x in goal.split("\n") if x.strip()}
    if argv and requests and all(_does(r, line, argv) for r in requests):
        return ""
    return NOT_FITTING
