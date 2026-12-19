"""U20: OpenRouter inference through the official SDK (R22, KTD12).

No test touches the network or the real SDK: a fake client stands in for
`openrouter.OpenRouter`, and the SDK import itself is a seam
(`openrouter_sdk._import_sdk`)."""
import contextlib
import io
import json
import logging
import pathlib
import re
import subprocess
import sys
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp import brain, cancel, config, errors_codes, openrouter_sdk  # noqa: E402

KEY = "sk-or-v1-SECRETSECRETSECRET"
NS = types.SimpleNamespace


def ev(content=None, usage=None, tool_calls=None, error=None, choices=True):
    delta = NS(content=content, tool_calls=tool_calls)
    return NS(choices=[NS(delta=delta, finish_reason=None)] if choices else [],
              usage=usage, error=error)


def usage(i=12, o=3, cost=0.0001):
    return NS(prompt_tokens=i, completion_tokens=o, total_tokens=i + o,
              cost=cost)


class FakeStream:
    """Iterates `events`; with `block` set it parks (an idle upstream)
    after the events until close() releases it, as a hard close does."""

    def __init__(self, events, block=False):
        self._events = iter(events)
        self._block = threading.Event() if block else None
        self.closed = threading.Event()
        self.response = None

    def __iter__(self):
        return self

    def __next__(self):
        if self.closed.is_set():
            raise OSError("stream closed")
        try:
            return next(self._events)
        except StopIteration:
            if self._block is None:
                raise
            self._block.wait(5)
            raise OSError("stream closed")

    def close(self):
        self.closed.set()
        if self._block is not None:
            self._block.set()


class FakeChat:
    def __init__(self, owner):
        self.owner = owner

    def send(self, **kw):
        o = self.owner
        o.calls.append(kw)
        if o.send_gate is not None:
            o.send_gate.wait(5)
        step = o.script.pop(0) if len(o.script) > 1 else o.script[0]
        if isinstance(step, BaseException):
            raise step
        return step() if callable(step) else step


class FakeClient:
    instances = []

    def __init__(self, **kw):
        self.init = kw
        self.calls = []
        self.script = []
        self.send_gate = None
        self.chat = FakeChat(self)
        FakeClient.instances.append(self)


def fake_sdk():
    return openrouter_sdk._Sdk(FakeClient, "NO-RETRY")


class SdkCase(unittest.TestCase):
    def setUp(self):
        FakeClient.instances = []
        openrouter_sdk.reset()
        self.addCleanup(openrouter_sdk.reset)
        p = mock.patch.object(openrouter_sdk, "_import_sdk",
                              side_effect=fake_sdk)
        self.imp = p.start()
        self.addCleanup(p.stop)
        # hermetic: never look at the real ~/.local/share/wisp/venv
        v = mock.patch.object(openrouter_sdk, "_venv_python",
                              return_value=None)
        v.start()
        self.addCleanup(v.stop)
        self.cfg = {"brain": {"default": "openrouter:m/x"}}
        env = mock.patch.object(config, "load_env_key", return_value=KEY)
        env.start()
        self.addCleanup(env.stop)

    def provider(self, **kw):
        p = brain._make(self.cfg, "openrouter", "m/x")
        p.update(kw)
        return p

    def client(self):
        self.assertEqual(len(FakeClient.instances), 1, "one client")
        return FakeClient.instances[0]

    def script(self, *steps):
        """Make the (single) client's send() play `steps`."""
        orig = FakeClient.__init__

        def init(s, **kw):
            orig(s, **kw)
            s.script = list(steps)
        p = mock.patch.object(FakeClient, "__init__", init)
        p.start()
        self.addCleanup(p.stop)


