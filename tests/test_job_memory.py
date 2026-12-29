
import pathlib
import tempfile
import unittest
from unittest import mock

from wisp import job_memory as jm, tools


class JobMemoryTest(unittest.TestCase):
    def setUp(self):
        self.out = pathlib.Path(tempfile.mkdtemp()) / "run-1" / "out"
        self.out.mkdir(parents=True)

    def test_write_then_read_round_trips(self):
        self.assertTrue(jm.write(self.out, "goal: the invoice fix"))
        self.assertEqual(jm.read(self.out), "goal: the invoice fix")

    def test_absent_file_reads_none(self):
        self.assertIsNone(jm.read(self.out))

    def test_empty_write_is_refused_and_keeps_the_old(self):
        jm.write(self.out, "goal: x")
        self.assertFalse(jm.write(self.out, "   "))
        self.assertEqual(jm.read(self.out), "goal: x")

    def test_overlong_text_is_capped(self):
        body = "r" * (jm.MEMORY_MAX_CHARS + 100)
        self.assertTrue(jm.write(self.out, body))
        self.assertEqual(len(jm.read(self.out)), jm.MEMORY_MAX_CHARS)

    def test_write_replaces_whole_no_merging(self):
        jm.write(self.out, "goal: a\nrule: b")
        jm.write(self.out, "goal: c")
        self.assertEqual(jm.read(self.out), "goal: c")

    def test_job_dir_is_the_task_dir_not_data_dir(self):
        self.assertEqual(jm.job_dir(self.out), self.out.parent)
                                                  
        agent_out = self.out.parent.parent / "agents" / "scout" / "output"
        self.assertEqual(jm.job_dir(agent_out), agent_out.parent)

    def test_reminder_shapes_the_message(self):
        self.assertIsNone(jm.reminder(self.out))
        jm.write(self.out, "goal: a")
        rem = jm.reminder(self.out)
        self.assertIn("memory_save", rem)
        self.assertIn("goal: a", rem)

    def test_memory_save_tool_routes_through_wisp_out_dir(self):
        with mock.patch.dict("os.environ", {"WISP_OUT_DIR": str(self.out)}):
            out = tools.run("memory_save", "goal: the lidar fix", {})
            self.assertIn("OK", out)
            self.assertEqual(jm.read(self.out), "goal: the lidar fix")

    def test_memory_save_without_a_job_folder_fails(self):
        env = {k: v for k, v in __import__("os").environ.items()
               if k != "WISP_OUT_DIR"}
        with mock.patch.dict("os.environ", env, clear=True):
            self.assertIn("FAIL", tools.run("memory_save", "goal: x", {}))

    def test_memory_save_refuses_an_empty_file(self):
        with mock.patch.dict("os.environ", {"WISP_OUT_DIR": str(self.out)}):
            self.assertIn("FAIL", tools.run("memory_save", "  ", {}))


if __name__ == "__main__":
    unittest.main()
