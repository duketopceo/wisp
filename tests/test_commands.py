import io
import json
import queue
import threading
import time
import unittest
from unittest import mock

from wisp import brain, commands
from wisp.commands import Command, EmptyReply, LineParser, Rejected


def feed_chunks(parser, text, step=3):
    out = []
    for i in range(step, len(text) + step, step):
        out.extend(parser.feed(text[:i]))
    return out


class Streaming(unittest.TestCase):
    def test_split_mid_line_yields_each_command_once(self):
        text = "click 10 20\npress ctrl+l\ntype \"hi\"\n"
        p = LineParser()
        got = feed_chunks(p, text, step=2)
        self.assertEqual([c.verb for c in got], ["click", "press", "type"])
        self.assertEqual(p.feed(text), [])                                

    def test_partial_last_line_waits_for_finish(self):
        p = LineParser()
        p2 = LineParser()
        first = p2.feed("click 1 2\nwait 5")
        self.assertEqual([c.verb for c in first], ["click"])
        last = p2.finish("click 1 2\nwait 500")
        self.assertEqual([(c.verb, c.args["ms"]) for c in last], [("wait", 500)])

    def test_items_land_on_queue_in_order(self):
        p = LineParser()
        p.feed("click 1 2\nbogus 3\ndone \"ok\"\n")
        items = p.drain()
        self.assertEqual([type(i).__name__ for i in items],
                         ["Command", "Rejected", "Command"])
        self.assertTrue(p.drain() == [])

    def test_empty_stream_gives_empty_reply_signal(self):
        p = LineParser()
        self.assertEqual(p.finish(""), [EmptyReply()])
        self.assertIsInstance(p.drain()[0], EmptyReply)
        q = LineParser()
        q.feed("  \n\n")
        self.assertEqual(q.finish("  \n\n"), [EmptyReply()])

    def test_non_empty_stream_gives_no_empty_signal(self):
        p = LineParser()
        out = p.finish("click 1 2")
        self.assertEqual([c.verb for c in out], ["click"])

    def test_callback_returns_without_waiting_for_slow_consumer(self):
        p = LineParser()
        started, release = threading.Event(), threading.Event()

        def slow_consumer():
            for _ in range(1):
                item = p.queue.get()
                started.set()
                release.wait(5)                 

        t = threading.Thread(target=slow_consumer, daemon=True)
        t.start()
        t0 = time.monotonic()
        p.feed("click 1 2\n")
        started.wait(2)
        p.feed("click 1 2\nclick 3 4\nclick 5 6\n")
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertEqual(p.queue.qsize(), 2)
        release.set()
        t.join(2)

    def test_feed_is_thread_safe_across_consumer(self):
        p = LineParser()
        text = "".join(f"wait {i}\n" for i in range(1, 7))
        seen = []

        def consume():
            while len(seen) < 6:
                try:
                    seen.append(p.queue.get(timeout=2))
                except queue.Empty:
                    return
        t = threading.Thread(target=consume)
        t.start()
        feed_chunks(p, text, step=1)
        t.join(3)
        self.assertEqual([c.args["ms"] for c in seen], [1, 2, 3, 4, 5, 6])

    def test_diverging_text_is_not_reparsed(self):
        p = LineParser()
        p.feed("click 1 2\n")
        out = p.feed("tap 9 9\nclick 7 7\n")                    
        self.assertEqual(len(out), 1)
        self.assertIsInstance(out[0], Rejected)
        self.assertEqual(p.feed("tap 9 9\nclick 7 7\nclick 8 8\n"), [])