class Streaming(SdkCase):
    def test_deltas_arrive_in_order_as_accumulated_text(self):
        self.script(FakeStream([ev("Hel"), ev("lo "), ev("world"),
                                ev(usage=usage(), choices=False)]))
        seen = []
        res = brain._stream_one(self.provider(), [{"role": "user",
                                                   "content": "hi"}],
                                seen.append, 60, 3)
        self.assertEqual(seen, ["Hel", "Hello ", "Hello world"])
        self.assertEqual(res["content"], "Hello world")
        self.assertEqual(res["usage"], {"in": 12, "out": 3, "cost": 0.0001})
        self.assertIsNotNone(res["ttft_ms"])

    def test_request_shape(self):
        self.script(FakeStream([ev("a")]))
        brain._stream_one(
            {**self.provider(), "provider_order": "a,b",
             "provider_sort": "latency"},
            [{"role": "user", "content": "hi"}], None, 60, 3,
            max_tokens=77)
        kw = self.client().calls[0]
        self.assertEqual(kw["model"], "m/x")
        self.assertTrue(kw["stream"])
        self.assertEqual(kw["max_tokens"], 77)
        self.assertEqual(kw["stream_options"], {"include_usage": True})
        self.assertEqual(kw["provider"], {"order": ["a", "b"],
                                          "sort": "latency"})
        self.assertEqual(kw["http_headers"]["X-Title"], "Wisp")
        self.assertEqual(kw["retries"], "NO-RETRY")
        self.assertNotIn("web", json.dumps(kw, default=str))

    def test_image_part_reaches_the_client_in_the_documented_shape(self):
        self.script(FakeStream([ev("a")]))
        msgs = [{"role": "user", "content": [
            {"type": "text", "text": "what is this"},
            {"type": "image_url",
             "image_url": {"url": "data:image/png;base64,AAAA"}}]}]
        brain._stream_one(self.provider(), msgs, None, 60, 3)
        self.assertEqual(self.client().calls[0]["messages"], msgs)

    def test_json_schema_response_format_passes_through_unchanged(self):
        fmt = {"type": "json_schema", "json_schema": {
            "name": "pick", "strict": True,
            "schema": {"type": "object",
                       "properties": {"a": {"type": "string"}},
                       "required": ["a"]}}}
        self.script(FakeStream([ev("{}")]))
        brain.chat_stream([], self.cfg, response_format=fmt)
        self.assertEqual(self.client().calls[0]["response_format"], fmt)
        self.assertIs(self.client().calls[0]["response_format"], fmt)

    def test_response_format_also_reaches_the_urllib_body(self):
        fmt = {"type": "json_object"}
        body = {}

        def fake(req, *a, **kw):
            body.update(json.loads(req.data))
            return io.BytesIO(b"data: [DONE]\n")
        p = {"name": "groq", "kind": "openai_compat", "model": "g",
             "base_url": "https://api.groq.com/openai/v1", "key_env": ""}
        with mock.patch.object(brain.cancel, "urlopen", side_effect=fake):
            brain._stream_one(p, [], None, 60, 3, response_format=fmt)
        self.assertEqual(body["response_format"], fmt)

    def test_one_client_per_daemon_rebuilt_only_when_key_or_host_changes(self):
        self.script(lambda: FakeStream([ev("a")]))
        brain._stream_one(self.provider(), [], None, 60, 3)
        brain._stream_one(self.provider(), [], None, 60, 3)
        self.assertEqual(len(FakeClient.instances), 1)
        init = FakeClient.instances[0].init
        self.assertEqual(init["api_key"], KEY)
        self.assertEqual(init["server_url"], "https://openrouter.ai/api/v1")
        self.assertEqual(init["http_referer"], brain.APP_URL)
        self.assertEqual(init["x_open_router_title"], brain.APP_TITLE)
        self.assertEqual(init["retry_config"], "NO-RETRY")
        self.assertIsNotNone(init["debug_logger"])
        brain._stream_one(self.provider(base_url="https://us.openrouter.ai/"
                                        "api/v1"), [], None, 60, 3)
        self.assertEqual(len(FakeClient.instances), 2)

    def test_stop_mid_stream_closes_the_stream_and_no_delta_follows(self):
        stream = FakeStream([ev("Hel")], block=True)
        self.script(stream)
        tok = cancel.CancelToken()
        seen, out = [], {}

        def on_delta(text):
            seen.append(text)
            threading.Thread(target=lambda: (
                time.sleep(0.05), out.setdefault("t0", time.monotonic()),
                tok.cancel()), daemon=True).start()

        def run():
            with cancel.bind(tok):
                try:
                    brain._stream_one(self.provider(), [], on_delta, 60, 3)
                except BaseException as e:  # noqa: BLE001
                    out["exc"] = e
                out["t1"] = time.monotonic()
        t = threading.Thread(target=run)
        t.start()
        t.join(3)
        self.assertFalse(t.is_alive())
        self.assertIsInstance(out["exc"], cancel.Cancelled)
        self.assertLess(out["t1"] - out["t0"], 0.2)
        self.assertTrue(stream.closed.is_set())
        self.assertEqual(seen, ["Hel"])

    def test_stop_while_the_call_is_still_opening(self):
        stream = FakeStream([ev("late")])
        self.script(stream)
        tok = cancel.CancelToken()
        out = {}
        orig = FakeClient.__init__

        def init(s, **kw):
            orig(s, **kw)
            s.send_gate = threading.Event()
            out["client"] = s
        with mock.patch.object(FakeClient, "__init__", init):
            def run():
                with cancel.bind(tok):
                    try:
                        brain._stream_one(self.provider(), [], None, 60, 30)
                    except BaseException as e:  # noqa: BLE001
                        out["exc"] = e
            t = threading.Thread(target=run)
            t.start()
            time.sleep(0.1)
            t0 = time.monotonic()
            tok.cancel()
            t.join(1)
            self.assertFalse(t.is_alive())
            self.assertLess(time.monotonic() - t0, 0.2)
            self.assertIsInstance(out["exc"], cancel.Cancelled)
            out["client"].send_gate.set()      # the open finally returns
            self.assertTrue(stream.closed.wait(1), "late stream closed")

    def test_no_first_token_in_time_times_out_and_closes(self):
        stream = FakeStream([], block=True)
        self.script(stream)
        t0 = time.monotonic()
        with self.assertRaises(TimeoutError):
            brain._stream_one(self.provider(), [], None, 60, 0.1)
        self.assertLess(time.monotonic() - t0, 1)
        self.assertTrue(stream.closed.is_set())

    def test_first_token_arriving_in_time_disarms_the_watchdog(self):
        class Slow(FakeStream):
            def __next__(self):
                time.sleep(0.05)
                return super().__next__()
        s = Slow([ev("a"), ev("b"), ev(usage=usage(), choices=False)])
        self.script(s)
        res = brain._stream_one(self.provider(), [], None, 60, 0.12)
        self.assertEqual(res["content"], "ab")

    def test_failure_after_text_is_committed_never_a_second_answer(self):
        class Dies(FakeStream):
            def __next__(self):
                if self.sent:
                    raise ConnectionResetError("boom")
                self.sent = True
                return super().__next__()
        s = Dies([ev("Hel")])
        s.sent = False
        self.script(s)
        with self.assertRaises(errors_codes.WispError) as c:
            brain._stream_one(self.provider(), [], lambda t: None, 60, 3)
        self.assertTrue(getattr(c.exception, "committed", False))

    def test_a_clean_finish_closes_the_stream_without_aborting_it(self):
        s = FakeStream([ev("a"), ev("b")])
        self.script(s)
        with mock.patch.object(openrouter_sdk, "_abort",
                               wraps=openrouter_sdk._abort) as ab:
            res = brain._stream_one(self.provider(), [], None, 60, 3)
        self.assertEqual(res["content"], "ab")
        ab.assert_not_called()                 # keep-alive survives
        self.assertTrue(s.closed.is_set())     # but it is closed

    def test_an_error_mid_stream_aborts_the_socket(self):
        class Dies(FakeStream):
            def __next__(self):
                if self.sent:
                    raise ConnectionResetError("boom")
                self.sent = True
                return super().__next__()
        s = Dies([ev("Hel")])
        s.sent = False
        self.script(s)
        with mock.patch.object(openrouter_sdk, "_abort",
                               wraps=openrouter_sdk._abort) as ab:
            with self.assertRaises(errors_codes.WispError):
                brain._stream_one(self.provider(), [], None, 60, 3)
        ab.assert_called_once()

    def test_a_token_cancelled_after_a_clean_finish_aborts_nothing(self):
        s = FakeStream([ev("a")])
        self.script(s)
        tok = cancel.CancelToken()
        with cancel.bind(tok):
            with mock.patch.object(openrouter_sdk, "_abort",
                                   wraps=openrouter_sdk._abort) as ab:
                brain._stream_one(self.provider(), [], None, 60, 3)
                tok.cancel()                   # a stale stop, later
        ab.assert_not_called()

    def test_missing_usage_is_estimated_like_urllib(self):
        self.script(FakeStream([ev("abcdefgh")]))
        res = brain._stream_one(self.provider(), [{"role": "user",
                                                   "content": "x" * 40}],
                                None, 60, 3)
        self.assertEqual(res["usage"], {"in": 10, "out": 2, "cost": None})

    def test_stream_error_chunk_raises_without_leaking_the_key(self):
        self.script(FakeStream([ev(error=NS(message=f"nope {KEY}",
                                            code=500), choices=False)]))
        with self.assertRaises(Exception) as c:
            brain._stream_one(self.provider(), [], None, 60, 3)
        self.assertNotIn(KEY, str(c.exception))


