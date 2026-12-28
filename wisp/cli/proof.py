from .. import browser_proof, shell_proof
from .registry import CliError, GROUPS, command

GROUPS["proof"] = "Setup that lets Wisp confirm results: turn on, off, show"

# Each target module has enable(), disable() and status(), which return the
# message to show, or a Result with one, and raise ValueError or OSError (or
# return a Result that is not ok) when nothing was changed.
TARGETS = {"shell": shell_proof, "browser": browser_proof}

_COST = {"browser": browser_proof.COST,
         "shell": "Shell proof adds one line to ~/.bashrc. Each new bash then "
                  "reports the exit status of a command Wisp submits, never "
                  "the command or its output."}


def _args(p):
    p.add_argument("target", choices=sorted(TARGETS))


def _run(ctx, target, action):
    try:
        message = getattr(TARGETS[target], action)()
    except (ValueError, OSError) as e:
        raise CliError("E_FAILED", str(e), "wispd proof --help")
    if isinstance(message, browser_proof.Result):
        if not message.ok:
            raise CliError("E_FAILED", message.message, "wispd proof --help")
        message = message.message
    if action == "enable" and target in _COST:
        message = f"{_COST[target]}\n{message}"
    return ctx.emit({"target": target, "message": message}, message)


@command("proof on", "Set up proof for one target",
         ["wispd proof on shell", "wispd proof on browser"],
         {"target": "str", "message": "str"}, _args)
def on(ctx, a):
    return _run(ctx, a.target, "enable")


@command("proof off", "Remove the setup for one target",
         ["wispd proof off shell", "wispd proof off browser"],
         {"target": "str", "message": "str"}, _args)
def off(ctx, a):
    return _run(ctx, a.target, "disable")


@command("proof status", "Show whether proof is set up for one target",
         ["wispd proof status shell", "wispd proof status browser"],
         {"target": "str", "message": "str"}, _args)
def status(ctx, a):
    return _run(ctx, a.target, "status")
