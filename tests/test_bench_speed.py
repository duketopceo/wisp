#!/usr/bin/env python3
"""U15: the offline latency bench is deterministic, fast, and catches a
slowed settle frame or a lane that regressed to a model call."""
import json
import pathlib
import subprocess
import sys
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import bench_speed as bs  # noqa: E402


class BenchSpeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = json.loads(bs.BASELINE.read_text())

    def test_same_seed_is_byte_identical(self):
        self.assertEqual(bs.dumps(bs.run(1)), bs.dumps(bs.run(1)))
        self.assertNotEqual(bs.dumps(bs.run(1)), bs.dumps(bs.run(2)))

    def test_five_scenarios_thirty_runs(self):
        rep = bs.run()
        self.assertEqual(set(rep["scenarios"]), {
            "answer", "click", "element_press", "scroll", "instant"})
        self.assertEqual(rep["runs"], 30)

    def test_baseline_matches_the_current_run(self):
        self.assertEqual(bs.compare(bs.run(), self.baseline), [])

    def test_a_frame_slowdown_of_20_percent_fails(self):
        bad = bs.compare(bs.run(slow={"frame": 1.2}), self.baseline)
        self.assertTrue(any(b.startswith("click:") for b in bad), bad)

    def test_unslowed_costs_do_not_trip_other_scenarios(self):
        bad = bs.compare(bs.run(slow={"frame": 1.2}), self.baseline)
        self.assertFalse(any(b.startswith(("answer:", "instant:",
                                           "element_press:")) for b in bad))

    def test_instant_makes_no_model_call_and_press_takes_no_frame(self):
        sc = bs.run()["scenarios"]
        self.assertEqual(sc["instant"]["model_calls_per_run"], 0)
        self.assertNotIn("first_token", sc["instant"]["steps"])
        self.assertNotIn("frame", sc["element_press"]["steps"])
        self.assertIn("table_read", sc["element_press"]["steps"])
        self.assertEqual(sc["click"]["steps"].count("frame"), 2)

    def test_lanes_come_from_the_real_router(self):
        self.assertEqual(bs.lane("zoom in"), "instant")
        self.assertEqual(bs.lane("scroll down to the bottom"), "model")
        self.assertEqual(bs.lane("click the save button"), "model")

    def test_an_instant_lane_regressed_to_a_model_call_fails(self):
        from unittest import mock
        with mock.patch.object(bs, "lane", return_value="model"):
            rep = bs.run()
        self.assertGreater(rep["scenarios"]["instant"]["model_calls_per_run"], 0)
        self.assertTrue(any(b.startswith("instant:")
                            for b in bs.compare(rep, self.baseline)))

    def _plan_under(self, name, forced):
        from unittest import mock
        with mock.patch.object(bs, "lane", return_value=forced):
            return bs.run()["scenarios"][name]

    def test_every_scenario_plan_follows_the_lane(self):
        """Forcing a different lane changes the plan and model-call count of
        EVERY scenario, not just instant."""
        real = bs.run()["scenarios"]
        for name in bs.SCENARIOS:
            with self.subTest(name):
                realln = bs.lane(bs.SCENARIOS[name])
                other = "instant" if realln != "instant" else "model"
                got = self._plan_under(name, other)
                self.assertNotEqual(got["steps"], real[name]["steps"])
                self.assertNotEqual(got["model_calls_per_run"],
                                    real[name]["model_calls_per_run"])

    def test_scroll_click_press_forced_instant_drop_their_model_calls(self):
        for name in ("scroll", "click", "element_press"):
            with self.subTest(name):
                got = self._plan_under(name, "instant")
                self.assertEqual(got["model_calls_per_run"], 0)
                self.assertEqual(got["steps"], ["stt", "ack"])

    def test_answer_forced_to_the_act_loop_adds_a_frame_and_fails(self):
        got = self._plan_under("answer", "model")
        self.assertIn("frame", got["steps"])
        self.assertTrue(any(b.startswith("answer:") for b in
                            bs.compare({"scenarios": {"answer": got}},
                                       self.baseline)))

    def test_click_forced_to_answer_lane_loses_its_decider(self):
        got = self._plan_under("click", "answer")
        self.assertNotIn("decider", got["steps"])

    def test_decider_cost_reads_an_optional_probe_p50(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "p.json"
            self.assertEqual(bs.decider_ms(p), 800)          # absent
            p.write_text("not json")
            self.assertEqual(bs.decider_ms(p), 800)          # corrupt
            p.write_text('{"p50_ms": 650}')
            self.assertEqual(bs.decider_ms(p), 650)

    def test_whole_bench_runs_under_five_seconds_and_never_sleeps(self):
        from unittest import mock
        t0 = time.monotonic()
        with mock.patch("time.sleep", side_effect=AssertionError("slept")):
            bs.run()
        self.assertLess(time.monotonic() - t0, 5.0)

    def test_check_mode_exits_zero_on_the_committed_baseline(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" /
                                                "bench_speed.py"), "--check"],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