class NonStreaming(SdkCase):
    def msg(self, content="hi", tool_calls=None):
        dump = {"role": "assistant", "content": content}
        if tool_calls:
            dump["tool_calls"] = tool_calls
        m = NS(content=content, tool_calls=tool_calls,
               model_dump=lambda **kw: dump)
        return NS(choices=[NS(message=m)], usage=usage(5, 2, 0.001))

    def test_chat_returns_content_raw_and_usage(self):
        tc = [{"id": "c1", "type": "function",
               "function": {"name": "click", "arguments": "{}"}}]
        self.script(self.msg(None, tc))
        tools = [{"type": "function", "function": {"name": "click"}}]
        res = brain._chat_one(self.provider(), [], tools, 60)
        kw = self.client().calls[0]
        self.assertFalse(kw["stream"])
        self.assertEqual(kw["tools"], tools)
        self.assertEqual(kw["tool_choice"], "auto")
        self.assertEqual(res["raw"]["tool_calls"], tc)
        self.assertEqual(res["usage"], {"in": 5, "out": 2, "cost": 0.001})

    def test_empty_message_is_retried_once_like_urllib(self):
        self.script(self.msg(""), self.msg("ok"))
        res = brain._chat_one(self.provider(), [], None, 60)
        self.assertEqual(res["content"], "ok")
        self.assertEqual(len(self.client().calls), 2)


