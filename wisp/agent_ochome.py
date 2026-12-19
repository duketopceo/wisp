import json
import os
import pathlib

from . import agent_home, agent_pins, agents, note


def home_dir(home=None) -> pathlib.Path:
    return pathlib.Path(home or (agent_pins.runtime_root() / "home"))


PERMISSIONS = (
    {"action": "*", "resource": "*", "effect": "ask"},
    {"action": "wisp_*", "resource": "*", "effect": "allow"},
    {"action": "read", "resource": "*.env", "effect": "deny"},
)


def build_config(cfg: dict) -> dict:
                                                                     
    system = agent_home.CONTRACT.format(today="<today, YYYY-MM-DD>")
    return {
        "default_agent": "wisp",
        "agents": {
            "wisp": {
                "description": "Wisp background worker",
                "mode": "primary",
                "system": system,
                "permissions": [dict(r) for r in PERMISSIONS],
            },
        },
    }


def write_config(cfg: dict, home=None) -> pathlib.Path:
    path = home_dir(home) / "config" / "opencode" / "opencode.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    note._atomic_write_text(path, json.dumps(build_config(cfg), indent=2) + "\n")
    return path


def launch(cfg: dict, base_env: dict, home=None, runtime_root=None) -> tuple:
    h = home_dir(home)
    paths = agent_pins.runtime_paths(runtime_root)
    env = agents.scrub_env(dict(base_env), cfg)
    env.pop("OPENCODE_CONFIG_CONTENT", None)                      
    env.update({
        "XDG_CONFIG_HOME": str(h / "config"),
        "XDG_DATA_HOME": str(h / "data"),
        "XDG_STATE_HOME": str(h / "state"),
        "XDG_CACHE_HOME": str(h / "cache"),
        "ORI_NO_UPDATE_CHECK": "1",
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
                                                                      
        "PATH": os.pathsep.join(
            [str(paths["opencode"].parent)]
            + [p for p in str(base_env.get("PATH", "")).split(os.pathsep) if p]),
    })
    return [str(paths["ori"]), "opencode", "acp"], env
