#!/usr/bin/env python3
"""U12: connection reuse for the urllib providers, and the stream timing
spans. A local fake HTTP/1.1 server on 127.0.0.1 stands in for the
provider: no real host, no model call."""
import http.client
import http.server
import json
import pathlib
import socketserver
import sys
import threading
import time
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import brain, cancel, trace  # noqa: E402


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.connections = 0
        self.requests = 0
        self.closed = threading.Event()      # a client socket hit EOF
        self.in_hang = threading.Event()

    def get_request(self):
        r = super().get_request()
        self.connections += 1
        return r


def sse(chunks, done=False):
    out = b""
    for c in chunks:
        out += b"data: " + json.dumps(c).encode() + b"\n\n"
    return out + (b"data: [DONE]\n\n" if done else b"")


class _H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def finish(self):
        super().finish()
        self.server.closed.set()          # this client connection ended

    def _chunk(self, data: bytes):
        self.wfile.write(b"%x\r\n" % len(data) + data + b"\r\n")
        self.wfile.flush()

    def do_POST(self):
        srv = self.server
        srv.requests += 1
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        if self.path.endswith("/drop"):     # read it, answer nothing
            self.close_connection = True
            return
        if self.path.endswith("/json"):
            body = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        if self.path.endswith("/hang"):
            self._chunk(b": hello\n\n")
            srv.in_hang.set()
            self.connection.settimeout(10)
            try:                       # blocked until the client goes away
                while self.connection.recv(1024):
                    pass
            except OSError:
                pass
            srv.closed.set()
            self.close_connection = True
            return
        time.sleep(0.05)               # headers precede the first token
        self._chunk(sse([{"choices": [{"delta": {"content": "Hel"}}]}]))
        time.sleep(0.05)
        self._chunk(sse([{"choices": [{"delta": {"content": "lo"}}],
                          "usage": {"prompt_tokens": 5,
                                    "completion_tokens": 2}}]))
        self._chunk(sse([], done=True))
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


def req(url):
    return urllib.request.Request(
        url, data=b"{}", headers={"Content-Type": "application/json"},
        method="POST")


