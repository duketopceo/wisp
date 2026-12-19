import os
import shutil

from . import errors_codes

                                                                   
CLIS = {
    "claude": ["claude", "-p"],
    "codex": ["codex", "exec", "--skip-git-repo-check", "-"],
}
TIMEOUT_S = 120


def enabled(cfg) -> bool:
    v = ((cfg or {}).get("clibrain", {}) or {}).get("enabled", "false")
    return str(v).strip().lower() == "true"


def _missing(why: str, name: str):
    return errors_codes.WispError(
        "key_missing", why, f"{name} is missing, run wispd onboard")


def prompt_of(messages: list) -> str:
    parts = []
    for m in messages:
        c = (m or {}).get("content")
        if isinstance(c, list):
            c = "\n".join(str(p.get("text", "")) for p in c
                          if isinstance(p, dict) and p.get("type") == "text")
        parts.append(f"[{(m or {}).get('role', 'user')}]\n{c or ''}")
    return "\n\n".join(parts)


def chat(p: dict, messages: list, cfg: dict | None = None, runner=None,
         which=None) -> dict:
    from . import agents, config
    cfg = cfg if cfg is not None else config.load_config()
    on = p["enabled"] if "enabled" in p else enabled(cfg)
    name = str(p.get("model") or "").strip().lower()
    if name not in CLIS:
        raise _missing(f"unknown CLI {name!r} (use {', '.join(CLIS)})",
                       f"cli:{name}")
    if not on:
        raise _missing("[clibrain] enabled is off", f"{name} CLI")
    argv = list(CLIS[name])
    if not (which or shutil.which)(argv[0]):
        raise _missing(f"no {argv[0]} CLI on PATH", f"{name} CLI")
    env = agents.scrub_env(dict(os.environ), cfg)
    if runner is None:
        from . import cancel
        runner = cancel.run
    r = runner(argv, input=prompt_of(messages), capture_output=True,
               text=True, timeout=TIMEOUT_S, env=env)
    out = (getattr(r, "stdout", "") or "").strip()
    if getattr(r, "returncode", 1) != 0 or not out:
        raise errors_codes.WispError(
            "brain_down", f"{name} CLI exited {getattr(r, 'returncode', '?')}",
            "the coding-agent CLI did not answer")
    return {"content": out, "raw": {"content": out},
            "usage": {"in": len(prompt_of(messages)) // 4,
                      "out": len(out) // 4, "cost": 0.0}}