class Grammar(unittest.TestCase):
    def one(self, line):
        out = LineParser().finish(line)
        self.assertEqual(len(out), 1, out)
        return out[0]

    def test_pointer_verbs(self):
        c = self.one("click 10 20")
        self.assertEqual((c.verb, c.args),
                         ("click", {"x": 10, "y": 20, "button": "left",
                                    "count": 1}))
        c = self.one("click 10 20 right x2")
        self.assertEqual((c.args["button"], c.args["count"]), ("right", 2))
        self.assertEqual(self.one("double 5 6").args, {"x": 5, "y": 6})
        self.assertEqual(self.one("drag 1 2 3 4").args,
                         {"x1": 1, "y1": 2, "x2": 3, "y2": 4})
        self.assertEqual(self.one("scroll 100 200 0 -300").args,
                         {"x": 100, "y": 200, "dx": 0, "dy": -300})

    def test_keyboard_verbs(self):
        self.assertEqual(self.one('type "hello world"').args,
                         {"text": "hello world"})
        self.assertEqual(self.one("press Ctrl+L").args, {"key": "ctrl+l"})
        self.assertEqual(self.one("press return").args, {"key": "enter"})
        self.assertEqual(self.one("hold shift").args, {"key": "shift"})
        self.assertEqual(self.one("release shift").args, {"key": "shift"})

    def test_element_verbs(self):
        self.assertEqual(self.one("press #12").args, {"el": 12})
        self.assertEqual(self.one("press #12").verb, "press_el")
        c = self.one('type #3 "name"')
        self.assertEqual((c.verb, c.args), ("type_el", {"el": 3, "text": "name"}))
        c = self.one("focus #4")
        self.assertEqual((c.verb, c.args), ("focus_el", {"el": 4}))

    def test_other_verbs(self):
        self.assertEqual(self.one("wait 250").args, {"ms": 250})
        self.assertEqual(self.one("inspect 1 2 30 40").args,
                         {"x": 1, "y": 2, "w": 30, "h": 40})
        self.assertEqual(self.one('open "firefox"').args, {"target": "firefox"})
        self.assertEqual(self.one('say "on it"').args, {"text": "on it"})
        self.assertEqual(self.one('done "all set"').args, {"summary": "all set"})
        self.assertEqual(self.one("point 5 6").verb, "point")
        self.assertEqual(self.one("circle 5 6 30").args["r"], 30)
        self.assertEqual(self.one("arrow 1 2 3 4").verb, "arrow")

    def test_verb_is_case_insensitive_and_raw_kept(self):
        c = self.one("  CLICK 1 2  ")
        self.assertEqual(c.verb, "click")
        self.assertEqual(c.raw, "CLICK 1 2")

    def test_quoted_type_with_hash_and_escaped_newline_is_text(self):
        c = self.one(r'type "# not an element\nline two \"q\" \\ end"')
        self.assertEqual(c.verb, "type")
        self.assertEqual(c.args["text"],
                         '# not an element\nline two "q" \\ end')

    def test_quoted_text_with_embedded_newline_escape_stays_one_line(self):
        p = LineParser()
        out = p.finish('type "a\\nb"\nclick 1 2\n')
        self.assertEqual([c.verb for c in out], ["type", "click"])

    def test_code_fences_and_blank_lines_are_skipped(self):
        out = LineParser().finish("```text\nclick 1 2\n\n```\n")
        self.assertEqual([c.verb for c in out], ["click"])


class BrowserGrammar(unittest.TestCase):
    def test_snapshot_shorthand_and_json_steps_parse(self):
        verb, args = commands.parse_line("browser snapshot")
        self.assertEqual(verb, "browser")
        self.assertEqual(args, {"arg": "snapshot"})
        raw = 'browser {"steps":[{"do":"open","url":"https://example.com"},{"do":"snapshot"}]}'
        verb, args = commands.parse_line(raw)
        self.assertEqual(verb, "browser")
        self.assertEqual(args["arg"], raw.split(" ", 1)[1])
        self.assertFalse(commands.can_change_screen("browser"))
        self.assertFalse(commands.needs_fresh_view(commands.Command("browser", args, raw)))

    def test_bad_browser_json_is_rejected(self):
        for raw in ("browser", "browser {nope}", "browser [1]",
                    'browser {"steps":"x"}', "browser [true]"):
            p = LineParser()
            p.feed(raw + "\n")
            item = p.drain()[0]
            self.assertIsInstance(item, Rejected, raw)

    def test_browser_prompt_only_added_when_lane_on(self):
        from wisp.actloop import prompt
        self.assertNotIn("Browser lane", prompt.system(False))
        self.assertIn("Browser lane", prompt.system(False, browser=True))


