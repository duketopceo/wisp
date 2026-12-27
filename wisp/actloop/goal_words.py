"""What the user's words allow a check to prove.

Code reads the goal, not a model. Every rule only narrows what counts.
"""
from __future__ import annotations

import re
import shlex
import unicodedata
from dataclasses import dataclass


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I | re.M)


OPENS = _rx(r"\b(open|launch|start|load|go|goto|visit|navigate|focus|bring"
            r"|switch(?!\s+(?:on|off)\b))\b")
SHOWS = _rx(r"\bshow\b")
ACTS = _rx(r"\b(send|save|submit|post|publish|reply|pay|buy|purchase|run"
           r"|execute|play)\b|^\s*(email|message|text)\b")
CLOSES = _rx(r"\b(close|quit|exit)\b")
THIS_WINDOW = _rx(r"\b(this|that|the current)\s+(window|one|document|tab)\b"
                  r"|\b(close|quit|exit)\s+(it|this|that)\b")
_OFF = _rx(r"\bdisable\b|\b(turn|switch)\b.*\boff\b")
_ON = _rx(r"\benable\b|\b(turn|switch)\b.*\bon\b")
_VIEW = _rx(
    r"^(please\s+)?(scroll|expand|collapse|zoom)\b"
    r"|^(please\s+)?(show|hide|toggle)\b.*\b(panel|menu|sidebar|side bar"
    r"|toolbar)\b"
    r"|^(please\s+)?(go|navigate)\s+(back|forward)\b"
    r"|^(please\s+)?((go|skip)\s+to\s+the\s+)?(next|previous)\b(?!\s*up\b)"
    r"|^(please\s+)?(back|forward)\b(?!\s*up\b)")
_JOINED = _rx(r"[,;&+]|\b(and|then|also|plus)\b|[.!?]\s+\S")
_LABEL = _rx(r"\b(turn|switch)\s+(on|off)\b|\b(enable|disable|activate"
             r"|deactivate)\b")
_SUBMIT = frozenset(
    "add save ok okay submit send search go create apply done confirm post "
    "publish reply continue enter run insert update".split())
_OUTCOMES = (
    "delete|remove|send|save|submit|post|publish|reply|pay|buy|purchase|add|"
    "create|make|write|type|enter|install|uninstall|open|run|launch|start|"
    "rename|move|copy|paste|download|upload|email|message|book|order|cancel|"
    "archive|turn|enable|disable|mute|unmute|set|change|update|accept|"
    "decline|sign|log|share|print|search|find|select|check|uncheck|tick|"
    "untick|play|stop|pause|clear|empty|reset|apply|confirm|approve|join|"
    "leave|follow|unfollow|like|mark|subscribe|unsubscribe|checkout|agree|"
    "allow|block|report|rate|vote|pin")
_CHANGES = _rx(rf"\b({_OUTCOMES})\b")
_ENDS = _rx(rf"\b({_OUTCOMES}|close|quit|exit)\b")
_OPEN_VERBS = frozenset({"open", "launch", "start"})
_TOGGLE_VERBS = frozenset({"turn", "enable", "disable"})
_STOP = frozenset(_OUTCOMES.split("|")) | frozenset(
    "the and for from with into onto this that these those its your please "
    "show hide check turn switch open launch start load goto visit navigate "
    "focus bring close quit exit execute window app off new get put all "
    "a an to of in on up go at by is it my me i hey can you could would now "
    "wisp".split())
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def _clauses(goal: str) -> list:
    return [x.strip() for x in goal.split("\n") if x.strip()]


def view_only(goal: str) -> bool:
    return not _ENDS.search(goal) and all(
        _VIEW.search(x) and not _JOINED.search(x) for x in _clauses(goal))


def submit_like(name: str) -> bool:
    words = re.findall(r"\w+", name.casefold())
    return 0 < len(words) <= 3 and words[0] in _SUBMIT\
        and words[1:2] not in (["back"], ["forward"])


def closes_only(goal: str) -> bool:
    return bool(CLOSES.search(goal)) and not _CHANGES.search(goal)


def _words(text: str) -> set:
    found = re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())
    return {w for w in found if w not in _STOP}


def shares(name: str, goal: str) -> bool:
    mine, theirs = ({w for w in _words(x)
                     if len(w) >= (2 if _CJK.search(w) else 3)}
                    for x in (name, goal))
    return bool(mine & theirs) or any(
        a in b or b in a for a in mine for b in theirs
        if _CJK.search(a) and _CJK.search(b))


