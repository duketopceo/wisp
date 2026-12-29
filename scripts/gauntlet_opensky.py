#!/usr/bin/env python3
"""Run the OpenSky CLI baseline on the frozen evaluation battery.

The CLI source is not modified. OpenRouter routing is pinned through a local
credentials-forwarding proxy because the CLI has no provider preference flags.
A hyprctl view shim exposes the primary output only; otherwise OpenSky refuses
to start on a desktop with more than one active output. Approval is answered in
a real terminal window in the isolated session, then the active target window
is restored, matching a local user answering OpenSky's prompt.
"""
import argparse
import hmac
import json
import os
import pathlib
import re
import secrets
import shutil
import shlex
import signal
import subprocess
import sys
import tempfile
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
            auth = self.headers.get("Authorization") or ""
            expected = "Bearer " + self.server.client_token
            if not hmac.compare_digest(auth, expected):
                entry.update(status=401, error="proxy unauthorized")
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"unauthorized"}')
                return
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
            headers = {
                "Authorization": "Bearer " + self.server.api_key,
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


def start_proxy(log_path, upstream, api_key, client_token=None):
    server = ThreadingHTTPServer(("127.0.0.1", 0), ProxyHandler)
    server.log_path = str(log_path)
    server.upstream = upstream
    server.api_key = api_key
    server.client_token = client_token or secrets.token_urlsafe(32)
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


APPROVAL_WS = 3


def parse_events(text):
    events = []
    for line in ANSI.sub("", text).replace("\r", "").splitlines():
        idx = line.find('{"type":')
        if idx < 0:
            continue
        try:
            events.append(json.loads(line[idx:]))
        except ValueError:
            pass
    return events


def claims_success(events) -> bool:
    done = [e for e in events if e.get("type") == "done"]
    if not done:
        return False
    text = str(done[-1].get("text") or "")
    return gauntlet.gmode.claims_success(
        {"outcome": "success", "result": text})


def false_done(events, ok) -> bool:
    return ok is False and claims_success(events)


def write_runner_script(path, *, node, cli, model, goal, cwd, out_log,
                        err_log, exit_file, go_file):
    path = pathlib.Path(path)
    path.write_text(
        "#!/bin/sh\n"
        f"cd {shlex.quote(str(cwd))}\n"
        f"while [ ! -e {shlex.quote(str(go_file))} ]; do sleep 0.05; done\n"
        f"{shlex.quote(str(node))} {shlex.quote(str(cli))} "
        "--provider custom --model " + shlex.quote(str(model))
        + " --json " + shlex.quote(str(goal))
        + f" > {shlex.quote(str(out_log))} 2> {shlex.quote(str(err_log))}\n"
        "rc=$?\n"
        f"printf '%s\\n' \"$rc\" > {shlex.quote(str(exit_file))}\n",
        encoding="utf-8")
    path.chmod(0o755)
    return path


def _hyprctl(*args):
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True,
                          timeout=10)


def hypr_clients_safe():
    try:
        p = _hyprctl("-j", "clients")
        data = json.loads(p.stdout or "[]")
        return data if isinstance(data, list) else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def active_address():
    try:
        p = _hyprctl("-j", "activewindow")
        data = json.loads(p.stdout or "{}")
        return str(data.get("address") or "") if isinstance(data, dict) else ""
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""


def focus_window(address):
    expr = ('hl.dispatch(hl.dsp.focus({window = "address:%s"}))' % address)
    p = _hyprctl("eval", expr)
    if p.returncode != 0 or p.stdout.strip() != "ok":
        raise RuntimeError("could not focus a window for OpenSky approval")


def move_window(address, workspace):
    expr = ("hl.dispatch(hl.dsp.window.move({workspace = %d, "
            'window = "address:%s"}))' % (int(workspace), address))
    p = _hyprctl("eval", expr)
    if p.returncode != 0 or p.stdout.strip() != "ok":
        raise RuntimeError("could not move the OpenSky terminal window")


def _tmux(sock, *args):
    return subprocess.run(["tmux", "-S", str(sock), *args],
                          capture_output=True, text=True, timeout=10)


def _stop_process(proc):
    if proc is None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except OSError:
        pass
    try:
        proc.wait(timeout=3)
    except subprocess.SubprocessError:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            pass


