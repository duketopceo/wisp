import pathlib
import sys
import unittest

sys.path.insert(0, ".")
from wisp import engine_core
from wisp.actloop import turn


def _skip_without_core(test):
    if engine_core.core_binary() is None:
        test.skipTest("wispd engine core binary is not built")
    return test


class TestEngineSession(unittest.TestCase):

    def setUp(self):
        _skip_without_core(self)
        self.s = engine_core.Session("save the form", max_turns=4)
        self.addCleanup(self.s.close)

    def observe(self, sid, lines, partial=False):
        return self.s.observe({
            "id": sid, "source": "window", "partial": partial,
            "title": "", "app": "", "lines": lines, "fixed": [],
            "terminal": [], "fields": [], "hidden_child_exposed": False,
        })

    def test_scripted_task_completes_with_a_receipt(self):
        self.observe("s1", ["form"])
        self.s.begin_turn()
        click = {"x": 10, "y": 20}
        self.assertEqual(self.s.command("click", click)["decision"], "act")
        self.s.guard(True)
        self.s.acted(True, True, "clicked save")
        self.assertEqual(self.s.command("click", click)["decision"],
                         "reobserve")
        self.observe("s2", ["Saved"])
        self.s.begin_turn()
        self.assertEqual(self.s.command("click", click)["decision"], "act")
        self.s.guard(True)
        self.s.acted(False, True, "already showing saved")
        self.observe("s3", ["Saved"])
        proof = self.s.proof([{"kind": "shows", "text": "Saved"}])
        self.assertTrue(proof["passed"])
        receipt = self.s.finish("completed", "saved the form")
        self.assertEqual(receipt["status"], "completed")
        self.assertEqual(receipt["summary"], "saved the form")
        self.assertEqual(receipt["steps"][0]["status"], "done")
        self.assertEqual(receipt["final_snapshot_id"], "s3")
        self.assertGreaterEqual(receipt["proofs"], 1)

    def test_guard_denial_stops_before_action(self):
        self.observe("s1", ["danger"])
        self.s.begin_turn()
        self.assertEqual(self.s.command("click", {"x": 1, "y": 2})["decision"],
                         "act")
        events = self.s.guard(False, "needs approval", True)
        self.assertTrue(any(e["type"] == "guard_denied" and e["stopped"]
                            for e in events))
        with self.assertRaises(engine_core.EngineCoreError):
            self.s.acted(True, True, "must not run")
        receipt = self.s.finish("blocked", "needs approval")
        self.assertEqual(receipt["status"], "blocked")
        self.assertEqual(receipt["steps"][0]["status"], "denied")

    def test_lost_observation_forces_reobserve(self):
        self.observe("s1", ["before"])
        self.s.begin_turn()
        click = {"x": 1, "y": 2}
        self.assertEqual(self.s.command("click", click)["decision"], "act")
        self.s.guard(True)
        self.s.acted(True, True, "changed")
        stale = self.s.command("click", click)
        self.assertEqual(stale["decision"], "reobserve")
        self.observe("s2", ["after"])
        self.assertEqual(self.s.command("click", click)["decision"], "act")
        with self.assertRaises(engine_core.EngineCoreError):
            self.observe("s2", ["duplicate"])
        self.s.reject("stale pending cleared")
        self.s.finish("failed", "done")

    def test_browser_command_and_dom_proof(self):
        from wisp import browser_proof
        self.observe("w1", ["desktop page"])
        self.s.begin_turn()
        decision = self.s.command("browser", {"arg": "snapshot"},
                                  "browser snapshot")
        self.assertEqual(decision["decision"], "act")
        self.s.guard(True)
        self.s.acted(True, True, "OK (browser, 1 steps)")
        dom = browser_proof.dom_observation("d1", {
            "ready": True, "url": "https://example.test",
            "title": "Saved", "text": "Saved the form"})
        self.s.observe(dom)
        proof = self.s.proof([{"kind": "browser_dom", "text": "Saved"}])
        self.assertTrue(proof["passed"], proof)
        bad = self.s.proof([{"kind": "browser_dom", "text": "Missing"}])
        self.assertFalse(bad["passed"])
        self.assertIn("does not show", bad["reason"])
        receipt = self.s.finish("completed", "saved")
        self.assertEqual(receipt["status"], "completed")

    def test_missing_binary_is_unavailable(self):
        with self.assertRaises(engine_core.EngineCoreUnavailable):
            engine_core.Session("x", binary=pathlib.Path("/nonexistent/wispd"))
        self.assertIsNone(engine_core.open_session(
            "x", binary=pathlib.Path("/nonexistent/wispd")))

    def test_trace_observation_drops_blank_lines(self):
        obs = engine_core.observation_from_text("s1", "a\n\n b \n")
        self.assertEqual(obs["lines"], ["a", " b "])
        self.assertEqual(obs["source"], "window")


class TestReceiptOutcome(unittest.TestCase):

    def test_outcomes_map_from_python_results(self):
        cases = {
            "ACTED (2 steps): ok": "completed",
            "UNPROVEN (1 steps): no": "unproven",
            "INTERRUPTED (user)": "interrupted",
            "ABORTED (repeated failures): x": "failed",
            "STALLED (stuck: no progress)": "failed",
            "budget: >30s": "limit",
        }
        for text, expected in cases.items():
            self.assertEqual(turn._receipt_outcome(text)[0], expected)


if __name__ == "__main__":
    unittest.main()
