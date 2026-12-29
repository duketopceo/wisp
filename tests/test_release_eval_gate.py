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
        for number in range(30):
            cases.append(json.dumps({
                "id": f"case-{number:02d}",
                "goal": f"do thing {number}",
                "check": {"type": "flag"},
                "held_out": True,
            }))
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
        rows = [json.dumps({
            "case": f"case-{number:02d}",
            "passed": number - start < passed,
            "false_done": number - start < false_done,
            **({"rep": 1} if name == "wisp" else {}),
        }) for number in range(start, start + count)]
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

    def test_missing_arms_refuse(self):
        record = json.loads(json.dumps(self.good))
        del record["opensky"]
        self.assertTrue(G.decide(record, self.root))


if __name__ == "__main__":
    unittest.main()
