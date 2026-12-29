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
        self.tasks.write_text('{"id":"one"}\n')
        self.good = {
            "date": "2026-12-29",
            "provider": "openrouter",
            "model": "google/gemini-3.5-flash-lite",
            "provider_pin": "openrouter:test-upstream-pin",
            "owner_labelled": True,
            "task_set": {
                "path": "tasks.jsonl",
                "sha256": hashlib.sha256(self.tasks.read_bytes()).hexdigest(),
            },
            "wisp": {"first_try_passed": 18, "cases_run": 30,
                     "false_done": 0},
            "opensky": {"first_try_passed": 10, "cases_run": 30},
        }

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
        self.assertTrue(any("below 60%" in e for e in
                            self.errors(wisp={"first_try_passed": 17})))

    def test_any_false_done_refuses(self):
        self.assertTrue(any("false done" in e for e in
                            self.errors(wisp={"false_done": 1})))

    def test_tie_or_loss_to_opensky_refuses(self):
        self.assertTrue(self.errors(opensky={"first_try_passed": 18}))
        self.assertTrue(self.errors(opensky={"first_try_passed": 20}))

    def test_under_thirty_cases_refuses(self):
        self.assertTrue(self.errors(wisp={"cases_run": 29,
                                           "first_try_passed": 18},
                                    opensky={"cases_run": 29}))

    def test_unpinned_or_unlabelled_tasks_refuse(self):
        for key, value in (("provider_pin", ""), ("owner_labelled", False)):
            record = json.loads(json.dumps(self.good))
            record[key] = value
            self.assertTrue(G.decide(record, self.root), key)

    def test_task_hash_and_provider_are_checked(self):
        self.assertTrue(any("sha256" in e for e in
                            self.errors(task_set={"path": "tasks.jsonl",
                                                  "sha256": "0" * 64})))
        self.assertTrue(any("provider" in e for e in self.errors(provider="")))
        self.assertTrue(any("model" in e for e in self.errors(model="")))

    def test_missing_arms_refuse(self):
        record = json.loads(json.dumps(self.good))
        del record["opensky"]
        self.assertTrue(G.decide(record, self.root))


if __name__ == "__main__":
    unittest.main()
