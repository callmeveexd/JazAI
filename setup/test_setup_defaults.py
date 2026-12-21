import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import jazai_setup as js
from test_jazai_setup import make_ctx


class ModelDefaults(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()

    def run_step(self, ctx, installed=()):
        asked, pulled, saved = [], [], []
        ctx.ask = lambda q, default=True: asked.append(q) or True
        body = ('{"models": [%s]}' % ",".join('{"name": "%s"}' % m for m in installed)).encode()

        class Reply:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return body

        with mock.patch.object(js, "ensure_ollama_running"), \
             mock.patch.object(js.urllib.request, "urlopen", return_value=Reply()), \
             mock.patch.object(js, "find_ollama", return_value="ollama"), \
             mock.patch.object(js, "run", side_effect=lambda c, cmd, **k: (pulled if "pull" in cmd else saved).append(cmd)), \
             mock.patch.object(js, "recommended_model", side_effect=AssertionError("advisor must not be used")):
            js.step_model(ctx)
        return asked, pulled, saved

    def test_fresh_install_uses_2b_without_offering_a_bigger_model(self):
        ctx = make_ctx(self.tmp)
        asked, pulled, saved = self.run_step(ctx)
        self.assertEqual(ctx.lock["model"]["default"], "qwen3.5:2b")
        self.assertEqual([q for q in asked if "Use " in q], [])
        self.assertEqual(pulled[0][-1], "qwen3.5:2b")
        self.assertIn("qwen3.5:2b", saved[0][-1])

    def test_existing_choice_is_kept(self):
        ctx = make_ctx(self.tmp)
        cfg = Path(os.environ["LOCALAPPDATA"]) / "JazAI" / "config"
        cfg.mkdir(parents=True)
        (cfg / "model.json").write_text('{"model": "qwen3.5:4b", "previous": null}')
        asked, pulled, saved = self.run_step(ctx, installed=("qwen3.5:4b",))
        self.assertEqual(pulled, [])
        self.assertIn("qwen3.5:4b", saved[0][-1])

    def test_model_flag_wins_and_is_validated(self):
        ctx = make_ctx(self.tmp, model="qwen3.5:0.8b")
        asked, pulled, saved = self.run_step(ctx)
        self.assertEqual(pulled[0][-1], "qwen3.5:0.8b")
        with self.assertRaises(js.SetupError):
            make_ctx(self.tmp, model="bad tag; rm -rf")

    def test_garbage_saved_model_falls_back_to_default(self):
        ctx = make_ctx(self.tmp)
        cfg = Path(os.environ["LOCALAPPDATA"]) / "JazAI" / "config"
        cfg.mkdir(parents=True)
        (cfg / "model.json").write_text("not json")
        _, pulled, _ = self.run_step(ctx)
        self.assertEqual(pulled[0][-1], "qwen3.5:2b")

    def test_node_is_skipped_unless_asked_for(self):
        ctx = make_ctx(self.tmp)
        asked = []
        ctx.ask = lambda q, default=True: asked.append(q) or True
        with mock.patch.object(js, "fetch", side_effect=AssertionError("must not download")):
            js.step_node(ctx)
        self.assertEqual(asked, [])


if __name__ == "__main__":
    unittest.main()