class Rejections(unittest.TestCase):
    def test_unknown_verb_one_rejection_later_lines_parse(self):
        out = LineParser().finish("frobnicate 1 2\nclick 3 4\nwait 10")
        self.assertIsInstance(out[0], Rejected)
        self.assertEqual(out[0].feedback,
                         "Rejected: frobnicate 1 2 (unknown verb 'frobnicate')")
        self.assertEqual([getattr(i, "verb", None) for i in out[1:]],
                         ["click", "wait"])

    def test_seventh_command_is_rejected(self):
        text = "".join(f"wait {i}\n" for i in range(1, 8))
        out = LineParser().finish(text)
        cmds = [i for i in out if isinstance(i, Command)]
        rej = [i for i in out if isinstance(i, Rejected)]
        self.assertEqual(len(cmds), 6)
        self.assertEqual(len(rej), 1)
        self.assertIn("at most 6", rej[0].feedback)
        self.assertTrue(rej[0].feedback.startswith("Rejected: wait 7 ("))

    def test_rejected_lines_do_not_use_up_the_cap(self):
        text = "bad\n" * 3 + "".join(f"wait {i}\n" for i in range(1, 7))
        out = LineParser().finish(text)
        self.assertEqual(sum(isinstance(i, Command) for i in out), 6)

    def test_bad_arguments(self):
        cases = {
            "click 1": "needs",
            "click a b": "number",
            "click 1 2 sideways": "button",
            "click 1 2 x0": "count",
            "click 1 2 x99": "count",
            "type hello": "quoted",
            'type "unterminated': "unterminated",
            "press": "key",
            "press ctrl+": "key",
            "press #x": "element",
            "wait -5": "wait",
            "wait 999999": "wait",
            "drag 1 2 3": "needs",
            'say': "text",
            "open firefox": "quoted",
            "focus 4": "element",
            "click 1 2 extra stuff here": "button",
        }
        for line, why in cases.items():
            with self.subTest(line=line):
                out = LineParser().finish(line)
                self.assertEqual(len(out), 1)
                self.assertIsInstance(out[0], Rejected)
                self.assertIn(why, out[0].why)
                self.assertTrue(out[0].feedback.startswith(f"Rejected: {line} ("))


class BrainParams(unittest.TestCase):
    def provider(self):
        return {"name": "fixture", "kind": "openai_compat", "model": "m",
                "base_url": "http://fixture.invalid", "key_env": ""}

    def test_stream_one_default_max_tokens_is_600(self):
        seen = {}

        def urlopen(req, timeout=None):
            seen["body"] = json.loads(req.data)
            seen["timeout"] = timeout
            return io.BytesIO(b"data: [DONE]\n")
        with mock.patch.object(brain.cancel, "urlopen", side_effect=urlopen):
            brain._stream_one(self.provider(), [], None, 60, 3)
        self.assertEqual(seen["body"]["max_tokens"], 600)
        self.assertEqual(seen["timeout"], 3)

    def test_stream_one_max_tokens_override(self):
        seen = {}

        def urlopen(req, timeout=None):
            seen["body"] = json.loads(req.data)
            return io.BytesIO(b"data: [DONE]\n")
        with mock.patch.object(brain.cancel, "urlopen", side_effect=urlopen):
            brain._stream_one(self.provider(), [], None, 60, 3, max_tokens=900)
        self.assertEqual(seen["body"]["max_tokens"], 900)

    def test_chat_stream_passes_caller_limits_and_keeps_defaults(self):
        calls = []

        def run_chain(cfg, fn, *a):
            with mock.patch.object(brain, "_stream_one",
                                   side_effect=lambda *x, **k: calls.append((x, k)) or {}):
                fn(self.provider())
            return {}
        cfg = {"brain": {"first_token_s": "3"}}
        with mock.patch.object(brain, "_run_chain", side_effect=run_chain):
            brain.chat_stream([], cfg)
            brain.chat_stream([], cfg, first_token_s=8, max_tokens=1200)
        (a1, k1), (a2, k2) = calls
        self.assertEqual(a1[4], 3.0)
        self.assertNotIn("max_tokens", k1)
        self.assertEqual(a2[4], 8.0)
        self.assertEqual(k2["max_tokens"], 1200)


if __name__ == "__main__":
    unittest.main()