def covers(window: str, goal: str) -> bool:
    """Whether the window's title or app has every word the goal names."""
    wanted = _words(goal)
    have = _words(window)
    return bool(wanted) and all(
        w in have or _CJK.search(w) and any(w in h or h in w for h in have
                                            if _CJK.search(h))
        for w in wanted)


def already_met(goal: str, named: list, window: str) -> bool:
    """Whether checks that hold with nothing done answer this goal.

    Only open or switch-to goals and on or off goals ever qualify.
    named is (kind, text or element name) for each check.
    """
    off, on = bool(_OFF.search(goal)), bool(_ON.search(goal))
    opens = not (off or on) and bool(OPENS.search(goal))
    if off == on and not opens:
        return False
    verbs = {m.group(1).casefold() for m in _ENDS.finditer(goal)}
    if verbs - (_OPEN_VERBS if opens else _TOGGLE_VERBS)\
            or any(_JOINED.search(x) for x in _clauses(goal)):
        return False
    related = [(k, n.casefold()) for k, n in named
               if k != "gone" and shares(n, goal)
               and not (k == "shows" and _LABEL.search(n))]
    if off:
        return any(k == "off" or k == "shows"
                   and re.search(r"\b(off|disabled)\b", n)
                   for k, n in related)
    if on:
        return any(k == "selected" or k == "shows"
                   and re.search(r"\b(on|enabled)\b", n) for k, n in related)
    return covers(window, goal) and any(k != "off" for k, _ in related)


@dataclass(frozen=True)
class _Program:
    """One program: the words that ask for it and the flags it may carry."""

    asked: re.Pattern
    does: frozenset
    flags: str = ""


def _program(asked: str, does: str, flags: str = "") -> _Program:
    return _Program(_rx(asked), frozenset(does.split()), flags)


_SEE = r"\b(read|show|print|display|view|see|get)\b|\bwhat(?:'s| is) in\b"
_FIRST = r"\b(first|top|beginning|start|head)\b"
_LAST = r"\b(last|bottom|end|tail)\b"
_FOLDER = r"\b(folder|directory|dir)\b"
# Written from what each program does with these flags, never from test cases.
_PROGRAMS = {
    "rm": _program(r"\b(delete|remove|erase)\b", "delete", "rRdv"),
    "rmdir": _program(r"\b(delete|remove)\b", "delete", "v"),
    "mkdir": _program(r"\b(make|create)\b", "make", "pv"),
    "touch": _program(r"\b(make|create|touch)\b", "make"),
    "cp": _program(r"\b(copy|duplicate)\b", "copy", "rRapv"),
    "mv": _program(r"\b(move|rename)\b", "move", "v"),
    "ln": _program(r"\blink\b", "link", "sv"),
    "wc": _program(r"\bcount\b|\bhow many\b", "count show", "lwcm"),
    "cat": _program(rf"{_SEE}|\bcontents\b", "read show", "nbA"),
    "head": _program(_FIRST, "read show", "nc"),
    "tail": _program(_LAST, "read show", "nc"),
    "ls": _program(r"\blist\b.*\b(files?|folders?|directory|directories"
                   r"|contents)\b|\b(show|see|view|display|print)\b.*\b(files"
                   r"|folders|directories|contents)\b|\bwhat(?:'s| is) in\b",
                   "list show", "1aAlhRrtSdF"),
    "grep": _program(r"\b(search|find|locate|grep)\b|\blook for\b|\blines?\b"
                     r".*\b(containing|with|matching|mentioning)\b",
                     "search show count", "inrRwcEFHsl"),
    "find": _program(r"\b(find|search|locate)\b", "search show list"),
    "pwd": _program(r"\bwhere (am i|are we)\b|\b(show|print|display|get"
                    r"|what(?:'s| is))( me)? (the |my )?(current|working"
                    r"|present)( working)? (directory|folder)\b|\b(which|what)"
                    r" (directory|folder) (am i|are we|is this)\b", "show",
                    "LP"),
    "date": _program(r"\b(today'?s|current) (date|time)\b|\bwhat (date|time"
                     r"|day)\b|\bwhat(?:'s| is) (the )?(date|time|day)\b"
                     r"|\b(show|print|display) (me )?(the )?(date|time)\b",
                     "show"),
    "whoami": _program(r"\bwho am i\b|\bcurrent user\b|\bmy user ?name\b",
                       "show"),
    "sort": _program(r"\bsort\b", "sort show", "rnuf"),
}
_ACTIONS = {w: w for w in (
    "add append apply approve archive cancel checkout close compress confirm "
    "decline disable download edit email enable extract follow install join "
    "avoid prevent recover restore stop undo "
    "kill launch leave mute open paste pay post publish purchase quit reply "
    "replace save send share sort submit subscribe uninstall unmute unzip "
    "update upload vote write zip").split()}
