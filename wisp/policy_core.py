"""Python bridge to the Rust policy core.

The Rust crate owns every safety rule. Python asks the running daemon for a
decision, and fails closed whenever the core is unavailable or malformed.
"""

import json
import os
import pathlib
import subprocess

from . import config, ipc


class PolicyCoreUnavailable(RuntimeError):
    """The policy core could not be reached."""


class PolicyCoreError(RuntimeError):
    """The policy core returned an error or malformed response."""


def request(action: str, **params):
    cmd = {"cmd": "policy", "action": action, **params}
    try:
        resp = ipc.send(cmd, sock_file=config.SOCK_FILE, timeout=2.0)
    except Exception as e:
        # No daemon in a short-lived CLI or test process. Use the same core
        # directly rather than failing open or requiring a service.
        resp = local_execute(cmd)
        if resp.get("ok") is not True:
            unavailable = str(resp.get("error") or e)
            raise PolicyCoreUnavailable(
                f"policy core unreachable: {unavailable}") from e
    if not isinstance(resp, dict):
        raise PolicyCoreError("policy core returned a non-object response")
    if resp.get("ok") is not True:
        raise PolicyCoreError(str(resp.get("error") or "policy core error"))
    if "value" not in resp:
        raise PolicyCoreError("policy core response lacks a value")
    return resp["value"]


def _core_binary() -> pathlib.Path | None:
    env = os.environ.get("WISP_POLICY_CORE_BIN", "").strip()
    if env:
        return pathlib.Path(env)
    root = pathlib.Path(__file__).resolve().parent.parent
    candidates = (
        root / "bin" / "wispd-rs",
        root / "rs" / "target" / "debug" / "wispd",
        root / "rs" / "target" / "release" / "wispd",
    )
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


def local_execute(cmd: dict) -> dict:
    """Run one policy request through the Rust binary as a subprocess.

    Used by the Python daemon while it is still the service entry point. Any
    failure is reported as `ok: false`; callers must deny rather than allow.
    """
    binary = _core_binary()
    if binary is None:
        return {"ok": False, "error": "policy core binary not found"}
    if not isinstance(cmd, dict):
        return {"ok": False, "error": "policy request must be an object"}
    payload = {k: v for k, v in cmd.items() if k != "cmd"}
    try:
        proc = subprocess.run(
            [str(binary), "policy"],
            input=json.dumps(payload, separators=(",", ":")) + "\n",
            capture_output=True,
            text=True,
            timeout=5.0,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "error": f"policy core failed: {e}"}
    if proc.returncode != 0:
        return {"ok": False,
                "error": f"policy core exited {proc.returncode}"}
    line = (proc.stdout or "").strip().splitlines()
    if not line:
        return {"ok": False, "error": "policy core returned no response"}
    try:
        resp = json.loads(line[-1])
    except ValueError:
        return {"ok": False, "error": "policy core returned invalid json"}
    if not isinstance(resp, dict) or "ok" not in resp:
        return {"ok": False, "error": "policy core returned malformed response"}
    return resp
