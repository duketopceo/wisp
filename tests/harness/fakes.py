import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):           
        pass

    def handle(self):
        try:
            super().handle()
        except ConnectionError:
            pass                                                 

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _dispatch(self, method):
        raw = self._body()
        self.server.fake.handle(self, method, raw)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")


class FakeServer:

    def __init__(self, script: dict | None = None):
        self.script = script or {}
        self.calls: list = []
        self._lock = threading.Lock()
        self.peer_closed = False                                       
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.daemon_threads = True
        self.server.fake = self
        self._thread = None

                                                                    
    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(
                target=self.server.serve_forever,
                kwargs={"poll_interval": 0.02}, daemon=True)
            self._thread.start()
        return self

    def stop(self):
        if self._thread is not None:
            self.server.shutdown()
            self._thread.join(timeout=5)
            self._thread = None
        self.server.server_close()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

                                                                   
    def handle(self, h, method: str, raw: bytes) -> None:
        try:
            parsed = json.loads(raw) if raw[:1] in (b"{", b"[") else None
        except ValueError:
            parsed = None
        with self._lock:
            self.calls.append({"path": h.path, "method": method,
                               "body": parsed, "bytes": len(raw),
                               "t": time.monotonic()})
            n = sum(1 for c in self.calls if self.counts(c["path"]))
        if not self.counts(h.path):
            return self.respond(h, 200, self.probe_body(h.path))
        if n in self.script.get("drop_on_calls", ()):
            h.close_connection = True
            h.connection.close()
            return
        self._sleep_watch(h, self.script.get("latency_ms", 0))
        if self.client_gone(h):
            return                                          
        if n in self.script.get("fail_on_calls", ()):
            st = self.script.get("fail_status", 500)
            return self.respond(h, st, {"error": f"scripted failure #{n}"})
        status = self.script.get("status", 200)
        if status != 200:
            return self.respond(h, status, {"error": self.script.get(
                "error_body", "scripted status")})
        self.serve(h, method, parsed, n)

                                                                   
    def counts(self, path: str) -> bool:
        return True

    def probe_body(self, path: str):
        return {}

    def serve(self, h, method, body, n):
        self.respond(h, 200, {})

                                                                   
    def client_gone(self, h) -> bool:
        import socket as _s
        import select
        try:
                                                                    
                                                          
            if not select.select([h.connection], [], [], 0)[0]:
                return False
            data = h.connection.recv(1, _s.MSG_PEEK)
            gone = data == b""
        except BlockingIOError:
            gone = False
        except OSError:
            gone = True
        if gone:
            self.peer_closed = True
        return gone

    def _sleep_watch(self, h, ms) -> None:
        end = time.monotonic() + ms / 1000.0
        while time.monotonic() < end:
            if self.client_gone(h):
                return
            time.sleep(min(0.01, max(0.0, end - time.monotonic())))

    @staticmethod
    def _sleep(ms) -> None:
        if ms:
            time.sleep(ms / 1000.0)

    @staticmethod
    def respond(h, status: int, obj) -> None:
        data = json.dumps(obj).encode()
        h.send_response(status)
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        try:
            h.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass                                         


class FakeJev(FakeServer):

    def serve(self, h, method, body, n):
        self.respond(h, 200, {"answers": self.script.get("answers", {}),
                              "latency_ms": self.script.get(
                                  "latency_ms", 0)})


class FakeWhisper(FakeServer):
    def serve(self, h, method, body, n):
        out = {"text": self.script.get("transcript", "")}
        if self.script.get("language"):
            out["language"] = self.script["language"]                  
        self.respond(h, 200, out)


class FakeBrain(FakeServer):

    def __init__(self, script: dict | None = None):
        super().__init__(script)
        self.sent: list = []

    def counts(self, path: str) -> bool:
        return path.rstrip("/").endswith("/chat/completions")

    def probe_body(self, path: str):
        return {"object": "list", "data": [{"id": "fake-model"}]}

    def _entry(self, n: int) -> dict:
        rs = self.script.get("responses") or [{"content": ""}]
        return rs[min(n, len(rs)) - 1]

    def serve(self, h, method, body, n):
        entry = self._entry(n)
                                                                     
                                                                     
        required = entry.get("requires_tool_result")
        if required and not any(
                m.get("role") == "tool" and m.get("content") == required
                for m in (body or {}).get("messages", [])):
            entry = entry.get("otherwise", {"content": ""})
        self._sleep(entry.get("latency_ms", 0))
        stream = bool(body and body.get("stream"))
        calls = entry.get("tool_calls") or []
        tcs = [{"id": f"call_{n}_{i}", "type": "function",
                "function": {"name": c["name"],
                             "arguments": json.dumps(
                                 {"arg": c.get("arg", "")})}}
               for i, c in enumerate(calls)]
        content = entry.get("content", "")
        if not stream:
            msg = {"role": "assistant", "content": content}
            if tcs:
                msg["tool_calls"] = tcs
            out = {"choices": [{"index": 0, "message": msg,
                                "finish_reason": "tool_calls" if tcs
                                else "stop"}]}
            if entry.get("usage"):
                out["usage"] = entry["usage"]
            return self.respond(h, 200, out)
        pieces = entry.get("chunks")
        if pieces is None:
            pieces = [w + " " for w in content.split()]
            if pieces:
                pieces[-1] = pieces[-1].rstrip()
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Cache-Control", "no-cache")
        h.send_header("Connection", "close")
        h.end_headers()
        h.close_connection = True
        try:
            for p in pieces:
                if self.client_gone(h):
                    return                               
                chunk = {"choices": [{"index": 0,
                                      "delta": {"content": p}}]}
                h.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                h.wfile.flush()
                with self._lock:
                    self.sent.append((time.monotonic(), p))
                self._sleep(entry.get("chunk_delay_ms", 0))
            if entry.get("usage"):
                u = {"choices": [], "usage": entry["usage"]}
                h.wfile.write(f"data: {json.dumps(u)}\n\n".encode())
            h.wfile.write(b"data: [DONE]\n\n")
            h.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass                               


class FakeUiTars(FakeBrain):

    def __init__(self, script: dict | None = None):
        script = dict(script or {})
        script.setdefault("responses",
                          [{"content": "click(start_box='(100,200)')"}])
        super().__init__(script)


class FakeGroqTts(FakeServer):

    RATE = 24000

    def counts(self, path: str) -> bool:
        return path.rstrip("/").endswith("/audio/speech")

    def serve(self, h, method, body, n):
        import io
        import wave
        lens = self.script.get("wav_ms") or [300]
        ms = lens[min(n, len(lens)) - 1]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.RATE)
            w.writeframes(b"\0\0" * (self.RATE * ms // 1000))
        data = buf.getvalue()
        h.send_response(200)
        h.send_header("Content-Type", "audio/wav")
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        try:
            h.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


KINDS = {"jev": FakeJev, "brain": FakeBrain, "brain2": FakeBrain,
         "whisper": FakeWhisper,
         "uitars": FakeUiTars, "groq_tts": FakeGroqTts}
