import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ScriptFailuresTest(unittest.TestCase):
    def setUp(self):
        self.mod = load("check_script_failures",
                        ROOT / "scripts" / "check-script-failures.py")

    def test_flags_a_real_swallow(self):
        hits = self.mod.offences("create-dmg x || true\n")
        self.assertEqual(len(hits), 1)

    def test_flags_with_whitespace(self):
        self.assertEqual(len(self.mod.offences("cmd  ||  true\n")), 1)

    def test_ignores_words_that_start_with_true(self):
        self.assertEqual(self.mod.offences("cmd || trueish\n"), [])
        self.assertEqual(self.mod.offences("cmd || truecount=1\n"), [])

    def test_ignores_comments(self):
        self.assertEqual(self.mod.offences("# never write || true here\n"), [])

    def test_passes_clean_script(self):
        self.assertEqual(self.mod.offences("set -euo pipefail\nls\n"), [])


class WorkflowEnvExprTest(unittest.TestCase):
    def setUp(self):
        self.mod = load("check_workflow_envexprs",
                        ROOT / "scripts" / "check-workflow-envexprs.py")

    def doc(self, env_value):
        return {"jobs": {"j": {"env": {"X": env_value}}}}

    def test_flags_env_context_in_job_env(self):
        bad = self.mod.job_env_keys(self.doc("Wisp-${{ env.RELEASE_TAG }}.dmg"))
        self.assertIn("j", bad)

    def test_allows_github_context(self):
        self.assertEqual(
            self.mod.job_env_keys(self.doc("${{ github.ref_name }}")), {})

    def test_allows_plain_values(self):
        self.assertEqual(self.mod.job_env_keys(self.doc("Wisp.dmg")), {})

    def test_no_job_env_block(self):
        self.assertEqual(self.mod.job_env_keys({"jobs": {"j": {}}}), {})

    def test_rejects_a_colon_in_a_job_id(self):
        doc = {"jobs": {"lint:lessons": {"steps": []}}}
        self.assertEqual(self.mod.invalid_job_ids(doc), ["lint:lessons"])

    def test_accepts_valid_job_ids(self):
        doc = {"jobs": {"lint-lessons": {}, "unit": {}, "build_2": {}}}
        self.assertEqual(self.mod.invalid_job_ids(doc), [])


class WorkflowShellTest(unittest.TestCase):
    def setUp(self):
        self.mod = load("check_workflow_shell",
                        ROOT / "scripts" / "check-workflow-shell.py")

    def test_flags_continuation_into_a_subshell(self):
        script = "python build.py \\\n  --out dist \\\n(cd dist && sha256sum --check sums)\n"
        self.assertIn("syntax error", self.mod.syntax_error(script))

    def test_accepts_valid_command_continuation(self):
        script = "python build.py \\\n  --out dist\n(cd dist && sha256sum --check sums)\n"
        self.assertIsNone(self.mod.syntax_error(script))

    def test_enumerates_every_run_step(self):
        doc = {"jobs": {"j": {"steps": [
            {"run": "echo one"},
            {"name": "named", "run": "echo two"},
            {"uses": "actions/checkout@v7"},
            "not a mapping",
        ]}}}
        steps = list(self.mod.run_scripts(doc))
        self.assertEqual(
            [(job, index, name) for job, index, name, _ in steps],
            [("j", 0, ""), ("j", 1, "named")])


if __name__ == "__main__":
    unittest.main()
