#!/usr/bin/env python3
"""U3 (close-the-gap): `wispd label walk` and the gate-window listing.

The walk lists unlabelled real turns since `[eval] since`, shows request,
result and steps, and takes one key per turn. Labels go through the same
path as `wispd label set --turn`, so `wispd eval` counts them. Judge or
verifier output is never shown and never written as a label.
"""
import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from wisp import learn, session, trajectories  # noqa: E402
from cli_env import CliEnv  # noqa: E402

SINCE = "2026-11-03"


def dec(ts, turn, transcript, result):
    d = {"ts": ts, "result": result, "transcript": transcript}
    if turn:
        d["turn"] = turn
    return d


def write(path: pathlib.Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


ROWS = [
    dec("2026-11-01T09:00:00+00:00", "t-old", "before the window",
        "ANSWERED"),
    dec("2026-11-04T09:00:00+00:00", "t-a", "what time is it",
        "ANSWERED"),
    dec("2026-11-04T10:00:00+00:00", "t-b", "open kdenlive",
        "ACTED (2 steps): opened kdenlive"),
    dec("2026-11-04T11:00:00+00:00", "t-done", "already labelled",
        "ANSWERED"),
    dec("2026-11-04T12:00:00+00:00", "t-cut", "stopped early",
        "CANCELLED (user)"),
    dec("2026-11-04T13:00:00+00:00", "t-empty", "", "ANSWERED"),
    dec("2026-11-04T14:00:00+00:00", "", "no turn id", "ANSWERED"),
    dec("2026-11-04T15:00:00+00:00", "t-nores", "no result", ""),
]


class TestListing(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.decs = pathlib.Path(td.name) / "decisions.jsonl"
        self.labs = pathlib.Path(td.name) / "labels.jsonl"
        write(self.decs, ROWS)
        write(self.labs, [{"ts": "x", "ref": "2026-11-04T11:00:00+00:00",
                           "label": "correct", "note": ""}])

    def test_lists_only_unlabelled_real_turns_in_window(self):
        rows = learn.eval_unlabelled(self.decs, self.labs, limit=50,
                                     cfg={"eval": {"since": SINCE}})
        self.assertEqual([r["turn"] for r in rows], ["t-b", "t-a"])
        self.assertEqual(rows[0]["kind"], "act")
        self.assertEqual(rows[0]["ref"], "2026-11-04T10:00:00+00:00")
        self.assertEqual(rows[0]["transcript"], "open kdenlive")

    def test_without_since_older_turns_are_listed(self):
        rows = learn.eval_unlabelled(self.decs, self.labs, limit=50)
        self.assertEqual([r["turn"] for r in rows], ["t-b", "t-a", "t-old"])

    def test_limit_caps_the_list(self):
        rows = learn.eval_unlabelled(self.decs, self.labs, limit=1,
                                     cfg={"eval": {"since": SINCE}})
        self.assertEqual([r["turn"] for r in rows], ["t-b"])


class TestSteps(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.file = pathlib.Path(td.name) / "trajectories.jsonl"

    def steps(self, rows, turn):
        write(self.file, rows)
        return trajectories.steps_for(turn, path=self.file)

    def test_pack_join_picks_the_turns_own_record(self):
        rows = [
            {"ts": "2026-11-04T09:59:58+00:00", "task": "open kdenlive",
             "pack": "t-b", "steps": [{"tool": "launch", "arg": "kdenlive",
                                       "result": "LAUNCHED kdenlive"}]},
            {"ts": "2026-11-04T10:00:00+00:00", "task": "open kdenlive",
             "pack": "t-other", "steps": [{"tool": "key", "arg": "super",
                                           "result": "OK"}]},
        ]
        self.assertEqual([s["tool"] for s in self.steps(rows, "t-b")],
                         ["launch"])

    def test_a_record_without_a_pack_is_never_claimed(self):
        # same request seconds apart: another turn could own this record
        rows = [{"ts": "2026-11-04T10:00:01+00:00", "task": "open kdenlive",
                 "steps": [{"tool": "near", "arg": "", "result": "y"}]}]
        self.assertEqual(self.steps(rows, "t-b"), [])
        self.assertEqual(self.steps(rows, ""), [])

    def test_verifier_fields_dropped(self):
        judged = [{"ts": "2026-11-04T10:00:00+00:00", "task": "x",
                   "pack": "t-b",
                   "steps": [{"tool": "click", "arg": "OK", "result": "OK",
                              "verdict": "pass", "verify_source": "judge",
                              "corroborated": True}]}]
        self.assertEqual(self.steps(judged, "t-b"),
                         [{"tool": "click", "arg": "OK", "result": "OK"}])

    def test_verifier_text_in_the_result_is_cut(self):
        ts = "2026-11-04T10:00:00+00:00"
        rows = [{"ts": ts, "task": "open kdenlive", "pack": "t-b", "steps": [
            {"tool": "click", "arg": "OK", "result":
             'CLICKED OK \u2014 verify {"source":"judge","verdict":"landed"}'},
            {"tool": "click", "arg": "Save", "result":
             "CLICKED Save \u2014 verify FAILED: aimed at 'Save', hit 'x'"},
        ]}]
        got = self.steps(rows, "t-b")
        self.assertEqual([s["result"] for s in got],
                         ["CLICKED OK", "CLICKED Save"])


class TestReply(unittest.TestCase):
    TS = "2026-11-04T09:00:00+00:00"

    def row(self, ts, reply, transcript="what time is it",
            result="ANSWERED"):
        return {"ts": ts, "transcript": transcript, "result": result,
                "reply": reply, "route": "answer", "app": ""}

    def test_the_one_matching_row_gives_the_reply(self):
        rows = [self.row("2026-11-04T08:59:59+00:00", "It is nine."),
                self.row("2026-11-04T08:50:00+00:00", "It is ten to."),
                self.row("2026-11-04T09:00:00+00:00", "x", transcript="hi")]
        self.assertEqual(session.reply_for("what time is it", "ANSWERED",
                                           self.TS, rows), "It is nine.")

    def test_no_row_or_two_rows_give_none(self):
        self.assertIsNone(session.reply_for("what time is it", "ANSWERED",
                                            self.TS, []))
        two = [self.row("2026-11-04T08:59:59+00:00", "a"),
               self.row("2026-11-04T09:00:01+00:00", "b")]
        self.assertIsNone(session.reply_for("what time is it", "ANSWERED",
                                            self.TS, two))
        other = [self.row("2026-11-04T08:59:59+00:00", "a",
                          result="ACTED (1 steps): x")]
        self.assertIsNone(session.reply_for("what time is it", "ANSWERED",
                                            self.TS, other))


class TestWalkCli(unittest.TestCase):
    """The runbook's commands, against a temp data dir and no daemon."""

    def setUp(self):
        self.env = CliEnv()
        self.env.__enter__()
        self.addCleanup(self.env.__exit__)
        cfg = self.env.home / ".config" / "wisp" / "config.toml"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text('[eval]\nsince = "2026-11-03"\ngate_rate = "60%"\n'
                       'gate_min_turns = 50\n')
        write(self.env.data / "decisions.jsonl", ROWS)
        write(self.env.data / "labels.jsonl",
              [{"ts": "x", "ref": "2026-11-04T11:00:00+00:00",
                "label": "correct", "note": ""}])
        write(self.env.data / "trajectories.jsonl", [
            {"ts": "2026-11-04T09:59:59+00:00", "task": "open kdenlive",
             "pack": "t-b", "outcome": "ACTED",
             "steps": [{"tool": "launch", "arg": "kdenlive",
                        "result": "LAUNCHED kdenlive", "verdict": "pass"}]},
        ])
        write(self.env.data / "session.jsonl", [
            {"ts": "2026-11-04T08:59:59+00:00",
             "transcript": "what time is it", "route": "answer",
             "reply": "It is nine in the morning.", "result": "ANSWERED",
             "app": ""},
        ])

    def labels(self):
        p = self.env.data / "labels.jsonl"
        return [json.loads(line) for line in p.read_text().splitlines()
                if line]

    def test_walk_labels_through_the_label_path_and_eval_counts_them(self):
        code, out, err = self.env.run(["label", "walk"],
                                      stdin="c\nx opened the wrong app\n")
        self.assertEqual(code, 0, err)
        self.assertIn("open kdenlive", out)
        self.assertIn("launch kdenlive -> LAUNCHED kdenlive", out)
        self.assertIn("no steps recorded", out)
        self.assertIn("reply:   It is nine in the morning.", out)
        self.assertNotIn("pass", out)
        self.assertIn("needs 48 more labelled turns", out)
        rows = self.labels()[1:]
        self.assertEqual([(r["ref"], r["label"], r["note"]) for r in rows], [
            ("2026-11-04T10:00:00+00:00", "correct", "label walk"),
            ("2026-11-04T09:00:00+00:00", "incorrect",
             "opened the wrong app")])
        for r in rows:
            self.assertEqual(set(r), {"ts", "ref", "label", "note"})
        code, out, err = self.env.run(["eval", "--json"])
        self.assertEqual(code, 0, err)
        d = json.loads(out)
        d = d.get("data", d)
        self.assertEqual(d["total"]["labelled"], 3)
        self.assertEqual(d["total"]["correct"], 2)
        self.assertEqual(d["gate"]["needs"], 47)

    def test_skip_writes_nothing_and_quit_stops(self):
        code, out, err = self.env.run(["label", "walk"], stdin="s\nq\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(len(self.labels()), 1)
        self.assertIn("0 labelled", out)

    def test_eof_stops_and_bad_key_reprompts(self):
        code, out, err = self.env.run(["label", "walk"], stdin="z\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(len(self.labels()), 1)
        self.assertIn("c, x, s or q", out)

    def test_daemon_gets_turn_and_a_note_so_no_panel_prompt_opens(self):
        self.env.start_daemon()
        code, out, err = self.env.run(["label", "walk"], stdin="x\nc fine\n")
        self.assertEqual(code, 0, err)
        sent = [(c["turn"], c["label"], c["note"]) for c in self.env.ipc
                if c.get("cmd") == "label"]
        self.assertEqual(sent, [("t-b", "incorrect", "label walk"),
                                ("t-a", "correct", "fine")])

    def test_json_lists_without_prompting(self):
        code, out, err = self.env.run(["label", "walk", "--json"])
        self.assertEqual(code, 0, err)
        d = json.loads(out)
        d = d.get("data", d)
        self.assertEqual([t["turn"] for t in d["turns"]], ["t-b", "t-a"])
        self.assertEqual(d["turns"][0]["steps"][0],
                         {"tool": "launch", "arg": "kdenlive",
                          "result": "LAUNCHED kdenlive"})
        self.assertEqual(len(self.labels()), 1)

    def test_eval_unlabelled_uses_the_gate_window(self):
        code, out, err = self.env.run(["eval", "--unlabelled", "--json"])
        self.assertEqual(code, 0, err)
        d = json.loads(out)
        d = d.get("data", d)
        self.assertEqual([r["turn"] for r in d["unlabelled"]], ["t-b", "t-a"])


if __name__ == "__main__":
    unittest.main()