_ACTIONS.update({
    "delete": "delete", "remove": "delete", "erase": "delete",
    "make": "make", "create": "make", "count": "count", "list": "list",
    "read": "read", "show": "show", "print": "show", "display": "show",
    "view": "show", "see": "show", "search": "search", "find": "search",
    "locate": "search", "grep": "search", "copy": "copy",
    "duplicate": "copy", "move": "move", "rename": "move", "link": "link"})
_NEVER = frozenset(
    "echo printf true false : test [ yes sleep eval exec command builtin env "
    "sudo doas time nohup xargs watch timeout nice bash sh zsh fish source . "
    "alias type which help man if then while for until case".split())
# Program names that are also English: naming one takes "run <name>".
_PLAIN_WORDS = frozenset(
    "at bc cal cat clear comm cut date dd df du expand file find fold free "
    "head host id install join kill last less link look make man mount more "
    "nice open paste patch ps read sort split tail time top touch w wait "
    "watch who".split())
_NUMBERS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen "
    "twenty".split())}
_NUMBERS.update({w: 10 * i for i, w in enumerate(
    "thirty forty fifty sixty seventy eighty ninety".split(), 3)})
_NUMBERS.update(hundred=100, thousand=1000, dozen=12)
_UNITS = (("lines", "l"), ("words", "w"), ("characters", "cm"),
          ("chars", "cm"), ("bytes", "c"))
_CONDITION = _rx(r"\b(not|never|no|without|except|unless|if|only|instead|keep"
                 r"|don't|dont|doesn't|but|explain)\b|\bhow (do|to|would|can)\b"
                 r"|\bwhat does\b")
_SEVERAL = _rx(r"[,;&+]|\b(and|then|also|plus|both|twice|another)\b"
               r"|[.!?]\s+\S")
_EVERY = _rx(r"\b(all|every|each)\b")
_INSIDE = _rx(r"\b(lines?|words?|text|characters?|page|part|section)\b")
_PLACE = _rx(r"\b(?:in|from|inside|into|under|of|to)\s+(?:(?:the|my|a|an|this"
             r"|that)\s+)?([^\s,;]+)")
_SOUGHT = r"\s+(?:(?:the|a|an|word|string|text|term|phrase)\s+)*([^\s,;]+)"
# Saying where to type is not part of the task.
_TERMINAL = _rx(r"\b(in|using|with|from|on) (the |a |my )?(terminal|shell"
                r"|console|command line)\b,?")
_FILLER = frozenset(
    "a an the in of to on for and or with from file files folder folders "
    "directory terminal shell console current present working this that it "
    "my here please line lines word words".split())
_CHANGERS = frozenset("rm rmdir cp mv mkdir touch ln".split())
# A feeder may only pass its input on whole.
_FEEDER_FLAGS = {"cat": "", "grep": "inrRwEF", "sort": "rnf", "ls": "1"}
_HIDES = re.compile(r"[;&<>`$(){}#\\*?\[\]!~\r\n]|\|\|")
_QUOTED = re.compile(r"(?<!\w)([\"'`])(.+?)\1(?!\w)")
_CALLED = _rx(r"\b(?:called|named)\s+(\S+)")
_FILE = re.compile(r"/|^\.[\w-]|[\w)-]\.[A-Za-z][A-Za-z0-9]{0,7}$")

NOT_FITTING = "succeeded, but I cannot tell it is the command you asked for"


def _bare(word: str) -> str:
    return word.lstrip("\"'`(").rstrip("\"'`),.:;!?")


def _path(word: str) -> str:
    while word.startswith("./") and len(word) > 2:
        word = word[2:]
    return word.rstrip("/") or word


def _segments(line: str) -> list | None:
    if _HIDES.search(line):
        return None
    try:
        lex = shlex.shlex(line, posix=True, punctuation_chars="|")
        lex.whitespace_split = True
        lex.commenters = ""
        tokens = list(lex)
    except ValueError:
        return None
    out: list = [[]]
    for token in tokens:
        if token == "|":
            out.append([])
        else:
            out[-1].append(token)
    return out if all(out) else None


def _named(program: str, goal: str) -> bool:
    name = re.escape(program)
    if program in _PLAIN_WORDS:
        return bool(re.search(
            rf"\b(run|execute|type|enter)\s+(the\s+)?(command\s+)?"
            rf"[\"'`]?{name}(?![\w.-])", goal, re.I))
    return any(_bare(w).casefold() == program.casefold() for w in goal.split())


