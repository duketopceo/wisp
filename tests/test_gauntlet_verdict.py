import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "gauntlet_verdict", ROOT / "scripts" / "gauntlet_verdict.py")
gv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gv)

CASES = {f"c{i}": "terminal" if i < 3 else "browser" for i in range(12)}


def row(case, arm, rep, ok, *, false_done=False, refuse=0, result=None,
        n=1):
    said = result or ("ACTED (1 steps): done" if ok else "ABORTED (x)")
    return {"case": case, "arm": arm, "rep": rep, "n": n, "success": ok,
            "false_done": false_done, "clicks": {"would_refuse": refuse},
            "row": {"result": said}}


def rows(v2, v3, reps=5, **kw):
    out = []
    for case in CASES:
        for rep in range(1, reps + 1):
            out.append(row(case, "act-v2", rep, rep <= v2(case)))
            out.append(row(case, "act-v3", rep, rep <= v3(case), **kw))
    return out


class Verdict(unittest.TestCase):
    def judge(self, got, exposed=()):
        return gv.judge(got, CASES, exposed)

    def test_a_clear_win_meets_both_rules(self):
        v = self.judge(rows(lambda c: 2, lambda c: 4))
        self.assertEqual((v["r7"], v["r14"], v["flip"]),
                         ("met", "met", True))

    def test_a_run_short_of_its_own_repeat_count_is_inconclusive(self):
        got = rows(lambda c: 2, lambda c: 4)
        for repeats, want in ((5, "met"), (6, "inconclusive")):
            for r in got:
                r["repeats"] = repeats
            self.assertEqual(self.judge(got)["r7"], want)

    def test_an_unfinished_run_does_not_settle_r14(self):
        got = [r for r in rows(lambda c: 2, lambda c: 4)
               if r["case"] == "c5" or r["rep"] < 5]
        v = self.judge(got)
        self.assertEqual((v["r14"], v["flip"]), ("inconclusive", False))
        next(r for r in got if r["case"] == "c0"
             and r["arm"] == "act-v3")["false_done"] = True
        self.assertEqual(self.judge(got)["r14"], "not met")

    def test_a_terminal_false_done_shows_when_no_case_is_complete(self):
        got = rows(lambda c: 2, lambda c: 4, reps=4)
        next(r for r in got if r["case"] == "c0"
             and r["arm"] == "act-v3")["false_done"] = True
        v = self.judge(got)
        self.assertEqual(v["r14"], "not met")
        self.assertIn("v3 false done in all terminal cases: 1", gv.render(v))

    def test_a_ten_point_gain_on_few_cases_is_not_enough(self):
        big = ("c0", "c1", "c2")
        v = self.judge(rows(lambda c: 0 if c in big else 5, lambda c: 5))
        self.assertEqual(v["wins"], 3)
        self.assertEqual(v["r7"], "not met")

    def test_exactly_ten_points_counts(self):
        up = ("c0", "c1", "c2", "c3", "c4", "c5")
        v = self.judge(rows(lambda c: 3, lambda c: 4 if c in up else 3))
        self.assertAlmostEqual(v["gain"], 10.0)
        self.assertEqual(v["r7"], "met")

    def test_more_false_done_fails(self):
        got = rows(lambda c: 2, lambda c: 4)
        got[-1]["false_done"] = True
        self.assertEqual(self.judge(got)["r7"], "not met")

    def test_wins_that_need_refused_clicks_fail_the_strict_rate(self):
        got = rows(lambda c: 2, lambda c: 4, refuse=1)
        self.assertEqual(self.judge(got)["r7"], "not met")

    def test_too_few_repeats_or_a_missing_case_is_inconclusive(self):
        got = rows(lambda c: 2, lambda c: 4)
        self.assertEqual(self.judge(got[:-2])["r7"], "inconclusive")
        some = [r for r in got if r["case"] != "c5"]
        v = self.judge(some)
        self.assertEqual((v["r7"], v["short"]), ("inconclusive", ["c5"]))

    def test_arms_with_different_repeats_are_inconclusive(self):
        got = rows(lambda c: 2, lambda c: 4)
        extra = got + [row("c0", "act-v2", 6, True)]
        self.assertEqual(self.judge(extra)["r7"], "inconclusive")
        swapped = [r | {"rep": 7} if (r["case"], r["arm"], r["rep"])
                   == ("c4", "act-v3", 5) else r for r in got]
        v = self.judge(swapped)
        self.assertEqual((v["r7"], v["short"], v["flip"]),
                         ("inconclusive", ["c4"], False))

    def test_repeats_of_another_arm_do_not_matter(self):
        got = rows(lambda c: 2, lambda c: 4)
        got += [row("c0", "hybrid", rep, True) for rep in range(1, 7)]
        self.assertEqual(self.judge(got)["r7"], "met")

    def test_a_false_done_in_an_unfinished_terminal_case_still_counts(self):
        got = rows(lambda c: 2, lambda c: 4)
        got = [r for r in got if (r["case"], r["rep"]) != ("c0", 5)]
        self.assertEqual(self.judge(got)["r14"], "inconclusive")
        got[1]["false_done"] = True
        self.assertEqual((got[1]["case"], got[1]["arm"]), ("c0", "act-v3"))
        v = self.judge(got)
        self.assertEqual((v["terminal_false_done"], v["r14"]),
                         (1, "not met"))

    def test_a_win_that_rests_on_exposed_cases_is_inconclusive(self):
        up = ("c0", "c1", "c2", "c3")
        got = rows(lambda c: 0 if c in up else 4, lambda c: 5 if c in up
                   else 4)
        self.assertEqual(self.judge(got)["r7"], "met")
        v = self.judge(got, exposed=("c0", "c1"))
        self.assertEqual((v["r7"], v["flip"]), ("inconclusive", False))

    def test_unproven_passes_are_limited_to_one_in_four(self):
        got = rows(lambda c: 2, lambda c: 5)
        v3 = [r for r in got if r["arm"] == "act-v3"]
        for r in v3[:15]:
            r["row"]["result"] = "UNPROVEN (1 steps): could not confirm"
        v = self.judge(got)
        self.assertEqual((v["unproven"], v["passed"], v["r14"]),
                         (15, 60, "met"))
        self.assertEqual(v["unproven_by_app"]["terminal"], (15, 15))
        v3[15]["row"]["result"] = "UNPROVEN (1 steps): could not confirm"
        v = self.judge(got)
        self.assertEqual((v["r14"], v["flip"]), ("not met", False))

    def test_a_failed_unproven_run_is_not_counted(self):
        got = rows(lambda c: 2, lambda c: 4)
        for r in got:
            if r["arm"] == "act-v3" and not r["success"]:
                r["row"]["result"] = "UNPROVEN (1 steps): no"
        self.assertEqual(self.judge(got)["unproven"], 0)

    def test_a_false_done_in_a_terminal_blocks_the_default(self):
        got = rows(lambda c: 2, lambda c: 4)
        for r in got:
            if r["case"] == "c0" and r["rep"] == 5:
                r["false_done"] = True
        v = self.judge(got)
        self.assertEqual((v["r7"], v["r14"]), ("met", "not met"))

    def test_v2_winning_by_the_margin_says_stop(self):
        v = self.judge(rows(lambda c: 5, lambda c: 1))
        self.assertTrue(v["stop"])
        self.assertFalse(self.judge(rows(lambda c: 3, lambda c: 3))["stop"])

    def test_learning_runs_are_ignored(self):
        got = rows(lambda c: 2, lambda c: 4)
        got += [row("c0", "act-v2", r, True, n=2) for r in range(1, 6)]
        self.assertEqual(self.judge(got)["rate"]["act-v2"], 40.0)


