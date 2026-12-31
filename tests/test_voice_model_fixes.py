import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "voice"))

import jazai_voice_helper as helper  # noqa: E402
from app.core import engine as engine_module  # noqa: E402
from app.core import voice_client  # noqa: E402


def make_engine():
    engine = engine_module.JazAIEngine.__new__(engine_module.JazAIEngine)
    engine.system_prompt = "Test"
    engine.model = "qwen3.5:4b"
    engine.ollama_url = "http://127.0.0.1:11434/api/chat"
    engine.observation_enabled = False
    engine.conversation = []
    engine.recall = Mock(return_value="")
    engine.persona_settings = {}
    engine.reply_will_be_spoken = False
    engine.knowledge = Mock(context_for=Mock(return_value=""))
    return engine


class ReplyTests(unittest.TestCase):
    def test_hidden_reasoning_is_turned_off(self):
        reply = Mock()
        reply.json.return_value = {"message": {"content": "Hi"}}
        with patch.object(engine_module.requests, "post", return_value=reply) as post:
            self.assertEqual(make_engine().respond("Hello"), "Hi")
        self.assertIs(post.call_args.kwargs["json"]["think"], False)

    def test_a_timeout_names_the_model_and_the_way_out(self):
        engine = make_engine()
        slow = engine_module.requests.exceptions.ReadTimeout("timed out")
        with patch.object(engine_module.requests, "post", side_effect=slow):
            with self.assertRaises(RuntimeError) as caught:
                engine.respond("Hello")
        self.assertIn("qwen3.5:4b", str(caught.exception))
        self.assertIn("Settings > About > Model", str(caught.exception))
        self.assertEqual(engine.conversation, [])


class VoiceFileTests(unittest.TestCase):
    def test_same_file_names_as_the_helper(self):
        self.assertEqual(set(voice_client.MODEL_FILES), set(helper.MODEL_FILES))

    def test_models_ready_needs_every_file(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(voice_client, "local_dir", return_value=Path(folder)):
            self.assertFalse(voice_client.models_ready())
            models = Path(folder) / "voice" / "models"
            models.mkdir(parents=True)
            (models / voice_client.MODEL_FILES[0]).write_bytes(b"x")
            self.assertFalse(voice_client.models_ready())
            (models / voice_client.MODEL_FILES[1]).write_bytes(b"x")
            self.assertTrue(voice_client.models_ready())


class CertificateTests(unittest.TestCase):
    def test_system_certificates_are_used_when_available(self):
        fake = types.SimpleNamespace(inject_into_ssl=Mock())
        with patch.dict(sys.modules, {"truststore": fake}):
            self.assertTrue(helper.use_system_certificates())
        fake.inject_into_ssl.assert_called_once_with()

    def test_missing_package_is_not_fatal(self):
        with patch.dict(sys.modules, {"truststore": None}):
            self.assertFalse(helper.use_system_certificates())

    def test_setup_turns_it_on_before_downloading(self):
        order = []
        with patch.object(helper, "use_system_certificates", side_effect=lambda: order.append("certificates")), \
                patch.object(helper, "download_models", side_effect=lambda folder: order.append("download")), \
                patch.object(helper, "WhisperSTT"):
            helper.main(["--setup"])
        self.assertEqual(order, ["certificates", "download"])


if __name__ == "__main__":
    unittest.main()