def _split_args(program: str, args: list) -> tuple | None:
    """(flag letters, operands, numbers), or None for a flag not allowed."""
    flags, operands, numbers = set(), [], []
    spec, rest = _PROGRAMS[program], list(args)
    while rest:
        arg = rest.pop(0)
        if program == "find" and arg in ("-name", "-iname", "-type") and rest:
            value = rest.pop(0)
            if arg == "-type":
                if value not in ("f", "d"):
                    return None
            else:
                operands.append(value)
        elif program == "date" and arg.startswith("+"):
            continue
        elif program in ("head", "tail") and re.fullmatch(r"-\d+", arg):
            numbers.append(int(arg[1:]))
        elif program in ("head", "tail")\
                and re.fullmatch(r"-[nc]\d*", arg):
            value = arg[2:] or (rest.pop(0) if rest else "")
            if not value.isdigit():
                return None
            flags.add(arg[1])
            numbers.append(int(value))
        elif arg.startswith("-") and len(arg) > 1:
            if any(c not in spec.flags for c in arg[1:]):
                return None
            flags.update(arg[1:])
        else:
            operands.append(arg)
    return flags, operands, numbers


def _asked_things(goal: str) -> tuple:
    """(file and folder names, numbers, the rest of the words)."""
    names = [m.group(2) for m in _QUOTED.finditer(goal)]
    names += [_bare(m.group(1)) for m in _CALLED.finditer(goal)
              if m.group(1)[:1] not in "\"'`"]
    words = []
    for raw in _QUOTED.sub(" ", goal).split():
        word = _bare(raw)
        if _FILE.search(word):
            names.append(word)
        else:
            words.append(word)
    text = " ".join(words).casefold()
    numbers = [int(x) for x in re.findall(r"(?<![\w.])\d+(?![\w.])", text)]
    numbers += [_NUMBERS[w] for w in re.findall(r"[a-z]+", text)
                if w in _NUMBERS]
    if re.search(r"\b(first|last)\s+line\b", text):
        numbers.append(1)
    return {_path(x) for x in names if x}, set(numbers), text


def _grounded(operand: str, goal: str, names: set, loose: bool) -> bool:
    """Whether the request names this argument."""
    op = _path(operand)
    if op in names:
        return True
    if not op:
        return False
    if op.casefold() in _FILLER:
        return False
    said = {_path(_bare(w)) for w in goal.split()}
    if loose:
        said = {w.casefold() for w in said}
        op = op.casefold()
    if op in said:
        return True
    if " " in op:
        return bool(re.search(rf"(?<!\w){re.escape(op)}(?!\w)", goal))
    stem = op.rpartition(".")[0]
    return not any(_FILE.search(n) for n in names) and len(stem) > 2\
        and stem in said


def _noun_fits(program: str, text: str, names: set) -> bool:
    folder = bool(re.search(_FOLDER, text))
    file = bool(re.search(r"\bfiles?\b", text))
    if program == "mkdir":
        return folder
    if program == "rmdir":
        return folder and not file
    if program == "touch":
        return file or not folder and any("." in n for n in names)
    return True


def _several(goal: str, names: set) -> bool:
    """Whether the request joins more than a list of the names it gives."""
    words = [("NAME" if _path(_bare(w)) in names else w)
             + ("," if w.endswith(",") else "") for w in goal.split()]
    listed = re.sub(r"NAME,?(\s+(and\s+)?NAME,?)+", "NAME", " ".join(words))
    return bool(_SEVERAL.search(listed))


def _places_kept(text: str, tokens: set) -> bool:
    """Whether every place the request names is in the command."""
    said = {t.casefold() for t in tokens}
    for match in _PLACE.finditer(text):
        word = _bare(match.group(1))
        if word and not word.isdigit() and word not in _FILLER\
                and word not in _NUMBERS and _path(word) not in said:
            return False
    return True


def _sought(goal: str) -> set:
    """The words the request gives as the thing to search for."""
    found = {m.group(2) for m in _QUOTED.finditer(goal)}
    for verbs in ("for|containing|matching|mentioning|with",
                  "find|grep|locate|search"):
        got = [_bare(x) for x in re.findall(rf"\b(?:{verbs}){_SOUGHT}", goal,
                                            re.I)]
        if got:
            return found | set(got)
    return found


