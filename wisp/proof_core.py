"""Bridge to the Rust completion-proof core.

Python supplies observation snapshots. The core binds each proof to the named
snapshot and returns a deterministic verdict. Availability failures fall back
to the Python adapter while the migration is in progress.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Capture the real launcher at import time. Tests replace subprocess.run or
# subprocess.Popen globally to stub unrelated commands; core calls must not be
# captured by those stubs.
_POPEN = subprocess.Popen
_PIPE = subprocess.PIPE
_TIMEOUT = subprocess.TimeoutExpired


class ProofCoreUnavailable(RuntimeError):
    pass


class ProofCoreError(RuntimeError):
    pass


def core_binary() -> pathlib.Path | None:
    env = os.environ.get("WISP_PROOF_CORE_BIN") or ""
    candidates = [env] if env else [
        str(ROOT / "bin" / "wispd-rs"),
        str(ROOT / "rs" / "target" / "debug" / "wispd"),
        str(ROOT / "rs" / "target" / "release" / "wispd"),
    ]
    for raw in candidates:
        if raw and pathlib.Path(raw).is_file():
            return pathlib.Path(raw)
    return None


def run_core(binary: pathlib.Path, args: list[str], payload: str,
             timeout: float) -> tuple[int, str, str]:
    """Run the core binary without going through patchable subprocess helpers."""
    try:
        proc = _POPEN([str(binary), *args], stdin=_PIPE, stdout=_PIPE,
                      stderr=_PIPE, text=True)
    except OSError as e:
        raise ProofCoreError(f"core did not start: {type(e).__name__}") from e
    try:
        out, err = proc.communicate(input=payload, timeout=timeout)
    except _TIMEOUT as e:
        proc.kill()
        proc.communicate()
        raise ProofCoreError("core timed out") from e
    return proc.returncode, out or "", err or ""


def verify(request: dict, current: dict, baseline: dict | None = None,
           timeout: float = 10.0) -> dict:
    binary = core_binary()
    if binary is None:
        raise ProofCoreUnavailable("wispd proof core binary is not built")
    payload = json.dumps({"request": request, "current": current,
                          "baseline": baseline}, separators=(",", ":"))
    code, out_text, err_text = run_core(binary, ["proof", "verify"], payload,
                                        timeout)
    if code != 0:
        detail = (err_text or out_text).strip().splitlines()
        raise ProofCoreError(detail[-1] if detail else "proof core failed")
    try:
        out = json.loads(out_text)
    except json.JSONDecodeError as e:
        raise ProofCoreError("proof core returned invalid JSON") from e
    if not isinstance(out, dict) or "passed" not in out:
        raise ProofCoreError("proof core returned no verdict")
    return out


def receipts(query: dict, trace_path: pathlib.Path | str,
             timeout: float = 10.0) -> dict:
    """Run a typed receipt query against the Rust trace reader."""
    binary = core_binary()
    if binary is None:
        raise ProofCoreUnavailable("wispd proof core binary is not built")
    payload = json.dumps(query, separators=(",", ":"))
    code, out_text, err_text = run_core(
        binary, ["receipts", "--path", str(trace_path)], payload, timeout)
    if code != 0:
        detail = (err_text or out_text).strip().splitlines()
        raise ProofCoreError(detail[-1] if detail else "receipt core failed")
    try:
        out = json.loads(out_text)
    except json.JSONDecodeError as e:
        raise ProofCoreError("receipt core returned invalid JSON") from e
    if not isinstance(out, dict) or "ok" not in out:
        raise ProofCoreError("receipt core returned no envelope")
    return out
