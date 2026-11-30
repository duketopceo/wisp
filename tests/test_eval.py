#!/usr/bin/env python3
"""U2: `wispd eval` — outcome eval over hand labels keyed by turn kind."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import learn  # noqa: E402


class EvalBase(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.decs = pathlib.Path(td.name) / "decisions.jsonl"
        self.labs = pathlib.Path(td.name) / "labels.jsonl"
        self.decs.write_text("")
        self.labs.write_text("")

    def dec(self, ref, result):
        with self.decs.open("a") as f:
            f.write(json.dumps({"ts": ref, "result": result}) + "\n")

    def lab(self, ref, label):
        with self.labs.open("a") as f:
            f.write(json.dumps({"ts": "x", "ref": ref, "label": label,
                                "note": ""}) + "\n")

    def bulk(self, n, ok):
        for i in range(n):
            ref = f"B{i}"
            self.dec(ref, "ANSWERED")
            self.lab(ref, "correct" if i < ok else "incorrect")

    def report(self, eval_cfg=None):
        cfg = {"eval": eval_cfg} if eval_cfg is not None else {}
        return learn.eval_report(cfg, decisions_file=self.decs,
                                 labels_file=self.labs)


class TestEvalCounts(EvalBase):
    def test_answer_and_act_kinds(self):
        self.dec("A1", "ANSWERED")
        self.dec("A2", "ANSWERED")
        self.dec("C1", "ACTED (2 steps): done")
        self.lab("A1", "correct")
        self.lab("A2", "incorrect")
        self.lab("C1", "correct")
        r = self.report()
        a = r["kinds"]["answer"]
        self.assertEqual((a["labelled"], a["correct"], a["incorrect"],
                          a["corrected"]), (2, 1, 1, 0))
        self.assertAlmostEqual(a["rate"], 0.5)
        c = r["kinds"]["act"]
        self.assertEqual((c["labelled"], c["correct"]), (1, 1))
        self.assertAlmostEqual(c["rate"], 1.0)
        self.assertEqual(r["total"]["labelled"], 3)
        self.assertAlmostEqual(r["total"]["rate"], 2 / 3)

    def test_latest_label_wins(self):
        self.dec("T1", "ACTED (1 steps): x")
        self.lab("T1", "incorrect")
        self.lab("T1", "corrected-by-retry")
        r = self.report()
        k = r["kinds"]["act"]
        self.assertEqual((k["labelled"], k["correct"], k["incorrect"],
                          k["corrected"]), (1, 0, 0, 1))
        self.assertEqual(r["total"]["labelled"], 1)

    def test_orphan_label_is_other(self):
        self.lab("GONE", "correct")
        r = self.report()
        self.assertEqual(r["kinds"]["other"]["labelled"], 1)

    def test_kind_mapping(self):
        for res, kind in [("ANSWERED", "answer"), ("ACTED (3)", "act"),
                          ("LAUNCHED foo -> foo", "launch"),
                          ("DICTATED", "dictate"), ("INSERTED (paste)",
                                                    "dictate"),
                          ("SPAWNED x (pid 1)", "agent"),
                          ("BLOCKED (x)", "other"), ("", "other")]:
            self.assertEqual(learn.turn_kind(res), kind, res)


class TestEvalGate(EvalBase):
    def test_pass(self):
        self.bulk(50, 35)
        g = self.report({"gate_rate": "0.6", "gate_min_turns": "50"})["gate"]
        self.assertEqual(g["status"], "PASS")

    def test_fail_rate(self):
        self.bulk(50, 25)
        g = self.report({"gate_rate": "0.6"})["gate"]
        self.assertEqual(g["status"], "FAIL")

    def test_fail_too_few(self):
        self.bulk(10, 10)
        r = self.report({"gate_rate": "0.6", "gate_min_turns": "50"})
        self.assertEqual(r["gate"]["status"], "FAIL")
        self.assertEqual(r["gate"]["needs"], 40)
        self.assertIn("needs 40 more labelled turns", learn.eval_text(r))

    def test_unset(self):
        self.bulk(60, 60)
        r = self.report()
        self.assertEqual(r["gate"]["status"], "unset")
        txt = learn.eval_text(r)
        self.assertIn("gate not set", txt)
        self.assertNotIn("PASS", txt)
        self.assertNotIn("FAIL", txt)
        self.assertEqual(self.report({"gate_rate": ""})["gate"]["status"],
                         "unset")

    def test_no_labels(self):
        self.assertIn("no labels yet", learn.eval_text(self.report()))


class TestEvalHardening(EvalBase):
    def test_bad_jsonl_lines_skipped(self):
        self.bulk(3, 3)
        with self.decs.open("a") as f:
            f.write('{"ts": "trunc\n[1, 2]\n"str"\n')
        with self.labs.open("a") as f:
            f.write('{"ts": "x", "ref"\n42\n')
        r = self.report()
        self.assertEqual(r["total"]["labelled"], 3)

    def test_gate_rate_percent_string(self):
        self.bulk(50, 35)
        g = self.report({"gate_rate": "60%"})["gate"]
        self.assertEqual(g["status"], "PASS")
        self.assertAlmostEqual(g["rate"], 0.6)

    def test_gate_rate_float_value(self):
        self.bulk(50, 35)
        self.assertEqual(self.report({"gate_rate": 0.6})["gate"]["status"],
                         "PASS")

    def test_gate_rate_invalid(self):
        self.bulk(60, 60)
        for bad in ("abc", "60", "nan", "inf", "true", "-0.1", "150%"):
            r = self.report({"gate_rate": bad})
            self.assertEqual(r["gate"]["status"], "invalid", bad)
            txt = learn.eval_text(r)
            self.assertIn(repr(bad) if False else bad, txt)
            self.assertIn("invalid", txt)
            self.assertNotIn("PASS", txt)
            self.assertNotIn("FAIL", txt)
            self.assertIn('"status": "invalid"',
                          json.dumps(r["gate"]))

    def test_gate_min_turns_clamped(self):
        self.bulk(5, 5)
        g = self.report({"gate_rate": "0.5", "gate_min_turns": "0"})["gate"]
        self.assertEqual(g["min_turns"], 1)
        g = self.report({"gate_rate": "0.5", "gate_min_turns": "-9"})["gate"]
        self.assertEqual(g["min_turns"], 1)
        g = self.report({"gate_rate": "0.5", "gate_min_turns": "x"})["gate"]
        self.assertEqual(g["min_turns"], 50)

    def test_corrected_is_dictate(self):
        self.assertEqual(learn.turn_kind("CORRECTED foo"), "dictate")
        self.assertEqual(learn.turn_kind("OPENED x"), "other")


class TestEvalCli(EvalBase):
    def run_cli(self, *argv):
        import io
        from contextlib import redirect_stdout
        from wisp import cli
        buf = io.StringIO()
        with mock.patch.object(learn, "LABELS_FILE", self.labs), \
                mock.patch("wisp.config.DECISIONS", self.decs), \
                mock.patch("wisp.config.load_config",
                           return_value={"eval": {"gate_rate": "0.5"}}), \
                redirect_stdout(buf):
            code = cli.main(list(argv), host=None)
        return code, buf.getvalue()

    def test_json_matches(self):
        self.bulk(4, 3)
        code, out = self.run_cli("eval", "--json")
        self.assertEqual(code, 0)
        d = json.loads(out)
        d = d.get("data", d)
        self.assertEqual(d["total"]["labelled"], 4)
        self.assertAlmostEqual(d["total"]["rate"], 0.75)
        self.assertEqual(d["gate"]["status"], "FAIL")

    def test_text_exit_zero_on_fail(self):
        self.bulk(4, 3)
        code, out = self.run_cli("eval")
        self.assertEqual(code, 0)
        self.assertIn("answer", out)


class TestEvalMalformedInput(EvalBase):
    def test_non_string_result_counts_as_other(self):
        with self.decs.open("a") as f:
            f.write(json.dumps({"ts": "N1", "result": 7}) + "\n")
            f.write(json.dumps({"ts": "N2", "result": True}) + "\n")
        self.lab("N1", "correct")
        self.lab("N2", "incorrect")
        r = self.report()
        self.assertEqual(r["kinds"]["other"]["labelled"], 2)

    def test_malformed_ref_and_label_rows_are_skipped(self):
        self.dec("G1", "ANSWERED")
        self.lab("G1", "correct")
        with self.labs.open("a") as f:
            f.write(json.dumps({"ref": ["x"], "label": "correct"}) + "\n")
            f.write(json.dumps({"ref": "G1", "label": 5}) + "\n")
        r = self.report()
        self.assertEqual(r["total"]["labelled"], 1)
        self.assertEqual(r["total"]["correct"], 1)

    def test_undecodable_bytes_are_skipped(self):
        self.dec("U1", "ANSWERED")
        self.lab("U1", "correct")
        with self.labs.open("ab") as f:
            f.write(b"\xff\xfe not utf-8\n")
        r = self.report()
        self.assertEqual(r["total"]["labelled"], 1)


class TestBareLabelAlias(unittest.TestCase):
    def test_bare_label_shows_the_eval(self):
        from wisp import cli
        self.assertEqual(cli.ALIASES["label"]([]), ["eval"])
        self.assertEqual(cli.ALIASES["label"](["correct"]),
                         ["label", "set", "correct"])


class TestEvalMisses(EvalBase):
    def dect(self, ref, result, transcript):
        with self.decs.open("a") as f:
            f.write(json.dumps({"ts": ref, "turn": f"turn-{ref}",
                                "result": result,
                                "transcript": transcript}) + "\n")

    def test_groups_misses_by_kind_and_pattern_biggest_first(self):
        self.dect("T1", "ACTED (3 steps): opened browseros", "open my email")
        self.dect("T2", "ACTED (7 steps): opened browseros", "open mail")
        self.dect("T3", "ANSWERED", "what time is it")
        self.dect("T4", "ACTED (2 steps): ok", "open firefox")
        for r, lab in (("T1", "incorrect"), ("T2", "corrected-by-retry"),
                       ("T3", "incorrect"), ("T4", "correct")):
            self.lab(r, lab)
        rows = learn.eval_misses(self.decs, self.labs)
        self.assertEqual([(g["kind"], g["count"]) for g in rows],
                         [("act", 2), ("answer", 1)])
        self.assertEqual(rows[0]["retried"], 1)
        self.assertEqual(rows[0]["examples"], ["open my email", "open mail"])
        self.assertIn("2x act", learn.misses_text(rows))

    def test_latest_label_wins_and_clean_run_reports_none(self):
        self.dect("T1", "ANSWERED", "q")
        self.lab("T1", "incorrect")
        self.lab("T1", "correct")
        rows = learn.eval_misses(self.decs, self.labs)
        self.assertEqual(rows, [])
        self.assertIn("no misses", learn.misses_text(rows))

    def test_unlabelled_lists_newest_first_and_skips_labelled(self):
        self.dect("2026-10-27T10:00:00", "ANSWERED", "old")
        self.dect("2026-10-27T11:00:00", "ACTED (1 steps): x", "new")
        self.dect("2026-10-27T12:00:00", "ANSWERED", "done")
        self.dect("2026-10-27T13:00:00", "", "no result")
        self.lab("2026-10-27T12:00:00", "correct")
        rows = learn.eval_unlabelled(self.decs, self.labs, limit=5)
        self.assertEqual([r["transcript"] for r in rows], ["new", "old"])
        self.assertEqual(rows[0]["kind"], "act")
        self.assertEqual(len(learn.eval_unlabelled(self.decs, self.labs,
                                                   limit=1)), 1)
        self.assertIn("unlabelled turns", learn.unlabelled_text(rows))

    def test_cli_flags(self):
        self.dect("T1", "ACTED (3 steps): x", "open my email")
        self.lab("T1", "incorrect")
        self.dect("T2", "ANSWERED", "hi")
        t = TestEvalCli("test_json_matches")
        t.decs, t.labs = self.decs, self.labs
        code, out = t.run_cli("eval", "--misses", "--json")
        self.assertEqual(code, 0)
        d = json.loads(out)
        d = d.get("data", d)
        self.assertEqual(d["misses"][0]["count"], 1)
        code, out = t.run_cli("eval", "--unlabelled")
        self.assertIn("hi", out)


if __name__ == "__main__":
    unittest.main()
