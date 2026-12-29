#!/usr/bin/env python3
import hashlib
import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "release_eval_gate", ROOT / "scripts" / "release" / "eval_gate.py")
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.tasks = self.root / "tasks.jsonl"
        cases = []
        self.cases = []
        for number in range(30):
            case = {
                "id": f"case-{number:02d}",
                "goal": f"do thing {number}",
                "check": {"type": "flag"},
                "held_out": True,
            }
            self.cases.append(case)
            cases.append(json.dumps(case))
        self.tasks.write_text("# comment\n" + "\n".join(cases) + "\n")
        self.write_rows("wisp", 18)
        self.write_rows("opensky", 10)
        self.good = {
            "date": "2026-12-29",
            "provider": "openrouter",
            "model": "google/gemini-3.5-flash-lite",
            "provider_pin": "openrouter:provider=test-upstream;allow_fallbacks=false",
            "owner_labelled": True,
            "task_set": {
                "path": "tasks.jsonl",
                "sha256": self.hash(self.tasks),
            },
            "wisp": {"first_try_passed": 18, "cases_run": 30,
                     "false_done": 0, "rows": self.rows_ref("wisp")},
            "opensky": {"first_try_passed": 10, "cases_run": 30,
                        "rows": self.rows_ref("opensky")},
        }

    @staticmethod
    def hash(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def rows_ref(self, name):
        path = self.root / f"{name}-rows.jsonl"
        return {"path": path.name, "sha256": self.hash(path)}

    def write_rows(self, name, passed, false_done=0, count=30, start=0):
        path = self.root / f"{name}-rows.jsonl"
        rows = []
        for number in range(start, start + count):
            case = (self.cases[number] if number < len(self.cases) else {
                "id": f"case-{number:02d}", "goal": f"do thing {number}",
                "check": {"type": "flag"}, "held_out": True})
            rows.append(json.dumps({
            "case": case["id"],
            "n": 1, "rep": 1,
            "case_sha256": G.case_digest(case),
            "passed": number - start < passed,
            "false_done": number - start < false_done,
            **({"providers": ["test-upstream"], "model_calls": 1}
               if name == "opensky" else {}),
            }))
        path.write_text("\n".join(rows) + "\n")

    def errors(self, **changes):
        record = json.loads(json.dumps(self.good))
        for key, value in changes.items():
            if isinstance(value, dict) and key in ("wisp", "opensky"):
                record[key].update(value)
            else:
                record[key] = value
        return G.decide(record, self.root)

    def test_passing_counts(self):
        self.assertEqual(self.errors(), [])

    def test_below_sixty_percent_refuses(self):
        self.write_rows("wisp", 17)
        errs = self.errors(wisp={"first_try_passed": 17,
                                 "rows": self.rows_ref("wisp")})
        self.assertTrue(any("below 60%" in e for e in errs), errs)

    def test_any_false_done_refuses(self):
        self.write_rows("wisp", 18, false_done=1)
        errs = self.errors(wisp={"false_done": 1,
                                 "rows": self.rows_ref("wisp")})
        self.assertTrue(any("false done" in e for e in errs), errs)

    def test_tie_or_loss_to_opensky_refuses(self):
        for passed in (18, 20):
            self.write_rows("opensky", passed)
            errs = self.errors(opensky={
                "first_try_passed": passed,
                "rows": self.rows_ref("opensky")})
            self.assertTrue(errs)

    def test_under_thirty_cases_refuses(self):
        self.write_rows("wisp", 18, count=29)
        self.write_rows("opensky", 10, count=29)
        errs = self.errors(
            wisp={"first_try_passed": 18, "cases_run": 29,
                  "rows": self.rows_ref("wisp")},
            opensky={"cases_run": 29, "rows": self.rows_ref("opensky")})
        self.assertTrue(any("at least 30" in e for e in errs), errs)

    def test_unpinned_or_unlabelled_tasks_refuse(self):
        for key, value in (("provider_pin", ""), ("owner_labelled", False)):
            self.assertTrue(self.errors(**{key: value}), key)

    def test_provider_pin_needs_explicit_no_fallback_pin(self):
        for pin in ("google/gemini-3.5-flash-lite", "openrouter", "auto",
                    "openrouter:provider=Google AI Studio"):
            self.assertTrue(any("provider_pin" in e for e in
                                self.errors(provider_pin=pin)), pin)

    def test_task_hash_and_provider_are_checked(self):
        self.assertTrue(any("sha256" in e for e in
                            self.errors(task_set={"path": "tasks.jsonl",
                                                  "sha256": "0" * 64})))
        self.assertTrue(any("provider" in e for e in self.errors(provider="")))
        self.assertTrue(any("model" in e for e in self.errors(model="")))

    def test_battery_must_hold_thirty_held_out_valid_cases(self):
        self.tasks.write_text('{"id":"one","goal":"x","check":{"type":"flag"},'
                              '"held_out":true}\n')
        errs = self.errors(task_set={
            "path": "tasks.jsonl", "sha256": self.hash(self.tasks)})
        self.assertTrue(any("at least 30" in e for e in errs), errs)
        self.tasks.write_text((
            '{"id":"one","goal":"x","check":{"type":"flag"},'
            '"held_out":false}\n'))
        errs = self.errors(task_set={
            "path": "tasks.jsonl", "sha256": self.hash(self.tasks)})
        self.assertTrue(any("not held out" in e for e in errs), errs)

    def test_counts_must_match_per_case_rows(self):
        errs = self.errors(wisp={"first_try_passed": 19})
        self.assertTrue(any("do not match its run records" in e for e in errs))
        errs = self.errors(wisp={"rows": {"path": "wisp-rows.jsonl",
                                          "sha256": "0" * 64}})
        self.assertTrue(any("sha256 does not match" in e for e in errs))

    def test_rows_must_match_battery_and_be_unique(self):
        self.write_rows("wisp", 18, start=1)
        errs = self.errors(wisp={"rows": self.rows_ref("wisp")})
        self.assertTrue(any("do not match the frozen task set" in e for e in errs))
        path = self.root / "wisp-rows.jsonl"
        lines = path.read_text().splitlines()
        path.write_text("\n".join([lines[0]] + lines) + "\n")
        errs = self.errors(wisp={"rows": self.rows_ref("wisp")})
        self.assertTrue(any("duplicate case ids" in e for e in errs), errs)

    def test_row_path_cannot_escape_repository(self):
        errs = self.errors(wisp={"rows": {"path": "../wisp-rows.jsonl",
                                          "sha256": "0" * 64}})
        self.assertTrue(any("inside the repository" in e for e in errs), errs)

    def test_first_try_requires_n_and_rep_for_both_arms(self):
        path = self.root / "opensky-rows.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        del rows[0]["n"]
        rows[1]["rep"] = 2
        rows[2]["n"] = 2
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        errs = self.errors(opensky={"rows": self.rows_ref("opensky")})
        self.assertEqual(sum("not first try" in e for e in errs), 3, errs)

    def test_row_case_digest_must_match_battery(self):
        path = self.root / "wisp-rows.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[0]["case_sha256"] = "0" * 64
        del rows[1]["case_sha256"]
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        errs = self.errors(wisp={"rows": self.rows_ref("wisp")})
        self.assertEqual(sum("case_sha256" in e for e in errs), 2, errs)

    def test_opensky_providers_must_match_pin(self):
        path = self.root / "opensky-rows.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[0]["providers"] = ["Google AI Studio"]
        rows[1]["providers"] = []
        rows[2]["providers"] = ["test-upstream", "other"]
        del rows[3]["providers"]
        rows[4]["providers"] = [1]
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        errs = self.errors(opensky={"rows": self.rows_ref("opensky")})
        self.assertTrue(any("other than the pinned" in e for e in errs), errs)
        self.assertTrue(any("no provider metadata" in e for e in errs), errs)
        self.assertTrue(any("needs providers metadata" in e for e in errs), errs)
        self.assertTrue(any("providers must be a string list" in e for e in errs), errs)

    def test_wisp_providers_detect_contradiction_when_present(self):
        path = self.root / "wisp-rows.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[0]["providers"] = ["other"]
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        errs = self.errors(wisp={"rows": self.rows_ref("wisp")})
        self.assertTrue(any("other than the pinned" in e for e in errs), errs)

    def test_case_digest_matches_gauntlet_canonical_form(self):
        sample = {"id": "x", "goal": "g", "check": {"type": "flag"},
                  "held_out": True}
        expected = hashlib.sha256(
            b'{"check":{"type":"flag"},"goal":"g","held_out":true,"id":"x"}'
        ).hexdigest()
        self.assertEqual(G.case_digest(sample), expected)

    def test_missing_arms_refuse(self):
        record = json.loads(json.dumps(self.good))
        del record["opensky"]
        self.assertTrue(G.decide(record, self.root))


if __name__ == "__main__":
    unittest.main()