def _units_fit(program: str, flags: set, text: str, fed_by_ls: bool) -> bool:
    said = [ok for word, ok in _UNITS if re.search(rf"\b{word}\b", text)]
    counting = re.search(r"\bcount\b|\bhow many\b", text)
    if program == "wc" and counting:
        if not said:
            return fed_by_ls and flags == {"l"}\
                and bool(re.search(r"\b(files|folders|items)\b", text))
        return all(flags <= set(ok) for ok in said)
    if program == "grep" and counting:
        return "c" in flags and not re.search(r"\b(words|characters|chars"
                                              r"|bytes)\b", text)
    if program in ("head", "tail") and "c" in flags:
        return bool(re.search(r"\b(bytes|characters|chars)\b", text))
    return True


def command_misfit(line: str, goal: str) -> str:
    """Why this successful command does not show the request was done, or "".

    The kind of program must match what was asked, or the request names the
    program; every name and number must match both ways.
    """
    segments = _segments(line)
    if segments is None:
        return "used shell syntax that can hide a failure"
    goal = unicodedata.normalize("NFC", goal)
    goal = "\n".join(dict.fromkeys(_clauses(_TERMINAL.sub(" ", goal))))
    names, numbers, text = _asked_things(goal)
    if _CONDITION.search(text):
        return f"{NOT_FITTING}: the request sets a condition or says no"
    if _several(goal, names):
        return f"{NOT_FITTING}: the request asks for more than one thing"
    tokens = {_path(t) for segment in segments for t in segment[1:]}
    if not _places_kept(goal.casefold(), tokens):
        return f"{NOT_FITTING}: it does not use the place you named"
    fed_by_ls = any(s[0] == "ls" for s in segments[:-1])
    covered, used_numbers = set(), set()
    for i, (program, *args) in enumerate(segments):
        last = i == len(segments) - 1
        if program in _NEVER or not re.fullmatch(r"[\w.+-]+", program):
            return "only prints, tests or wraps, so it proves no task"
        spec = _PROGRAMS.get(program)
        named = _named(program, goal)
        if spec is None:
            said = {_bare(w) for w in goal.split()}
            if not named or any(a not in said for a in args):
                return f"{NOT_FITTING}: it was not named, with its arguments"
            used_numbers |= {int(a) for a in args if a.isdigit()}
            continue
        parts = _split_args(program, args)
        if parts is None:
            return f"{NOT_FITTING}: it has an option I cannot vouch for"
        flags, operands, counts = parts
        feeder = not last and program in _FEEDER_FLAGS
        if feeder and not flags <= set(_FEEDER_FLAGS[program]):
            return f"{NOT_FITTING}: part of the pipeline changes the input"
        if program in _CHANGERS and (_EVERY.search(text)
                                     or _INSIDE.search(text)):
            return f"{NOT_FITTING}: it acts on whole files, one at a time"
        if program == "cat" and not feeder and _INSIDE.search(text)\
                and not re.search(r"\bcount\b|\bhow many\b", text):
            return f"{NOT_FITTING}: it shows more than was asked for"
        if program == "grep" and (not operands or (_path(operands[0]).casefold()
                                  not in {x.casefold() for x in _sought(goal)})):
            return f"{NOT_FITTING}: it searches for something else"
        if not (feeder or last or named):
            return f"{NOT_FITTING}: part of the pipeline drops output"
        if not feeder:
            if not (named or spec.asked.search(text)):
                return f"{NOT_FITTING}: {program} is another kind of task"
            if not (named or _noun_fits(program, text, names)):
                return f"{NOT_FITTING}: file and folder do not match"
            if program in ("cat", "ls") and not named\
                    and re.search(rf"\b(first|top|last|bottom)\b", text):
                return f"{NOT_FITTING}: it shows more than was asked for"
            if not _units_fit(program, flags, text, fed_by_ls):
                return f"{NOT_FITTING}: it counts something else"
            covered |= spec.does
            if program == "grep" and "c" not in flags:
                covered.discard("count")
        for operand in operands:
            if operand == "." and program in ("ls", "find", "grep"):
                continue
            if not _grounded(operand, goal, names, "i" in flags):
                return f"{NOT_FITTING}: it names something you did not"
        used_numbers |= set(counts)
        used_numbers |= {int(x) for x in operands if x.isdigit()}
    if any(n not in tokens for n in names):
        return f"{NOT_FITTING}: a name in your request is not in it"
    if used_numbers != numbers:
        return f"{NOT_FITTING}: the numbers do not match"
    for word in re.findall(r"[a-z]+", text):
        does = _ACTIONS.get(word)
        if does and does not in covered and word not in tokens:
            return f'{NOT_FITTING}: it does not "{word}"'
    return ""
