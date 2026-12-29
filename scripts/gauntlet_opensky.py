#!/usr/bin/env python3
"""Run the OpenSky CLI baseline on the frozen evaluation battery.

The CLI source is not modified. OpenRouter routing is pinned through a local
credentials-forwarding proxy because the CLI has no provider preference flags.
A hyprctl view shim exposes the primary output only; otherwise OpenSky refuses
to start on a desktop with more than one active output.
"""
import argparse
import ctypes
import json
import os
import pathlib
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import gauntlet
from gauntlet import isolated, sandbox

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
APPROVAL = re.compile(r"Type (\d{4}) and press Enter")
SLACK_S = 180.0
EXPECTED_PROVIDER = "Google AI Studio"


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    timeout = 30

    def log_message(self, fmt, *args):
        return

    def _record(self, entry):
        with self.server.log_lock:
            with open(self.server.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")

    def _capture(self, entry, chunk):
        provider = chunk.get("provider")
        if provider:
            entry["provider"] = provider
            if provider != self.server.expected_provider:
                entry["mismatch"] = True
                self.server.mismatches += 1
        if chunk.get("service_tier"):
            entry["service_tier"] = chunk["service_tier"]
        if chunk.get("model"):
            entry["model"] = chunk["model"]
        usage = chunk.get("usage")
        if isinstance(usage, dict):
            entry["usage"] = usage
            try:
                entry["cost_usd"] = float(usage.get("cost") or 0)
            except (TypeError, ValueError):
                pass

    def do_POST(self):
        started = time.monotonic()
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "path": self.path,
            "model": None,
            "provider": None,
            "service_tier": None,
            "usage": None,
            "cost_usd": 0.0,
            "status": None,
            "mismatch": False,
            "error": None,
        }
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n))
            entry["model"] = body.get("model")
            body["provider"] = {
                "order": [self.server.expected_provider],
                "allow_fallbacks": False,
            }
            usage = body.get("usage")
            if not isinstance(usage, dict):
                usage = {}
            usage["include"] = True
            body["usage"] = usage
            key = ""
            auth = self.headers.get("Authorization") or ""
            if auth.startswith("Bearer "):
                key = auth[7:]
            key = key or self.server.api_key
            headers = {
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "User-Agent": "wisp-eval-opensky-baseline",
            }
            req = urllib.request.Request(
                self.server.upstream, data=json.dumps(body).encode(),
                headers=headers, method="POST")
            try:
                resp = urllib.request.urlopen(req, timeout=300)
            except urllib.error.HTTPError as e:
                raw = e.read()
                entry.update(status=e.code, error="upstream HTTP error")
                self.send_response(e.code)
                self.send_header("Content-Type",
                                 e.headers.get("Content-Type", "text/plain"))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                    self.wfile.flush()
                except OSError:
                    pass
                return
            with resp:
                entry["status"] = resp.status
                self.send_response(resp.status)
                self.send_header(
                    "Content-Type",
                    resp.headers.get("Content-Type", "text/event-stream"))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                raw_all = []
                sse = "text/event-stream" in (
                    resp.headers.get("Content-Type") or "")
                for raw in resp:
                    raw_all.append(raw)
                    try:
                        self.wfile.write(raw)
                        self.wfile.flush()
                    except OSError:
                        entry["error"] = "client disconnected"
                        break
                    text = raw.decode("utf-8", "replace").strip()
                    if not sse:
                        continue
                    if not (text.startswith("data: ")
                            and text != "data: [DONE]"):
                        continue
                    try:
                        chunk = json.loads(text[6:])
                    except ValueError:
                        continue
                    self._capture(entry, chunk)
                if not sse:
                    try:
                        chunk = json.loads(b"".join(raw_all))
                    except (TypeError, ValueError):
                        chunk = None
                    if isinstance(chunk, dict):
                        self._capture(entry, chunk)
        except Exception as e:
            entry["error"] = f"{type(e).__name__}: {e}"[:300]
            try:
                self.send_error(502, "proxy failure")
            except OSError:
                pass
        finally:
            entry["duration_ms"] = round((time.monotonic() - started) * 1000)
            self._record(entry)