class Routing(SdkCase):
    def test_groq_and_local_providers_stay_on_urlopen(self):
        for p in ({"name": "groq", "kind": "openai_compat", "model": "g",
                   "base_url": "https://api.groq.com/openai/v1",
                   "key_env": ""},
                  {"name": "ollama", "kind": "ollama", "model": "l",
                   "base_url": "http://localhost:11434", "key_env": ""},
                  {"name": "openai_compat", "kind": "openai_compat",
                   "model": "l", "base_url": "http://localhost:8080/v1",
                   "key_env": ""}):
            with self.subTest(p["name"]), mock.patch.object(
                    brain.cancel, "urlopen",
                    return_value=io.BytesIO(b'data: [DONE]\n')) as u:
                brain._stream_one(p, [], None, 60, 3)
                u.assert_called_once()
        self.imp.assert_not_called()

    def test_web_plugin_calls_stay_on_urllib_for_citations(self):
        data = b'data: {"choices":[{"delta":{"content":"a"}}]}\ndata: [DONE]\n'
        with mock.patch.object(brain.cancel, "urlopen",
                               return_value=io.BytesIO(data)) as u:
            brain._stream_one(self.provider(), [], None, 60, 3,
                              web={"max_results": 2})
        u.assert_called_once()
        self.imp.assert_not_called()

    def test_a_patched_urlopen_keeps_openrouter_on_urllib(self):
        """The long-standing test seam: patching urllib.request.urlopen
        routes OpenRouter through urllib even with the SDK installed."""
        resp = io.BytesIO(json.dumps(
            {"choices": [{"message": {"content": "ok"}}]}).encode())
        with mock.patch.object(urllib.request, "urlopen",
                               return_value=resp):
            res = brain._chat_one(self.provider(), [], None, 60)
        self.assertEqual(res["content"], "ok")
        self.imp.assert_not_called()

    def test_import_failure_falls_back_to_urllib_and_doctor_says_so(self):
        self.imp.side_effect = ImportError("No module named 'openrouter'")
        data = b'data: {"choices":[{"delta":{"content":"a"}}]}\ndata: [DONE]\n'
        with mock.patch.object(brain.cancel, "urlopen",
                               return_value=io.BytesIO(data)) as u:
            res = brain._stream_one(self.provider(), [], None, 60, 3)
        self.assertEqual(res["content"], "a")
        u.assert_called_once()
        from wisp.cli import diagnose
        rows = {r["name"]: r for s in diagnose.doctor_sections({})
                if s["name"] == "brain / router" for r in s["rows"]}
        self.assertEqual(rows["openrouter_sdk"]["value"], "missing")
        self.assertTrue(rows["openrouter_sdk"]["ok"])
        self.assertEqual(rows["openrouter_sdk"]["level"], "warn")
        self.assertIn("urllib", rows["openrouter_sdk"]["detail"])

    def test_any_import_failure_falls_back_not_just_importerror(self):
        self.imp.side_effect = AttributeError("broken install")
        self.assertFalse(openrouter_sdk.available())
        self.assertFalse(openrouter_sdk.wanted(self.provider()))

    def test_doctor_reports_the_installed_version(self):
        ok, detail = openrouter_sdk.status()
        self.assertTrue(ok)
        self.assertEqual(detail, openrouter_sdk.PINNED)

    def test_doctor_asks_the_venv_python_not_this_interpreter(self):
        py = pathlib.Path("/v/bin/python")
        with mock.patch.object(openrouter_sdk, "_venv_python",
                               return_value=py), \
             mock.patch.object(openrouter_sdk, "_probe_venv",
                               return_value="1.3.310") as probe:
            self.assertEqual(openrouter_sdk.status(), (True, "1.3.310"))
        probe.assert_called_once_with(py)
        self.imp.assert_not_called()           # nothing imported here

    def test_doctor_says_missing_when_the_venv_cannot_import_it(self):
        with mock.patch.object(openrouter_sdk, "_venv_python",
                               return_value=pathlib.Path("/v/bin/python")), \
             mock.patch.object(openrouter_sdk, "_probe_venv",
                               return_value=""):
            self.assertEqual(openrouter_sdk.status(), (False, "missing"))
        self.imp.assert_not_called()

    def test_the_venv_probe_argv_and_a_short_timeout(self):
        done = subprocess.CompletedProcess([], 0, "1.3.310\n", "")
        with mock.patch.object(openrouter_sdk.subprocess, "run",
                               return_value=done) as run:
            self.assertEqual(openrouter_sdk._probe_venv("/v/bin/python"),
                             "1.3.310")
        argv = run.call_args[0][0]
        self.assertEqual(argv[:2], ["/v/bin/python", "-c"])
        self.assertIn("import openrouter", argv[2])
        self.assertLessEqual(run.call_args[1]["timeout"], 10)
        with mock.patch.object(
                openrouter_sdk.subprocess, "run",
                side_effect=subprocess.TimeoutExpired("x", 5)):
            self.assertEqual(openrouter_sdk._probe_venv("/p"), "")

    def test_rotating_the_key_closes_the_old_client(self):
        FakeClient.close = lambda c: setattr(c, "was_closed", True)
        self.addCleanup(lambda: delattr(FakeClient, "close"))
        a = openrouter_sdk.get_client("k1", "https://h/api")[0]
        openrouter_sdk.get_client("k1", "https://h/api")
        self.assertFalse(getattr(a, "was_closed", False))
        b = openrouter_sdk.get_client("k2", "https://h/api")[0]
        self.assertTrue(a.was_closed)
        self.assertIsNot(a, b)
        c = openrouter_sdk.get_client("k2", "https://other/api")[0]
        self.assertTrue(b.was_closed)
        self.assertIsNot(b, c)

    def test_an_unknown_exception_gets_a_fixed_message(self):
        ValidationError = type("ValidationError", (ValueError,), {})
        e = ValidationError(f"input 'the user said secret words' {KEY}")
        out = openrouter_sdk.translate(e, KEY, "u")
        self.assertEqual(str(out), "OpenRouter SDK error: ValidationError")
        self.assertNotIn("secret words", str(out))
        self.assertNotIn(KEY, str(out))
        self.assertNotIn(KEY, out.debug_detail)
        self.assertIn("secret words", out.debug_detail)


