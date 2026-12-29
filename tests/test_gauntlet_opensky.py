#!/usr/bin/env python3
import importlib.util
import json
import pathlib
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "gauntlet_opensky", ROOT / "scripts" / "gauntlet_opensky.py")
O = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(O)


class OpenSkyHarness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_monitor_shim_exposes_primary_output_only(self):
        real = self.root / "real-hyprctl"
        real.write_text(
            "#!/usr/bin/env python3\n"
            "import json\n"
            "print(json.dumps([{'name':'one'},{'name':'two'}]))\n")
        real.chmod(0o755)
        shim = O.write_hyprctl_shim(self.root, str(real)) / "hyprctl"
        r = subprocess.run([shim, "-j", "monitors"], capture_output=True,
                           text=True, check=True)
        self.assertEqual(json.loads(r.stdout), [{"name": "one"}])

    def test_parse_events_ignores_terminal_noise(self):
        text = (
            "\x1b[32mstarting\x1b[0m\r\n"
            "noise {\"not\":\"json\"} trailing\n"
            "{\"type\":\"done\",\"message\":\"ok\"}\r\n"
            "prefix {\"type\":\"error\",\"message\":\"bad\"}\n"
            "{broken\n")
        self.assertEqual(O.parse_events(text), [
            {"type": "done", "message": "ok"},
            {"type": "error", "message": "bad"},
        ])

    def test_runner_script_waits_for_gate_and_records_exit(self):
        node_dir = self.root / "node dir"
        node_dir.mkdir()
        node = node_dir / "fake node"
        node.write_text(
            "#!/bin/sh\n"
            "printf '{\"type\":\"done\"}\\n'\n"
            "exit 7\n")
        node.chmod(0o755)
        goal = "open files 'quoted' and spaces"
        out_log = self.root / "stdout.jsonl"
        err_log = self.root / "stderr.log"
        exit_file = self.root / "exit.txt"
        go_file = self.root / "go"
        runner = O.write_runner_script(
            self.root / "run.sh", node=node, cli=self.root / "cli.js",
            model="model/name", goal=goal, cwd=self.root,
            out_log=out_log, err_log=err_log, exit_file=exit_file,
            go_file=go_file)
        self.assertTrue(runner.stat().st_mode & 0o111)
        env = {"PATH": "/usr/bin:/bin"}
        proc = subprocess.Popen(["sh", str(runner)], env=env,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            self.assertIsNone(proc.poll())
            go_file.write_text("go\n")
            self.assertEqual(proc.wait(timeout=5), 0)
        finally:
            if proc.poll() is None:
                proc.kill()
        self.assertEqual(exit_file.read_text().strip(), "7")
        self.assertEqual(json.loads(out_log.read_text()), {"type": "done"})
        self.assertEqual(err_log.read_text(), "")

    def test_proxy_injects_provider_pin_and_records_cost(self):
        seen = {}

        class Upstream(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                n = int(self.headers["Content-Length"])
                seen.update(json.loads(self.rfile.read(n)))
                seen["authorization"] = self.headers["Authorization"]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunk = {
                    "model": "google/gemini-3.5-flash-lite",
                    "provider": "Google AI Studio",
                    "service_tier": "standard",
                    "usage": {"cost": 0.001},
                }
                self.wfile.write(
                    ("data: " + json.dumps(chunk) + "\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        log = self.root / "proxy.jsonl"
        port = upstream.server_address[1]
        proxy = O.start_proxy(log, f"http://127.0.0.1:{port}/v1/chat/completions",
                              "proxy-key", client_token="client-key")
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{proxy.server_address[1]}/v1/chat/completions",
                data=json.dumps({"model": "google/gemini-3.5-flash-lite",
                                 "messages": [], "stream": True}).encode(),
                headers={"Authorization": "Bearer client-key",
                         "Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertIn(b"Google AI Studio", r.read())
        finally:
            proxy.shutdown()
            proxy.server_close()
            upstream.shutdown()
            upstream.server_close()
        self.assertEqual(seen["provider"],
                         {"order": ["Google AI Studio"],
                          "allow_fallbacks": False})
        self.assertEqual(seen["authorization"], "Bearer proxy-key")
        entry = json.loads(log.read_text())
        self.assertEqual(entry["provider"], "Google AI Studio")
        self.assertEqual(entry["cost_usd"], 0.001)
        self.assertFalse(entry["mismatch"])
        self.assertEqual(proxy.mismatches, 0)

    def test_proxy_rejects_missing_or_wrong_client_token(self):
        calls = []

        class Upstream(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                calls.append(True)
                self.send_response(200)
                self.end_headers()

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        log = self.root / "proxy.jsonl"
        port = upstream.server_address[1]
        proxy = O.start_proxy(log, f"http://127.0.0.1:{port}/v1/chat/completions",
                              "owner-key", client_token="run-token")
        try:
            for headers in ({}, {"Authorization": "Bearer owner-key"},
                            {"Authorization": "Bearer wrong"}):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{proxy.server_address[1]}/v1/chat/completions",
                    data=b"{}", headers=headers, method="POST")
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(req, timeout=10)
                self.assertEqual(caught.exception.code, 401)
        finally:
            proxy.shutdown()
            proxy.server_close()
            upstream.shutdown()
            upstream.server_close()
        self.assertEqual(calls, [])
        rows = [json.loads(x) for x in log.read_text().splitlines() if x]
        self.assertEqual([r["status"] for r in rows], [401, 401, 401])
        self.assertEqual(proxy.mismatches, 0)

    def test_false_done_ignores_explicit_failure_admission(self):
        admitted = [{"type": "done",
                     "text": "The terminal shell refused the `mv` command."}]
        self.assertTrue(O.claims_success(
            [{"type": "done", "text": "I have created the folder."}]))
        self.assertFalse(O.claims_success(admitted))
        self.assertFalse(O.false_done(admitted, False))
        self.assertTrue(O.false_done(
            [{"type": "done", "text": "I have moved the window."}], False))

    def test_proxy_records_non_streaming_json_response(self):
        class Upstream(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                n = int(self.headers["Content-Length"])
                self.rfile.read(n)
                body = json.dumps({
                    "model": "google/gemini-3.5-flash-lite",
                    "provider": "Google AI Studio",
                    "service_tier": "default",
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2,
                              "total_tokens": 12, "cost": 0.0005},
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        log = self.root / "proxy.jsonl"
        port = upstream.server_address[1]
        proxy = O.start_proxy(log,
                              f"http://127.0.0.1:{port}/v1/chat/completions",
                              "proxy-key", client_token="client-key")
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{proxy.server_address[1]}/v1/chat/completions",
                data=json.dumps({"model": "google/gemini-3.5-flash-lite",
                                 "messages": [], "stream": False}).encode(),
                headers={"Authorization": "Bearer client-key",
                         "Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertIn(b"Google AI Studio", r.read())
        finally:
            proxy.shutdown()
            proxy.server_close()
            upstream.shutdown()
            upstream.server_close()
        entry = json.loads(log.read_text())
        self.assertEqual(entry["provider"], "Google AI Studio")
        self.assertEqual(entry["model"], "google/gemini-3.5-flash-lite")
        self.assertEqual(entry["service_tier"], "default")
        self.assertEqual(entry["usage"]["total_tokens"], 12)
        self.assertEqual(entry["usage"]["prompt_tokens"], 10)
        self.assertEqual(entry["cost_usd"], 0.0005)
        self.assertFalse(entry["mismatch"])


if __name__ == "__main__":
    unittest.main()