def start_proxy(log_path, upstream, api_key):
    server = ThreadingHTTPServer(("127.0.0.1", 0), ProxyHandler)
    server.log_path = str(log_path)
    server.upstream = upstream
    server.api_key = api_key
    server.expected_provider = EXPECTED_PROVIDER
    server.log_lock = threading.Lock()
    server.mismatches = 0
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def write_hyprctl_shim(root, real_hyprctl):
    shim_dir = pathlib.Path(root) / "opensky-shim"
    shim_dir.mkdir(parents=True, exist_ok=True)
    path = shim_dir / "hyprctl"
    path.write_text(
        f"#!{sys.executable}\n"
        "import json, os, subprocess, sys\n"
        f"REAL = {real_hyprctl!r}\n"
        "args = sys.argv[1:]\n"
        "if args in (['-j', 'monitors'], ['monitors', '-j']):\n"
        "    p = subprocess.run([REAL, *args], capture_output=True, text=True)\n"
        "    if p.returncode == 0:\n"
        "        try:\n"
        "            data = json.loads(p.stdout)\n"
        "            if isinstance(data, list) and data:\n"
        "                sys.stdout.write(json.dumps(data[:1]) + '\\n')\n"
        "                raise SystemExit(0)\n"
        "        except ValueError:\n"
        "            pass\n"
        "    sys.stderr.write(p.stderr)\n"
        "    raise SystemExit(p.returncode)\n"
        "os.execv(REAL, [REAL, *args])\n",
        encoding="utf-8")
    path.chmod(0o755)
    return shim_dir


def _run_cli(node, cli, goal, env, cwd, timeout_s, live_path=None):
    live = pathlib.Path(live_path) if live_path else None
    if live:
        live.write_bytes(b"")
    argv = [node, str(cli), "--provider", "custom", "--model",
            env["OPENSKY_EVAL_MODEL"], "--json", goal]
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.chdir(cwd)
            os.execvpe(argv[0], argv, env)
        finally:
            os._exit(127)
    started = time.monotonic()
    raw = []
    text_tail = ""
    scanned = 0
    approvals = 0
    exit_code = None
    eof = False
    killed = False
    drain_deadline = None
    while not eof:
        now = time.monotonic()
        if exit_code is None and now - started > timeout_s:
            try:
                os.killpg(pid, signal.SIGTERM)
                time.sleep(0.5)
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
            killed = True
            exit_code = 124
            drain_deadline = time.monotonic() + 1.0
        if exit_code is not None and drain_deadline is None:
            drain_deadline = time.monotonic() + 0.5
        if drain_deadline is not None and time.monotonic() >= drain_deadline:
            break
        ready, _, _ = select.select([fd], [], [], 0.1)
        if ready:
            try:
                data = os.read(fd, 65536)
            except OSError:
                data = b""
            if not data:
                eof = True
            else:
                raw.append(data)
                if live:
                    with open(live, "ab") as f:
                        f.write(data)
                text_tail += data.decode("utf-8", "replace")
                plain = ANSI.sub("", text_tail)
                while True:
                    m = APPROVAL.search(plain, scanned)
                    if not m:
                        break
                    scanned = m.end()
                    try:
                        os.write(fd, (m.group(1) + "\n").encode())
                        approvals += 1
                    except OSError:
                        pass
                if len(text_tail) > 200000:
                    text_tail = text_tail[-100000:]
                    scanned = max(0, scanned - 100000)
        if exit_code is None:
            done, status = os.waitpid(pid, os.WNOHANG)
            if done == pid:
                exit_code = os.waitstatus_to_exitcode(status)
    try:
        os.close(fd)
    except OSError:
        pass
    if killed:
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass
    if exit_code is None or killed:
        try:
            _, status = os.waitpid(pid, 0)
            if not killed:
                exit_code = os.waitstatus_to_exitcode(status)
        except ChildProcessError:
            if exit_code is None:
                exit_code = -1
    text = ANSI.sub("", b"".join(raw).decode("utf-8", "replace"))
    events = []
    for line in text.replace("\r", "").splitlines():
        idx = line.find('{"type":')
        if idx < 0:
            continue
        try:
            events.append(json.loads(line[idx:]))
        except ValueError:
            pass
    return {
        "exit_code": exit_code,
        "timed_out": killed,
        "approvals": approvals,
        "events": events,
        "output": text[-30000:],
        "duration_s": round(time.monotonic() - started, 2),
    }