class ChainBehavior(SdkCase):
    def cfg_gated(self):
        return {"brain": {"default": "openrouter:m/x"},
                "budget": {"gate_primary": "true"}}

    def test_exhausted_budget_makes_no_call(self):
        self.script(FakeStream([ev("a")]))
        with mock.patch.object(brain.ledger, "paid_allowed",
                               return_value=False):
            with self.assertRaises(errors_codes.WispError) as c:
                brain.chat_stream([], self.cfg_gated())
        self.assertEqual(c.exception.code, "budget_exceeded")
        self.assertEqual(FakeClient.instances, [])

    def test_usage_goes_to_the_existing_usage_records(self):
        self.script(FakeStream([ev("hi"), ev(usage=usage(9, 4, 0.002),
                                             choices=False)]))
        with mock.patch.object(brain.ledger, "note") as note:
            res = brain.chat_stream([], self.cfg)
        self.assertEqual(res["provider"], "openrouter")
        name, model, paid, u = note.call_args.args[:4]
        self.assertEqual((name, model, paid), ("openrouter", "m/x", True))
        self.assertEqual(u, {"in": 9, "out": 4, "cost": 0.002})

    def test_transient_503_is_retried_once_a_401_is_not(self):
        e503 = type("ServiceUnavailableResponseError",
                    (Exception,), {})("x")
        e503.status_code, e503.body = 503, "{}"
        self.script(e503, FakeStream([ev("ok")]))
        with mock.patch.object(brain.time, "sleep"):
            res = brain.chat_stream([], self.cfg)
        self.assertEqual(res["content"], "ok")
        self.assertEqual(len(self.client().calls), 2)

        FakeClient.instances = []
        openrouter_sdk.reset()
        e401 = type("UnauthorizedResponseError", (Exception,), {})("x")
        e401.status_code, e401.body = 401, "{}"
        self.script(e401)
        with self.assertRaises(errors_codes.WispError):
            brain.chat_stream([], self.cfg)
        self.assertEqual(len(FakeClient.instances[-1].calls), 1)

    def test_connection_errors_map_to_the_retryable_kind(self):
        ConnectError = type("ConnectError", (type("TransportError",
                                                  (Exception,), {}),), {})
        mapped = openrouter_sdk.translate(ConnectError("refused"), KEY, "u")
        self.assertTrue(errors_codes.is_connection_failure(mapped))
        Timeout = type("ReadTimeout", (type("TimeoutException",
                                            (Exception,), {}),), {})
        self.assertTrue(errors_codes.is_timeout(
            openrouter_sdk.translate(Timeout("slow"), KEY, "u")))

    def test_http_error_body_survives_for_doctor_live_only(self):
        e = type("BadRequestResponseError", (Exception,), {})("m")
        e.status_code = 400
        e.body = json.dumps({"error": {"message": f"bad {KEY}"}})
        h = openrouter_sdk.translate(e, KEY, "https://x")
        self.assertIsInstance(h, urllib.error.HTTPError)
        self.assertEqual(h.code, 400)
        self.assertNotIn(KEY, str(h))
        self.assertNotIn("bad", str(h))
        self.assertNotIn(KEY, brain.http_error_message(h))


