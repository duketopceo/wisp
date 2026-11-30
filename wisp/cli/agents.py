"""Agents and memory: task, memory, suggest, label, context."""
import argparse
import os
import base64
import binascii

from .. import config
from . import registry
from .registry import CliError, GROUPS, command, from_wisp_code
from . import strings

GROUPS["task"] = "Background agents: list, status, cancel, run"
GROUPS["memory"] = "Edit the MEMORY and USER notes"
GROUPS["suggest"] = "Suggestions mined from your activity"
GROUPS["label"] = "Label the last turn to measure routing accuracy"


def _grep_arg(p):
    p.add_argument("--grep", metavar="TEXT", default="",
                   help="only runs whose task text, name or learned line "
                        "contains TEXT (short: -g)")
    # -g is registered separately and hidden: argparse renders an aliased
    # option with a metavar differently on 3.11 and 3.13, which broke the
    # help golden across Python versions.
    p.add_argument("-g", dest="grep", metavar="TEXT", help=argparse.SUPPRESS)


@command("task list", "List background agents; --grep finds a past run by "
         "its subject or what it learned",
         ["wispd task list", "wispd task list --grep flaky"],
         {"tasks": "list"}, args=_grep_arg)
def task_list(ctx, a):
    from .. import agents
    ts = agents.tasks()
    want = (getattr(a, "grep", "") or "").strip().lower()
    rows = [{"name": n, "status": t["status"], "task": t.get("task", ""),
             "ts": t.get("ts", ""), "tail": t.get("tail") or "",
             "learned": t.get("learned") or ""}
            for n, t in sorted(ts.items(),
                               key=lambda kv: kv[1].get("ts", ""))]
    if want:
        # the point of the index: find a past run by its subject or by what
        # it worked out, not by remembering the slug
        rows = [r for r in rows
                if want in (r["task"] + " " + r["name"]).lower()
                or want in r["learned"].lower()]
    if not rows:
        return ctx.emit({"tasks": []},
                        strings.NO_TASKS if not want else "nothing matched")
    lines = []
    for r in rows:
        lines.append(f"{r['status']:<10} {r['name']:<24} {r['task'][:50]}"
                     + (f"\n{'':<36}↳ {r['learned'][:90]}"
                        if r["learned"]
                        else (f"\n{'':<36}↳ {r['tail'][:90]}"
                              if r["tail"] else "")))
    return ctx.emit({"tasks": rows}, "\n".join(lines))


def _name_arg(p):
    p.add_argument("name", nargs="?", default="", help="task name")


def _result(ctx, msg):
    r = ctx.expect_ok(ctx.send(msg))
    res = r.get("result") or ""
    return ctx.emit({"result": res}, res)


@command("task status", "Show one agent's status and last log line",
         ["wispd task status fix-bug"], {"result": "str"}, args=_name_arg)
def task_status(ctx, a):
    return _result(ctx, {"cmd": "task_status", "name": a.name})


@command("task output", "Print a background agent's log output",
         ["wispd task output fix-bug"],
         {"name": "str", "status": "str", "exit_code": "int|null",
          "output": "str"}, args=_name_arg)
def task_output(ctx, a):
    from .. import agents
    try:
        r = ctx.send({"cmd": "task_output", "name": a.name})
    except CliError as e:
        if e.code != "E_DAEMON_DOWN":
            raise
        r = agents.output(a.name)
    if not r.get("ok"):
        raise CliError("E_NOT_FOUND", f"No task named {a.name!r}.",
                       "wispd task list")
    data = {
        "name": r.get("name", a.name),
        "status": r.get("status", ""),
        "exit_code": r.get("exit_code"),
        "output": r.get("output", ""),
    }
    return ctx.emit(data, data["output"].rstrip("\n"))


@command("task artifacts", "List files in a task's output workspace",
         ["wispd task artifacts fix-bug"],
         {"name": "str", "out_dir": "str", "delivered": "bool",
          "deliverables": "list", "artifacts": "list"}, args=_name_arg)
def task_artifacts(ctx, a):
    from .. import agents
    try:
        r = ctx.send({"cmd": "task_artifacts", "name": a.name})
    except CliError as e:
        if e.code != "E_DAEMON_DOWN":
            raise
        r = agents.artifacts(a.name)
    if not r.get("ok"):
        raise CliError("E_NOT_FOUND", f"No task named {a.name!r}.",
                       "wispd task list")
    data = {
        "name": r.get("name", a.name),
        "out_dir": r.get("out_dir", ""),
        "delivered": bool(r.get("delivered", False)),
        "deliverables": list(r.get("deliverables") or []),
        "artifacts": list(r.get("artifacts") or []),
    }
    lines = []
    for d in data["deliverables"]:
        flag = f" ({d['flag_reason']})" if d.get("flagged") else ""
        lines.append(f"{d.get('status', '?'):<10} {d.get('declared', '')}{flag}")
    for f in data["artifacts"]:
        lines.append(f"file       {f.get('name', '')} ({f.get('size', 0)}B)")
    return ctx.emit(data, "\n".join(lines) if lines else "no artifacts")


