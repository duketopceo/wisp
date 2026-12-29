#!/usr/bin/env python3
import importlib.util
import json
import pathlib
import subprocess
import tempfile
import threading
import unittest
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
                              "proxy-key")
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
        self.assertEqual(seen["authorization"], "Bearer client-key")
        entry = json.loads(log.read_text())
        self.assertEqual(entry["provider"], "Google AI Studio")
        self.assertEqual(entry["cost_usd"], 0.001)
        self.assertFalse(entry["mismatch"])
        self.assertEqual(proxy.mismatches, 0)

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
                              "proxy-key")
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