class Load(unittest.TestCase):
    def run_dir(self, name, commit, got):
        d = pathlib.Path(self.tmp.name) / name
        d.mkdir()
        (d / "rows.jsonl").write_text("".join(
            json.dumps(r) + "\n" for r in got), encoding="utf-8")
        if commit:
            (d / "run.json").write_text(json.dumps({"commit": commit, "repeats": 6}),
                                        encoding="utf-8")
        return d

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_runs_from_one_commit_combine(self):
        a = self.run_dir("a", "abc", [row("c0", "act-v2", 1, True)])
        b = self.run_dir("b", "abc", [row("c1", "act-v2", 1, True)])
        got = gv.load([a, b])
        self.assertEqual([r["repeats"] for r in got], [6, 6])

    def test_other_commits_unknown_commits_and_repeats_are_refused(self):
        a = self.run_dir("a", "abc", [row("c0", "act-v2", 1, True)])
        for name, commit, got in (
                ("b", "def", [row("c1", "act-v2", 1, True)]),
                ("e", "abc-dirty", [row("c1", "act-v2", 1, True)]),
                ("c", "", [row("c1", "act-v2", 1, True)]),
                ("d", "abc", [row("c0", "act-v2", 1, False)])):
            with self.subTest(name), self.assertRaises(ValueError):
                gv.load([a, self.run_dir(name, commit, got)])


if __name__ == "__main__":
    unittest.main()