class KeyHygiene(SdkCase):
    def test_key_is_never_in_a_trace_log_stderr_or_error_line(self):
        from wisp import trace
        echo = type("UnauthorizedResponseError", (Exception,), {})(
            f"provider said: key {KEY} is bad")
        echo.status_code, echo.body = 401, f'{{"error":"{KEY}"}}'
        odd = RuntimeError(f"weird {KEY}")
        self.script(FakeStream([ev("a")]), echo)
        events, errbuf = [], io.StringIO()
        log = io.StringIO()
        h = logging.StreamHandler(log)
        logging.getLogger().addHandler(h)
        old = logging.getLogger().level
        logging.getLogger().setLevel(logging.DEBUG)
        try:
            with mock.patch.object(trace, "emit",
                                   side_effect=lambda *a, **k:
                                   events.append((a, k))), \
                    contextlib.redirect_stderr(errbuf):
                brain.chat_stream([], self.cfg)
                FakeClient.instances[0].script = [echo]
                with self.assertRaises(errors_codes.WispError) as c:
                    brain.chat_stream([], self.cfg)
                events.append(str(c.exception))
                self.assertNotIn(KEY, str(openrouter_sdk.translate(
                    odd, KEY, "u")))
        finally:
            logging.getLogger().removeHandler(h)
            logging.getLogger().setLevel(old)
        blob = json.dumps(events, default=str) + log.getvalue() \
            + errbuf.getvalue()
        self.assertNotIn(KEY, blob)
        self.assertNotIn("SECRETSECRET", blob)

    def test_the_sdk_debug_logger_is_silent_whatever_the_env(self):
        self.script(FakeStream([ev("a")]))
        with mock.patch.dict("os.environ", {"OPENROUTER_DEBUG": "1"}):
            brain._stream_one(self.provider(), [], None, 60, 3)
        lg = self.client().init["debug_logger"]
        with self.assertNoLogs(level=logging.DEBUG):
            lg.debug("Authorization: Bearer " + KEY)

    def test_missing_key_is_key_missing_before_any_client_exists(self):
        with mock.patch.object(config, "load_env_key", return_value=""):
            with self.assertRaises(errors_codes.WispError) as c:
                brain._stream_one(self.provider(), [], None, 60, 3)
        self.assertEqual(c.exception.code, "key_missing")
        self.assertEqual(FakeClient.instances, [])