@command("task cancel", "Cancel a running agent",
         ["wispd task cancel fix-bug"], {"result": "str"}, args=_name_arg)
def task_cancel(ctx, a):
    return _result(ctx, {"cmd": "task_cancel", "name": a.name})


def _text_arg(dest, help_):
    def add(p):
        p.add_argument(dest, nargs="*", help=help_)
    return add


def _task_run_args(p):
    p.add_argument("--routine", dest="routine", default="",
                   help="run a scheduled routine by id")
    p.add_argument("task", nargs="*", help="what the agent should do")


@command("task run", "Spawn a background agent for a task",
         ["wispd task run fix the flaky login test",
          "wispd task run --routine inbox-digest"], {"result": "str"},
         args=_task_run_args)
def task_run(ctx, a):
    rid = (getattr(a, "routine", "") or "").strip()
    if rid:
        from .. import routines
        if os.environ.get("INVOCATION_ID"):   # started by a systemd timer
            routines.wait_until_online(ctx.cfg)   # e.g. right after a wake
        try:
            r = ctx.send({"cmd": "agent", "routine_id": rid})
        except CliError as e:
            if e.code != "E_DAEMON_DOWN":
                raise
            r = routines.run_routine(rid, ctx.cfg)
        if r.get("deferred"):
            msg = r.get("result") or "Routine not run: no network."
            return ctx.emit({"result": msg}, msg)   # not a failure
        if not r.get("ok"):
            msg = r.get("result") or r.get("error") or "Routine did not run."
            raise CliError("E_FAILED", msg, "wispd task list",
                           data={"result": msg})
        res = r.get("result") or ""
        return ctx.emit({"result": res}, res)
    return _result(ctx, {"cmd": "agent", "task": " ".join(a.task)})


@command("memory edit", "Edit MEMORY or USER notes: target|op|old|new",
         ["wispd memory edit 'memory|add||prefers dark mode'"],
         {"result": "str"},
         args=_text_arg("arg", "target|op|old|new"))
def memory_edit(ctx, a):
    return _result(ctx, {"cmd": "memory", "arg": " ".join(a.arg)})


def _mem_write_args(p):
    p.add_argument("target", help="memory or user")
    p.add_argument("body_b64", metavar="BASE64", nargs="?", default=None,
                   help="whole document, base64 encoded")
    p.add_argument("--stdin", action="store_true",
                   help="read the base64 body as one line from stdin, so "
                        "the notes never appear on the command line")


@command("memory write", "Replace a whole notes document (base64 body)",
         ["wispd memory write user \"$(base64 -w0 USER.md)\"",
          "base64 -w0 USER.md | wispd memory write user --stdin"],
         {"result": "str"}, args=_mem_write_args)
def memory_write(ctx, a):
    raw = registry.read_stdin_line() if a.stdin else a.body_b64
    if raw is None:
        raise CliError("E_USAGE", "Give the body as BASE64 or with --stdin.",
                       "wispd memory write --help")
    try:
        body = base64.b64decode(raw).decode()
    except (ValueError, binascii.Error) as e:
        raise CliError("E_USAGE", f"The body is not valid base64 ({e}).",
                       "wispd memory write --help")
    return _result(ctx, {"cmd": "memory", "target": a.target, "body": body})


@command("suggest list", "Show pending suggestions",
         ["wispd suggest list"], {"suggestions": "list"})
def suggest_list(ctx, a):
    r = ctx.expect_ok(ctx.send({"cmd": "suggestions"}))
    sugg = r.get("suggestions", [])
    text = "\n".join(f"[{s.get('status', '?')}] {s.get('title', '')} "
                     f"— {s.get('evidence', '')}" for s in sugg)
    return ctx.emit({"suggestions": sugg}, text if sugg else None)


def _label_args(p):
    p.add_argument("label", help="correct or incorrect: was the last route "
                   "right?")
    p.add_argument("--lang", default="", metavar="CODE",
                   help="language the turn was spoken in (es, de, pt-BR, "
                   "...); eval then reports it per language")
    p.add_argument("--turn", default="", metavar="ID",
                   help="turn id to label (default: the last finished "
                   "turn)")
    p.add_argument("note", nargs="*", help="optional note")
    p.add_argument("--stdin", action="store_true",
                   help="read the note from one line of stdin, so it stays "
                   "off the command line")


@command("label set", "Label the last turn correct or incorrect",
         ["wispd label set correct", "wispd label set incorrect it opened "
          "the wrong app", "wispd label set correct --lang es"],
         {"result": "str"}, args=_label_args)
