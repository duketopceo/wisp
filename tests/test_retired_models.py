import pathlib
import tempfile
import unittest
from unittest import mock

from wisp import brain, config, devjudge

OLD = "google/gemini-2.5-flash"
NEW = "google/gemini-3.5-flash-lite"


class RetiredModels(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = pathlib.Path(tmp.name) / "config.toml"
        for name, value in (("CFG_DIR", self.cfg.parent),
                            ("CFG_FILE", self.cfg)):
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)

    def load(self, text):
        self.cfg.write_text(text, encoding="utf-8")
        cfg = config.load_config()
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), text)
        return cfg

    def test_a_seeded_default_brain_reaches_the_replacement(self):
        cfg = self.load(f'[brain]\ndefault = "openrouter:{OLD}"\n')
        self.assertEqual(brain.provider(cfg)["model"], NEW)

    def test_each_entry_of_a_fallback_list_is_replaced(self):
        cfg = self.load(
            f'[brain]\nfallback = "ollama:x, openrouter:{OLD}"\n')
        self.assertEqual(cfg["brain"]["fallback"],
                         f"ollama:x, openrouter:{NEW}")

    def test_bare_openrouter_model_keys_are_replaced(self):
        cfg = self.load(f'[agent]\nanswer_model = "{OLD}"\n'
                        f'[dev]\njudge_model = "{OLD}"\n'
                        f'[brain]\nfast_model = "{OLD}"\n')
        self.assertEqual(cfg["agent"]["answer_model"], NEW)
        self.assertEqual(cfg["dev"]["judge_model"], NEW)
        self.assertEqual(cfg["brain"]["fast_model"], NEW)

    def test_the_decider_grader_and_agent_models_are_replaced(self):
        cfg = self.load(f'[decider]\nmodel = "{OLD}"\n'
                        f'[grader]\nmodel = "{OLD}"\n'
                        f'[agents]\nacp_models = "openrouter/a/b,'
                        f'openrouter/{OLD}"\n')
        self.assertEqual(cfg["decider"]["model"], NEW)
        self.assertEqual(cfg["grader"]["model"], NEW)
        self.assertEqual(cfg["agents"]["acp_models"],
                         f"openrouter/a/b,openrouter/{NEW}")

    def test_other_models_and_providers_are_left_alone(self):
        text = (f'[brain]\ndefault = "openrouter:{OLD}-lite"\n'
                f'fallback = "gateway:{OLD}"\n'
                f'[brain.gateway]\nmodel = "{OLD}"\n')
        cfg = self.load(text)
        self.assertEqual(cfg["brain"]["default"], f"openrouter:{OLD}-lite")
        self.assertEqual(cfg["brain"]["fallback"], f"gateway:{OLD}")
        self.assertEqual(cfg["brain.gateway"]["model"], OLD)

    def test_no_shipped_default_names_a_retired_model(self):
        cfg = config.load_config()
        for section, values in cfg.items():
            for key, value in values.items():
                self.assertNotIn(
                    OLD, str(value).replace(OLD + "-lite", ""),
                    f"{section}.{key}")
        self.assertNotIn(devjudge.DEFAULT_MODEL, config.RETIRED_MODELS)


if __name__ == "__main__":
    unittest.main()