class Packaging(unittest.TestCase):
    LOCK = ROOT / "requirements" / "openrouter.lock"

    def test_lock_pins_everything_with_hashes(self):
        text = self.LOCK.read_text()
        reqs = re.findall(r"^([A-Za-z0-9_.\-]+)==([^\s\\]+)", text, re.M)
        self.assertGreaterEqual(len(reqs), 8)
        blocks = re.split(r"^(?=[A-Za-z0-9_.\-]+==)", text, flags=re.M)[1:]
        self.assertEqual(len(blocks), len(reqs))
        for b in blocks:
            self.assertIn("--hash=sha256:", b, b.splitlines()[0])
            for h in re.findall(r"--hash=sha256:(\w+)", b):
                self.assertEqual(len(h), 64)
        names = {n.lower() for n, _ in reqs}
        for dep in ("openrouter", "httpx", "httpcore", "pydantic",
                    "pydantic-core", "h11", "anyio", "jsonpath-python"):
            self.assertIn(dep, names)

    def test_pin_matches_pyproject_and_the_code(self):
        version = re.search(r"^openrouter==([^\s\\]+)",
                            self.LOCK.read_text(), re.M).group(1)
        pyproject = (ROOT / "pyproject.toml").read_text()
        self.assertIn(f'openrouter = ["openrouter=={version}"]', pyproject)
        # stdlib-first: the SDK is an extra, never a hard dependency
        self.assertRegex(pyproject, r"(?m)^dependencies = \[\]")
        self.assertEqual(openrouter_sdk.PINNED, version)

    def test_venv_install_argv_and_never_the_real_home(self):
        with contextlib_tmp() as home:
            lock = home / "src" / "requirements" / "openrouter.lock"
            lock.parent.mkdir(parents=True)
            lock.write_text("openrouter==1\n")
            ran = []
            vp = openrouter_sdk.venv_path(home)
            self.assertEqual(vp, home / ".local/share/wisp/venv")

            def run(argv, **kw):
                ran.append(list(argv))
                return subprocess.CompletedProcess(argv, 0, "", "")
            acts = openrouter_sdk.ensure_venv(home, lock.parent.parent,
                                              runner=run)
            base = openrouter_sdk.SYSTEM_PY \
                if pathlib.Path(openrouter_sdk.SYSTEM_PY).exists() \
                else sys.executable
            self.assertEqual(ran[0], [base, "-m", "venv",
                                      "--system-site-packages", str(vp)])
            self.assertEqual(ran[1], [str(vp / "bin" / "python"), "-m",
                                      "pip", "install", "--require-hashes",
                                      "--only-binary=:all:", "--no-input",
                                      "--timeout", "15", "--retries", "1",
                                      "-r", str(lock)])
            self.assertTrue(acts)

    def test_venv_uses_the_system_python_when_present_else_this_one(self):
        with contextlib_tmp() as home:
            (home / "s/requirements").mkdir(parents=True)
            (home / "s/requirements/openrouter.lock").write_text("x==1\n")
            fake = home / "usr-bin-python3"
            fake.write_text("")
            for sysmod, want in ((str(fake), str(fake)),
                                 (str(home / "absent"), sys.executable)):
                ran, kws = [], []

                def run(argv, **kw):
                    ran.append(argv)
                    kws.append(kw)
                    return subprocess.CompletedProcess(argv, 0, "", "")
                with mock.patch.object(openrouter_sdk, "SYSTEM_PY", sysmod):
                    openrouter_sdk.ensure_venv(home, home / "s", runner=run)
                self.assertEqual(ran[0][0], want)
                self.assertTrue(all(k["timeout"] == 180 for k in kws))

    def test_dry_run_runs_nothing(self):
        with contextlib_tmp() as home:
            (home / "r").mkdir()
            (home / "r/requirements").mkdir()
            (home / "r/requirements/openrouter.lock").write_text("x==1\n")
            ran = []
            openrouter_sdk.ensure_venv(home, home / "r", dry_run=True,
                                       runner=lambda *a, **k: ran.append(a))
            self.assertEqual(ran, [])
            self.assertFalse(openrouter_sdk.venv_path(home).exists())

    def test_install_without_a_lock_or_with_a_failure_is_not_fatal(self):
        with contextlib_tmp() as home:
            self.assertEqual(openrouter_sdk.ensure_venv(
                home, home / "nosrc", runner=self.fail), [])
            (home / "s/requirements").mkdir(parents=True)
            (home / "s/requirements/openrouter.lock").write_text("x==1\n")

            def boom(argv, **kw):
                return subprocess.CompletedProcess(argv, 1, "", "no net")
            acts = openrouter_sdk.ensure_venv(home, home / "s", runner=boom)
            self.assertTrue(any("urllib" in a for a in acts))

    def test_existing_venv_is_reused_not_recreated(self):
        with contextlib_tmp() as home:
            (home / "s/requirements").mkdir(parents=True)
            (home / "s/requirements/openrouter.lock").write_text("x==1\n")
            vp = openrouter_sdk.venv_path(home)
            (vp / "bin").mkdir(parents=True)
            (vp / "bin" / "python").write_text("")
            ran = []
            openrouter_sdk.ensure_venv(
                home, home / "s",
                runner=lambda a, **k: ran.append(a) or
                subprocess.CompletedProcess(a, 0, "", ""))
            self.assertEqual(len(ran), 1)
            self.assertIn("pip", ran[0])

    def test_unit_execstart_uses_the_venv_python_with_a_fallback(self):
        unit = (ROOT / "scripts/units/wispd.service").read_text()
        line = next(l for l in unit.splitlines()
                    if l.startswith("ExecStart="))
        self.assertIn(".local/share/wisp/venv/bin/python", line)
        self.assertIn('"$$py" -c "import gi"', line)  # lost PyGObject
        self.assertTrue(line.endswith(" sh %h"))      # %h is one argument
        self.assertIn("/usr/bin/python3", line)           # the fallback
        self.assertIn("wispd daemon", line)
        self.assertIn("exec ", line)       # keep the notify main pid
        self.assertNotRegex(line.replace("$$", ""), r"\$")  # systemd expands $
        release = next(l for l in unit.splitlines()
                       if l.startswith("ExecStopPost="))
        self.assertIn("release-all", release)

    def test_install_files_calls_ensure_venv(self):
        src = (ROOT / "wispd").read_text()
        self.assertIn("openrouter_sdk", src)
        self.assertIn("ensure_venv", src)


@contextlib.contextmanager
def contextlib_tmp():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        yield pathlib.Path(d)


if __name__ == "__main__":
    unittest.main()