def label_set(ctx, a):
    note = registry.read_stdin_line() if a.stdin else " ".join(a.note)
    try:
        r = ctx.send({"cmd": "label", "label": a.label, "note": note,
                      **({"lang": a.lang} if a.lang else {}),
                      **({"turn": a.turn} if a.turn else {})})
    except CliError as e:
        if e.code != "E_DAEMON_DOWN":
            raise
        from .. import learn
        out = learn.label_last(a.label, note, a.lang, a.turn)
        if out.startswith(("SKIP", "ERROR", "nothing", "not_found",
                           "not_ratable")):
            if ctx.json:
                raise CliError("E_FAILED", "Nothing was labelled.",
                               "wispd status", data={"result": out})
            print(out)
            raise CliError("E_FAILED", "Nothing was labelled.",
                           "wispd status")
        return ctx.emit({"result": out}, out)
    ctx.expect_ok(r)
    res = r.get("result") or ""
    if r.get("status") in ("not_found", "not_ratable"):
        if not ctx.json:
            print(res)
        raise CliError("E_FAILED", "Nothing was labelled.", "wispd status",
                       data={"result": res, "status": r["status"]})
    return ctx.emit({"result": res}, res)


def _walk_args(p):
    p.add_argument("--limit", type=int, default=50, metavar="N",
                   help="turns to walk (default 50)")


_WALK_KEYS = {"c": "correct", "x": "incorrect"}


def _walk_show(i: int, n: int, t: dict) -> None:
    print(f"\n[{i}/{n}] {t['ref'][:16].replace('T', ' ')} UTC  {t['kind']}")
    print(f"  request: {t['transcript']}")
    print(f"  result:  {t['result'][:200]}")
    if t["reply"]:
        print(f"  reply:   {t['reply'][:600]}")
    elif t["kind"] == "answer":
        print("  reply not recorded")
    if not t["steps"]:
        print("  no steps recorded")
    for k, s in enumerate(t["steps"], 1):
        print(f"  {k:>2}. {s['tool']} {s['arg']} -> {s['result']}".rstrip())


def _walk_ask() -> tuple:
    """One line: a key, then an optional note. EOF quits."""
    import sys
    while True:
        print("  label? c correct, x incorrect, s skip, q quit "
              "(text after the key is a note): ", end="", flush=True)
        line = sys.stdin.readline()
        if not line:
            return "q", ""
        line = line.strip()
        key, note = line[:1].lower(), line[1:].strip()
        if key in ("c", "x", "s", "q"):
            return key, note
        print("  type c, x, s or q")


@command("label walk", "Walk unlabelled turns since [eval] since; one key "
         "labels each",
         ["wispd label walk", "wispd label walk --limit 20",
          "wispd label walk --json"],
         {"turns": "list", "labelled": "list", "gate": "dict"},
         args=_walk_args)
def label_walk(ctx, a):
    """The owner's labelling pass for the eval gate. Shows each turn's
    request, result, reply and recorded steps (never a judge or verifier
    verdict) and writes the owner's key through the same path as
    `wispd label set --turn`."""
    from .. import learn, session, trajectories
    from .learning import _write_label
    cfg = config.load_config()
    turns = learn.eval_unlabelled(limit=a.limit, cfg=cfg)
    recs = trajectories.read_with_rotated()
    said = session.read_all()
    for t in turns:
        t["steps"] = trajectories.steps_for(t["turn"], recs=recs)
        t["reply"] = session.reply_for(t["transcript"], t["result"],
                                       t["ref"], said)
    data = {"turns": turns, "labelled": [], "gate": {}}
    if ctx.json:
        data["gate"] = learn.eval_report(cfg)["gate"]
        return ctx.emit(data)
    if not turns:
        data["gate"] = learn.eval_report(cfg)["gate"]
        return ctx.emit(data, "no unlabelled turns in the gate window")
    rep = None
    for i, t in enumerate(turns, 1):
        _walk_show(i, len(turns), t)
        key, note = _walk_ask()
        if key == "q":
            break
        if key == "s":
            continue
        label = _WALK_KEYS[key]
        # a note keeps the daemon from opening the Panel's rating-note
        # prompt for this (often old) turn, as `dev review` does
        ok, text = _write_label(ctx, label, t["turn"], note or "label walk")
        if not ok:
            print(f"  not labelled: {text}")
            continue
        data["labelled"].append({"turn": t["turn"], "label": label})
        rep = learn.eval_report(cfg)
        print(f"  {label}. {learn.gate_text(rep)}")
    rep = rep or learn.eval_report(cfg)
    data["gate"] = rep["gate"]
    return ctx.emit(data, f"{len(data['labelled'])} labelled. "
                    + learn.gate_text(rep))


@command("context", "Print what the daemon sees right now",
         ["wispd context"], {"result": "str"})
def context(ctx, a):
    return _result(ctx, {"cmd": "context"})