def run_cli_visible(foot, node, cli, model, goal, env, cwd, terminal_dir,
                    evidence_log, timeout_s, workspace=APPROVAL_WS,
                    fallback_target=""):
    terminal_dir = pathlib.Path(terminal_dir)
    terminal_dir.mkdir(parents=True, exist_ok=True)
    sock_dir = pathlib.Path(tempfile.mkdtemp(prefix="wisp-opensky-"))
    sock = sock_dir / "s"
    out_log = terminal_dir / "stdout.jsonl"
    err_log = terminal_dir / "stderr.log"
    exit_file = terminal_dir / "exit.txt"
    go_file = terminal_dir / "go"
    runner = write_runner_script(
        terminal_dir / "run.sh", node=node, cli=cli, model=model, goal=goal,
        cwd=cwd, out_log=out_log, err_log=err_log, exit_file=exit_file,
        go_file=go_file)
    before = {c.get("address") for c in hypr_clients_safe()}
    started = time.monotonic()
    foot_log = open(terminal_dir / "foot.log", "wb")
    proc = subprocess.Popen(
        [foot, "-e", "tmux", "-S", str(sock), "new-session", "-s", "opensky",
         "sh", str(runner)],
        env=env, cwd=str(cwd), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=foot_log,
        start_new_session=True)
    foot_addr = ""
    approvals = 0
    killed = False
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not foot_addr:
            mine = sandbox.descendants(proc.pid)
            new_clients = [c for c in hypr_clients_safe()
                           if c.get("address") not in before]
            preferred = [c for c in new_clients if c.get("pid") in mine]
            chosen = preferred or new_clients
            if chosen:
                foot_addr = str(chosen[0].get("address") or "")
                break
            time.sleep(0.1)
        if not foot_addr:
            raise RuntimeError(
                "no visible approval terminal window appeared; clients="
                + json.dumps([{"address": c.get("address"),
                               "pid": c.get("pid"),
                               "class": c.get("class")}
                              for c in hypr_clients_safe()])
                + f" foot_pid={proc.pid} descendants={sorted(mine)}")
        move_window(foot_addr, workspace)
        fallback_target = fallback_target or active_address()
        if fallback_target:
            focus_window(fallback_target)
        go_file.write_text("go\n", encoding="utf-8")
        seen_codes = set()
        while not exit_file.exists():
            if time.monotonic() - started > timeout_s:
                killed = True
                break
            cap = _tmux(sock, "capture-pane", "-p", "-J", "-t", "opensky")
            text = cap.stdout if cap.returncode == 0 else ""
            for m in APPROVAL.finditer(text):
                code = m.group(1)
                if code in seen_codes:
                    continue
                seen_codes.add(code)
                approvals += 1
                target = active_address() or fallback_target
                focus_window(foot_addr)
                time.sleep(0.12)
                _tmux(sock, "send-keys", "-t", "opensky", code, "Enter")
                time.sleep(0.12)
                if target:
                    focus_window(target)
                time.sleep(0.35)
            time.sleep(0.05)
        if killed:
            _tmux(sock, "kill-server")
            _stop_process(proc)
        exit_code = (int(exit_file.read_text().strip())
                     if exit_file.exists() else (124 if killed else -1))
        time.sleep(0.25)
        out_text = (out_log.read_text(encoding="utf-8", errors="replace")
                    if out_log.exists() else "")
        err_text = (err_log.read_text(encoding="utf-8", errors="replace")
                    if err_log.exists() else "")
        combined = out_text + "\n---STDERR---\n" + err_text
        pathlib.Path(evidence_log).write_text(combined, encoding="utf-8")
        return {
            "exit_code": exit_code,
            "timed_out": killed,
            "approvals": approvals,
            "events": parse_events(out_text),
            "output": combined,
            "duration_s": round(time.monotonic() - started, 2),
        }
    finally:
        _tmux(sock, "kill-server")
        _stop_process(proc)
        foot_log.close()
        shutil.rmtree(sock_dir, ignore_errors=True)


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
    def absolute(value):
        return pathlib.Path(os.path.abspath(os.path.expanduser(str(value))))

    args.cases = absolute(args.cases)
    args.opensky_src = absolute(args.opensky_src)
    args.dir = absolute(args.dir)
    args.isolated_env = absolute(args.isolated_env)
    if args.node:
        args.node = str(absolute(args.node))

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
    foot = shutil.which("foot")
    if not foot:
        ap.error("foot is required for OpenSky approval")

    cases = [c for c in gauntlet.load_cases(args.cases)
             if args.session in c.get("sessions", ["live", "isolated"])
             and "skip" not in c and (not args.only or c["id"] in args.only)]
    if not cases:
        ap.error("no matching cases")
    iso = isolated.load_env_file(args.isolated_env)
    base = dict(os.environ)
    try:
        isolated.check_target(iso, base)
    except isolated.SessionError as e:
        ap.error(f"session: {e}")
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
            "approval": "visible tmux terminal in isolated session; harness types the approval code and restores the active window",
            "typing": "stock OpenSky Linux input path; one wtype call per character",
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
            rec = {"case": case["id"], "passed": False, "detail": None,
                   "n": 1, "rep": 1,
                   "case_sha256": gauntlet.case_digest(case)}
            app_windows = []
            try:
                for app in gauntlet.case_apps(case):
                    app_windows.append(box.start(app, case.get("setup")))
                time.sleep(0.8)
                box.capture_baseline()
                env = sandbox.scrubbed_env(
                    box.home("opensky"), base_env,
                    iso.get("DBUS_SESSION_BUS_ADDRESS") or None)
                env["PATH"] = (str(shim_dir) + os.pathsep + env.get("PATH", "")
                               + os.pathsep + str(pathlib.Path.home() / ".local" / "bin"))
                env.update({
                    "OPENSKY_CUSTOM_BASE_URL": f"http://127.0.0.1:{proxy_port}/v1",
                    "OPENSKY_CUSTOM_API_KEY": server.client_token,
                    "OPENSKY_EVAL_MODEL": args.model,
                    "XDG_SESSION_TYPE": "wayland",
                    "HYPRLAND_INSTANCE_SIGNATURE":
                        iso.get("HYPRLAND_INSTANCE_SIGNATURE", ""),
                    "WAYLAND_DISPLAY": iso.get("WAYLAND_DISPLAY", ""),
                    "XDG_RUNTIME_DIR": iso.get("XDG_RUNTIME_DIR", ""),
                })
                log_start = proxy_log.stat().st_size if proxy_log.exists() else 0
                result = run_cli_visible(
                    foot, node, cli, args.model, case["goal"], env,
                    str(box.workspace), rundir / "terminal" / case["id"],
                    evidence / f"{case['id']}.log", args.timeout,
                    fallback_target=active_address())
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
                    "false_done": false_done(result["events"], ok),
                })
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