class Rig(unittest.TestCase):
    def setUp(self):
        cancel._POOL.clear()
        self.srv = _Server(("127.0.0.1", 0), _H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.addCleanup(self.tearDownServer)

    def tearDownServer(self):
        for conns in list(cancel._POOL.values()):
            for c, _ in conns:
                c.close()
        cancel._POOL.clear()
        self.srv.shutdown()
        self.srv.server_close()


class Reuse(Rig):
    def test_two_calls_in_a_turn_reuse_one_connection(self):
        with cancel.bind(cancel.CancelToken()):
            for _ in range(3):
                with cancel.urlopen(req(self.base + "/json"),
                                    timeout=5) as r:
                    self.assertEqual(json.loads(r.read()), {"ok": True})
        self.assertEqual(self.srv.requests, 3)
        self.assertEqual(self.srv.connections, 1)

    def test_a_stream_stopped_at_done_still_returns_its_connection(self):
        with cancel.bind(cancel.CancelToken()):
            for _ in range(2):
                with cancel.urlopen(req(self.base + "/sse"),
                                    timeout=5) as r:
                    for raw in r:
                        if raw.strip() == b"data: [DONE]":
                            break           # as brain._stream_one does
        self.assertEqual(self.srv.connections, 1)

    def test_a_connection_is_reused_across_turns(self):
        for _ in range(2):
            with cancel.bind(cancel.CancelToken()):
                with cancel.urlopen(req(self.base + "/json"),
                                    timeout=5) as r:
                    r.read()
        self.assertEqual(self.srv.connections, 1)

    def test_a_stream_abandoned_mid_body_is_not_reused(self):
        with cancel.bind(cancel.CancelToken()):
            with cancel.urlopen(req(self.base + "/hang"), timeout=5) as r:
                r.readline()                # headers + one chunk only
            self.assertTrue(self.srv.closed.wait(5))
            with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
                r.read()
        self.assertEqual(self.srv.connections, 2)

    def test_a_connection_the_server_closed_is_replaced(self):
        with cancel.bind(cancel.CancelToken()):
            with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
                r.read()
            for conns in cancel._POOL.values():
                for c in conns:
                    c[0].sock.close()       # the idle socket dies
            with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
                self.assertEqual(json.loads(r.read()), {"ok": True})
        self.assertEqual(self.srv.requests, 2)

    def test_a_dropped_reply_on_a_reused_socket_is_not_sent_again(self):
        with cancel.bind(cancel.CancelToken()):
            with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
                r.read()
            with self.assertRaises(Exception):
                cancel.urlopen(req(self.base + "/drop"), timeout=5)
        # the POST reached the server once; a second send would be 3
        self.assertEqual(self.srv.requests, 2)

    def test_a_failed_send_on_a_reused_socket_is_retried_once(self):
        with cancel.bind(cancel.CancelToken()):
            with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
                r.read()
            real = http.client.HTTPConnection.request
            calls = []

            def flaky(conn, *a, **k):
                calls.append(conn)
                if len(calls) == 1:
                    raise BrokenPipeError("stale")
                return real(conn, *a, **k)
            with mock.patch.object(http.client.HTTPConnection, "request",
                                   flaky):
                with cancel.urlopen(req(self.base + "/json"),
                                    timeout=5) as r:
                    self.assertEqual(json.loads(r.read()), {"ok": True})
        self.assertEqual(len(calls), 2)

    def test_the_urlopen_seam_still_wins_when_patched(self):
        sentinel = object()
        with mock.patch.object(urllib.request, "urlopen",
                               return_value=sentinel) as m:
            with cancel.bind(cancel.CancelToken()):
                self.assertIs(cancel.urlopen(req(self.base + "/json")),
                              sentinel)
        m.assert_called_once()
        self.assertEqual(self.srv.connections, 0)

    def test_no_token_means_plain_urlopen(self):
        with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
            r.read()
        with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
            r.read()
        self.assertEqual(self.srv.connections, 2)
        self.assertEqual(cancel._POOL, {})


class StopStillWorks(Rig):
    def test_stop_during_a_blocked_read_closes_the_reused_socket(self):
        tok = cancel.CancelToken()
        out = {}

        def call():
            try:
                with cancel.bind(tok):
                    with cancel.urlopen(req(self.base + "/json"),
                                        timeout=5) as r:
                        r.read()             # primes the pool
                    with cancel.urlopen(req(self.base + "/hang"),
                                        timeout=30) as r:
                        out["first"] = r.readline()
                        r.readline()
                        out["blocked"] = True
                        r.readline()         # blocks: the server is idle
            except BaseException as e:  # noqa: BLE001
                out["exc"] = e
        t = threading.Thread(target=call, daemon=True)
        t.start()
        self.assertTrue(self.srv.in_hang.wait(5))
        time.sleep(0.1)
        t0 = time.monotonic()
        tok.cancel()
        t.join(3)
        self.assertFalse(t.is_alive(), "the blocked read did not return")
        self.assertLess(time.monotonic() - t0, 2)
        self.assertEqual(self.srv.connections, 1)        # it WAS reused
        self.assertTrue(out.get("blocked"))
        # a hard-closed read ends like EOF (brain re-checks the token)
        self.assertIn(type(out.get("exc")), (type(None), cancel.Cancelled))
        self.assertTrue(self.srv.closed.wait(3), "server never saw EOF")

    def test_an_old_turns_stop_does_not_kill_a_later_turns_call(self):
        old, new = cancel.CancelToken(), cancel.CancelToken()
        with cancel.bind(old):
            with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
                r.read()
        out = {}

        def call():
            try:
                with cancel.bind(new):
                    with cancel.urlopen(req(self.base + "/hang"),
                                        timeout=10) as r:
                        r.readline()
                        r.readline()
                        out["blocked"] = True
                        out["a"] = r.readline()    # blocks
            except BaseException as e:  # noqa: BLE001
                out["exc"] = e
        t = threading.Thread(target=call, daemon=True)
        t.start()
        self.assertTrue(self.srv.in_hang.wait(5))
        time.sleep(0.2)
        old.cancel()                                # stale stop
        time.sleep(0.3)
        self.assertTrue(t.is_alive(), f"a stale token closed a live call {out}")
        self.assertFalse(self.srv.closed.is_set())
        new.cancel()
        t.join(3)
        self.assertFalse(t.is_alive())

    def test_a_cancelled_turn_never_opens_a_connection(self):
        tok = cancel.CancelToken()
        tok.cancel()
        with cancel.bind(tok):
            with self.assertRaises(cancel.Cancelled):
                cancel.urlopen(req(self.base + "/json"), timeout=5)
        self.assertEqual(self.srv.connections, 0)


class Preconnect(Rig):
    def test_preconnect_opens_a_socket_and_sends_nothing(self):
        h = cancel.preconnect(self.base + "/v1")
        self.assertIsNotNone(h)
        time.sleep(0.2)
        self.assertEqual(self.srv.connections, 1)
        self.assertEqual(self.srv.requests, 0)
        with cancel.bind(cancel.CancelToken()):
            with cancel.urlopen(req(self.base + "/json"), timeout=5) as r:
                r.read()
        self.assertEqual(self.srv.connections, 1)   # the warm one served it

    def test_a_discarded_preconnect_closes_its_socket(self):
        h = cancel.preconnect(self.base + "/v1")
        time.sleep(0.1)
        h.close()
        self.assertTrue(self.srv.closed.wait(3))
        self.assertEqual(cancel._POOL.get(h.key, []), [])


class PreconnectedOwnership(Rig):
    def test_close_leaves_a_connection_another_call_took(self):
        h = cancel.preconnect(self.base + "/v1")
        taken = cancel._pool_take(h.key)        # now in flight elsewhere
        self.assertIs(taken, h._conn)
        h.close()
        self.assertIsNotNone(taken.sock)         # not closed under it
        taken.close()

    def test_forget_says_whether_it_removed_the_connection(self):
        h = cancel.preconnect(self.base + "/v1")
        self.assertTrue(cancel._pool_forget(h.key, h._conn))
        self.assertFalse(cancel._pool_forget(h.key, h._conn))
        h._conn.close()


class StreamSpans(Rig):
    P = {"kind": "openai_compat", "name": "fake", "model": "m",
         "key_env": "", "paid": False}

    def test_the_spans_hold_all_three_timings(self):
        events = []
        p = dict(self.P, base_url=self.base + "/v1")
        with mock.patch.object(trace, "emit",
                               lambda turn, step, kind, data=None,
                               ms=None: events.append((step, kind, ms,
                                                       data))):
            with cancel.bind(cancel.CancelToken()):
                res = brain._stream_one(p, [{"role": "user",
                                             "content": "hi"}],
                                        None, 5, 5)
        self.assertEqual(res["content"], "Hello")
        got = {s: (ms, d) for s, k, ms, d in events if k == "span"}
        for name in ("headers_at", "first_token_at", "tokens"):
            self.assertIn(name, got)
            self.assertIsInstance(got[name][0], int)
        # the server waits 50 ms before the first token, so headers come
        # first and the first token after them
        self.assertLessEqual(got["headers_at"][0], got["first_token_at"][0])
        self.assertGreaterEqual(got["first_token_at"][0], 40)
        self.assertEqual(got["tokens"][1]["count"], 2)


if __name__ == "__main__":
    unittest.main()