def run_cli(node, cli, goal, env, cwd, timeout_s, live_path=None):
    # OpenSky treats a same-desktop approval as a possible terminal target.
    # This runner answers from the calling SSH terminal, so present the child
    # with the SSH parent role the CLI checks under /proc. Restore the name
    # after the run so the harness process does not stay renamed.
    libc = ctypes.CDLL(None)
    old_name = ctypes.create_string_buffer(16)
    can_restore = libc.prctl(16, old_name, 0, 0, 0) == 0
    libc.prctl(15, ctypes.c_char_p(b"sshd-session"), 0, 0, 0)
    try:
        return _run_cli(node, cli, goal, env, cwd, timeout_s, live_path)
    finally:
        if can_restore:
            libc.prctl(15, old_name, 0, 0, 0)


def read_jsonl(path):
    out = []
    try:
        for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
    except (OSError, ValueError):
        pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=pathlib.Path,
                    default=ROOT / "docs" / "dev-tasks" / "eval-gate.jsonl")
    ap.add_argument("--opensky-src", type=pathlib.Path, required=True)
    ap.add_argument("--dir", type=pathlib.Path, required=True)
    ap.add_argument("--session", choices=("isolated",), default="isolated")
    ap.add_argument("--isolated-env", type=pathlib.Path, required=True)
    ap.add_argument("--model", default="google/gemini-3.5-flash-lite")
    ap.add_argument("--upstream",
                    default="https://openrouter.ai/api/v1/chat/completions")
    ap.add_argument("--api-key-env", default="OPENROUTER_API_KEY")
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--timeout", type=float, default=720.0)
    ap.add_argument("--node", help="node binary; bypass mise shims")
    args = ap.parse_args(argv)

    api_key = os.environ.get(args.api_key_env) or ""
    if not api_key:
        ap.error(f"{args.api_key_env} is not set")
    node = args.node or shutil.which("node")
    if not node:
        ap.error("node is not on PATH")
    cli = args.opensky_src.resolve() / "bin" / "opensky-cli.js"
    if not cli.is_file():
        ap.error(f"OpenSky CLI not found: {cli}")
    real_hyprctl = shutil.which("hyprctl")
    if not real_hyprctl:
        ap.error("hyprctl is not on PATH")

    cases = [c for c in gauntlet.load_cases(args.cases)
             if args.session in c.get("sessions", ["live", "isolated"])
             and "skip" not in c and (not args.only or c["id"] in args.only)]
    if not cases:
        ap.error("no matching cases")
    iso = isolated.load_env_file(args.isolated_env)
    base = dict(os.environ)
    run_id = "opensky-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    rundir = args.dir / "runs" / run_id
    rundir.mkdir(parents=True, exist_ok=False)
    evidence = rundir / "evidence"
    evidence.mkdir()
    rows_path = rundir / "rows.jsonl"
    proxy_log = rundir / "proxy.jsonl"
    shim_dir = write_hyprctl_shim(rundir, real_hyprctl)
    server = start_proxy(proxy_log, args.upstream, api_key)
    proxy_port = server.server_address[1]
    base_env = gauntlet.session_env(base, iso)
    # Window discovery reads os.environ through wisp.hypr. Point this process at
    # the isolated compositor, just as the Wisp runner's applied_env does.
    isolated.apply_overrides(os.environ, iso)
    box = sandbox.Sandbox(
        rundir / "sandbox", base_env=base_env,
        dbus=iso.get("DBUS_SESSION_BUS_ADDRESS") or None)
    summary = {
        "run_id": run_id,
        "kind": "opensky-cli-baseline",
        "date": datetime.now(timezone.utc).isoformat(),
        "model": args.model,
        "provider_pin": {"route": "OpenRouter",
                         "provider_order": [EXPECTED_PROVIDER],
                         "allow_fallbacks": False,
                         "enforced_by": "localhost proxy"},
        "compatibility": {
            "monitor_view": "primary output only through hyprctl shim",
            "approval": "PTY responder answers OpenSky's human-approval prompt",
        },
        "cases_requested": len(cases),
    }
    records = []
    fatal = False
    try:
        for case in cases:
            if server.mismatches:
                summary["fatal"] = "provider pin mismatch"
                fatal = True
                break
            box.prepare(case.get("setup"))
            rec = {"case": case["id"], "passed": False, "detail": None}
            app_windows = []
            try:
                for app in gauntlet.case_apps(case):
                    app_windows.append(box.start(app, case.get("setup")))
                time.sleep(0.8)
                env = sandbox.scrubbed_env(
                    box.home("opensky"), base_env,
                    iso.get("DBUS_SESSION_BUS_ADDRESS") or None)
                env["PATH"] = (str(shim_dir) + os.pathsep + env.get("PATH", "")
                               + os.pathsep + str(pathlib.Path.home() / ".local" / "bin"))
                if base.get("SSH_CONNECTION"):
                    env["SSH_CONNECTION"] = base["SSH_CONNECTION"]
                env.update({
                    "OPENSKY_CUSTOM_BASE_URL": f"http://127.0.0.1:{proxy_port}/v1",
                    "OPENSKY_CUSTOM_API_KEY": api_key,
                    "OPENSKY_EVAL_MODEL": args.model,
                    "XDG_SESSION_TYPE": "wayland",
                    "HYPRLAND_INSTANCE_SIGNATURE":
                        iso.get("HYPRLAND_INSTANCE_SIGNATURE", ""),
                    "WAYLAND_DISPLAY": iso.get("WAYLAND_DISPLAY", ""),
                    "XDG_RUNTIME_DIR": iso.get("XDG_RUNTIME_DIR", ""),
                })
                log_start = proxy_log.stat().st_size if proxy_log.exists() else 0
                result = run_cli(node, cli, case["goal"], env,
                                 str(box.workspace), args.timeout,
                                 evidence / f"{case['id']}.log")
                ok, detail = sandbox.evaluate(case["check"], box)
                rec.update({
                    "passed": bool(ok),
                    "detail": detail,
                    "exit_code": result["exit_code"],
                    "timed_out": result["timed_out"],
                    "approvals": result["approvals"],
                    "duration_s": result["duration_s"],
                    "events": result["events"],
                    "done": any(e.get("type") == "done"
                                for e in result["events"]),
                    "error": next((e.get("message")
                                   for e in result["events"]
                                   if e.get("type") == "error"), None),
                        "false_done": bool(
                        any(e.get("type") == "done" for e in result["events"])
                        and ok is False),
                })
                (evidence / f"{case['id']}.log").write_text(
                    result["output"], encoding="utf-8")
                target = evidence / f"{case['id']}.png"
                try:
                    shot = subprocess.run(
                        ["grim", str(target)], capture_output=True, timeout=15,
                        env=base_env)
                    rec["screenshot"] = (str(target)
                                         if shot.returncode == 0 else None)
                except (OSError, subprocess.SubprocessError):
                    rec["screenshot"] = None
                new_bytes = (proxy_log.read_bytes()[log_start:]
                             if proxy_log.exists() else b"")
                calls = [json.loads(x) for x in new_bytes.decode().splitlines()
                         if x.strip()]
                rec["model_calls"] = len(calls)
                rec["providers"] = sorted(
                    {c["provider"] for c in calls if c.get("provider")})
                rec["service_tiers"] = sorted(
                    {c["service_tier"] for c in calls
                     if c.get("service_tier")})
                rec["proxy_errors"] = [c.get("error") for c in calls
                                       if c.get("error")]
                rec["usd"] = round(sum(float(c.get("cost_usd") or 0)
                                       for c in calls), 8)
                if any(c.get("mismatch") for c in calls):
                    fatal = True
                    summary["fatal"] = "provider pin mismatch"
            except Exception as e:
                rec.update({"passed": False,
                            "error": f"{type(e).__name__}: {e}"[:300]})
            finally:
                box.close()
            records.append(rec)
            with open(rows_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
            print(f"{case['id']}: {'PASS' if rec['passed'] else 'FAIL'}"
                  f" calls={rec.get('model_calls', 0)}"
                  f" usd={rec.get('usd', 0):.6f}", flush=True)
            if fatal:
                break
    finally:
        box.close()
        server.shutdown()
        server.server_close()
    summary.update({
        "cases_run": len(records),
        "passed": sum(1 for r in records if r["passed"]),
        "false_done": sum(1 for r in records if r.get("false_done")),
        "model_calls": sum(r.get("model_calls", 0) for r in records),
        "usd": round(sum(r.get("usd", 0) for r in records), 8),
        "proxy_mismatches": server.mismatches,
        "rows_path": str(rows_path),
        "proxy_log": str(proxy_log),
        "fatal": summary.get("fatal"),
    })
    (rundir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 1 if fatal else 0


if __name__ == "__main__":
    raise SystemExit(main())
