"""Bridge to the Rust turn engine.

One process owns one turn's engine state: observation freshness, guard gates,
step accounting, and the final receipt. Python remains the adapter for model
streaming and device tools while the engine moves into the core.
"""
from __future__ import annotations

import json
import os
import pathlib
import select
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Capture the real launcher at import time. Tests replace subprocess helpers
# globally to stub unrelated commands; core calls must bypass those stubs.
_POPEN = subprocess.Popen
_PIPE = subprocess.PIPE
_TIMEOUT = subprocess.TimeoutExpired


class EngineCoreUnavailable(RuntimeError):
    pass


class EngineCoreError(RuntimeError):
    pass


def core_binary() -> pathlib.Path | None:
    env = os.environ.get("WISP_ENGINE_CORE_BIN") or ""
    candidates = [env] if env else [
        str(ROOT / "bin" / "wispd-rs"),
        str(ROOT / "rs" / "target" / "debug" / "wispd"),
        str(ROOT / "rs" / "target" / "release" / "wispd"),
    ]
    for raw in candidates:
        if raw and pathlib.Path(raw).is_file():
            return pathlib.Path(raw)
    return None


class Session:
    """One JSON-line session against `wispd engine`."""

    def __init__(self, task: str, *, max_turns: int | None = None,
                 max_steps: int | None = None, max_errors: int | None = None,
                 max_done_refusals: int | None = None,
                 binary: pathlib.Path | None = None,
                 timeout: float = 10.0):
        binary = binary or core_binary()
        if binary is None or not pathlib.Path(binary).is_file():
            raise EngineCoreUnavailable("wispd engine core binary is not built")
        args = [str(binary), "engine", "--task", task]
        for flag, value in (("--max-turns", max_turns),
                            ("--max-steps", max_steps),
                            ("--max-errors", max_errors),
                            ("--max-done-refusals", max_done_refusals)):
            if value is not None:
                args.extend([flag, str(max(0, int(value)))])
        try:
            self.proc = _POPEN(args, stdin=_PIPE, stdout=_PIPE,
                               stderr=_PIPE, text=True, bufsize=1)
        except OSError as e:
            raise EngineCoreError(
                f"engine core did not start: {type(e).__name__}") from e
        self.timeout = timeout
        self._closed = False

    def is_alive(self) -> bool:
        return not self._closed and self.proc.poll() is None

    def _request(self, payload: dict) -> dict:
        if not self.is_alive():
            raise EngineCoreError("engine core is not running")
        try:
            self.proc.stdin.write(
                json.dumps(payload, separators=(",", ":")) + "\n")
            self.proc.stdin.flush()
        except OSError as e:
            raise EngineCoreError(
                f"engine core write failed: {type(e).__name__}") from e
        ready, _, _ = select.select(
            [self.proc.stdout], [], [], self.timeout)
        if not ready:
            raise EngineCoreError("engine core timed out")
        line = self.proc.stdout.readline()
        if not line:
            detail = ""
            try:
                detail = (self.proc.stderr.read() or "").strip().splitlines()[-1]
            except (OSError, IndexError):
                detail = ""
            raise EngineCoreError(
                detail or "engine core exited without a response")
        try:
            out = json.loads(line)
        except json.JSONDecodeError as e:
            raise EngineCoreError("engine core returned invalid JSON") from e
        if not isinstance(out, dict):
            raise EngineCoreError("engine core returned a non-object")
        if out.get("ok") is not True:
            raise EngineCoreError(str(out.get("error") or "engine core failed"))
        return out

    def observe(self, observation: dict) -> list:
        return self._request({"op": "observe",
                              "observation": observation}).get("events", [])

    def begin_turn(self) -> list:
        return self._request({"op": "begin_turn"}).get("events", [])

    def plan(self, commands: list, reply: str = "") -> list:
        return self._request({"op": "plan", "plan": {
            "commands": commands, "reply": reply}}).get("events", [])

    def command(self, verb: str, args: dict | None = None,
                raw: str = "") -> dict:
        out = self._request({"op": "command", "command": {
            "verb": verb, "args": args or {}, "raw": raw}})
        decision = out.get("decision")
        if not isinstance(decision, dict):
            raise EngineCoreError("engine core returned no decision")
        return decision

    def guard(self, allowed: bool, reason: str = "",
              stop: bool = False) -> list:
        return self._request({"op": "guard", "allowed": bool(allowed),
                              "reason": reason, "stop": bool(stop)
                              }).get("events", [])

    def acted(self, changed: bool, ok: bool = True,
              result: str = "") -> list:
        return self._request({"op": "acted", "changed": bool(changed),
                              "ok": bool(ok), "result": result
                              }).get("events", [])

    def reject(self, reason: str = "") -> list:
        return self._request({"op": "reject",
                              "reason": reason}).get("events", [])

    def proof(self, checks: list) -> dict:
        out = self._request({"op": "proof", "checks": checks})
        decision = out.get("decision") or {}
        proof = decision.get("proof")
        if not isinstance(proof, dict):
            raise EngineCoreError("engine core returned no proof")
        return proof

    def finish(self, outcome: str, summary: str = "") -> dict:
        out = self._request({"op": "finish", "outcome": outcome,
                             "summary": summary})
        receipt = out.get("receipt")
        if not isinstance(receipt, dict):
            raise EngineCoreError("engine core returned no receipt")
        return receipt

    def receipt(self) -> dict:
        out = self._request({"op": "receipt"})
        receipt = out.get("receipt")
        if not isinstance(receipt, dict):
            raise EngineCoreError("engine core returned no receipt")
        return receipt

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=1.0)
        except _TIMEOUT:
            self.proc.kill()
            try:
                self.proc.wait(timeout=1.0)
            except _TIMEOUT:
                pass
        for stream in (self.proc.stdout, self.proc.stderr):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass


def open_session(task: str, **kwargs) -> Session | None:
    """Return a live session, or None when the core is unavailable."""
    try:
        return Session(task, **kwargs)
    except (EngineCoreUnavailable, EngineCoreError):
        return None


def observation_from_text(snapshot_id: str, text: str, *,
                          title: str = "", app: str = "",
                          partial: bool = False,
                          source: str = "window") -> dict:
    lines = [line for line in (text or "").splitlines() if line.strip()]
    return {
        "id": snapshot_id,
        "source": source,
        "partial": bool(partial),
        "title": title,
        "app": app,
        "lines": lines[:4000],
        "fixed": [],
        "terminal": [],
        "fields": [],
        "hidden_child_exposed": False,
    }
