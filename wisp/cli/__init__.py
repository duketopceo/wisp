import sys

from . import registry, strings, output              
from .registry import CliError, Flags, extract_globals              

_LOADED = False


def load_groups():
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    from . import (agents, browser, core, cua, diagnose,              
                   diagnostics, dictate, learning, note, proof, scribble,
                   settings, settings_window, share)
                                                                          
                                                                           
    registry.SECTIONS[:] = [
        ("Daemon", ["daemon", "status", "stop", "interrupt", "trigger",
                    "watch", "choice", "tui", "note"]),
        ("Diagnose", ["doctor", "health", "latency", "spend", "binds",
                      "onboard", "trace", "captures", "whatsnew",
                      "bugreport"]),
        ("Pointer and notifications", ["cua", "notify", "scribble"]),
        ("Agents, learning and sharing",
         ["task", "memory", "dictate", "suggest", "label", "context",
          "routine", "learn", "eval", "skills", "export", "import"]),
                                                                        
                                                                         
        ("Settings", ["settings", "config", "theme", "connect", "sync",
                      "completion"]),
    ]


def _verbs(group):
    return {p.split(" ", 1)[1] for p in registry.commands()
            if p.startswith(group + " ")}


def _grp(group, default, bare=None):
    def fn(rest):
        if not rest:
            return [group, bare or default]
        if rest[0] in _verbs(group) or rest[0] in ("-h", "--help"):
            return [group] + rest
        return [group, default] + rest
    return fn


def _label(rest):
    return ["eval"] if not rest else _grp("label", "set")(rest)


def _to(*tokens):
    return lambda rest: list(tokens) + rest


def _theme(rest):
    if not rest:
        return ["theme", "show"]
    if rest[0] in _verbs("theme") or rest[0] in ("-h", "--help"):
        return ["theme"] + rest
    if rest[0] == "--check":
        return ["theme", "check"] + rest[1:]
    if rest[0] == "--css":
        return ["theme", "css"] + rest[1:]
    return ["theme", "set"] + rest


def _agents(rest):
    if not rest:
        return ["task", "list"]
    if rest[0] == "run":
        return ["task", "run", "--routine"] + rest[1:]
    if rest[0] in _verbs("task") or rest[0] in ("-h", "--help"):
        return ["task"] + rest
    return ["task", "run", "--routine"] + rest


def _connect(rest):
    if not rest or rest[0] == "--list":
        return ["connect", "list"] + rest[1:]
    if rest[0] in _verbs("connect") or rest[0] in ("-h", "--help"):
        return ["connect"] + rest
    return ["connect", "add"] + rest


ALIASES = {
    "daemon": _grp("daemon", "run"),
    "install": _to("daemon", "install"),
    "update": _to("daemon", "update"),
    "harness": _to("daemon", "harness"),
    "subscribe": _to("watch"),
    "label": _label,
    "tasks": _to("task", "list"),
    "task_status": _to("task", "status"),
    "task_cancel": _to("task", "cancel"),
    "agent": _to("task", "run"),
    "agents": _agents,
    "scribble": _grp("scribble", "set"),
    "memory": _grp("memory", "edit"),
    "memory-write": _to("memory", "write"),
    "suggestions": _to("suggest", "list"),
    "fails": _to("learn", "fails"),
    "learn": _grp("learn", "fails"),
    "tele": _to("trace", "digest"),
    "trace": _grp("trace", "show"),
    "skills": _grp("skills", "list"),
    "config": _grp("config", "show"),
    "theme": _theme,
    "connect": _connect,
    "dictate": _grp("dictate", "correct", "list"),
    "dictate-correct": _to("dictate", "correct"),
    "models": _to("health"),
}
                                                                
LEGACY_RENDER = frozenset({"models", "connect"})


def main(argv=None, host=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    rest, flags = extract_globals(argv)
    if not rest:
        rest = ["status"]
    first = rest[0]
    legacy = first in LEGACY_RENDER
    if first in ALIASES:
        rest = ALIASES[first](rest[1:])
    return registry.run(rest, flags, host, legacy)


from . import completion
