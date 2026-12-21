import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

engine_path = Path(__file__).resolve().parents[1] / "src" / "app" / "core" / "engine.py"
sys.path.insert(0, str(engine_path.parent))

import engine as engine_module


class FakeMemory:
    def __init__(self, **kwargs):
        self.closed = False

    def close(self):
        self.closed = True


class EngineSafeguardTests(unittest.TestCase):

    def test_invalid_bank_ids_are_rejected(self):
        invalid_ids = [
            None,
            "",
            "jazai-integration-test",
            "jazai-ABCDEF",
            "jazai-" + "g" * 32,
            "other-" + "0" * 32,
        ]

        with patch.object(engine_module, "Hindsight", FakeMemory):
            for bank_id in invalid_ids:
                with self.subTest(bank_id=bank_id):
                    with self.assertRaises(ValueError):
                        engine_module.JazAIEngine(bank_id=bank_id)

    def test_valid_bank_id_is_accepted(self):
        bank_id = "jazai-" + "0" * 32

        with patch.object(engine_module, "Hindsight", FakeMemory):
            engine = engine_module.JazAIEngine(bank_id=bank_id)

        self.assertEqual(engine.bank_id, bank_id)
        self.assertFalse(engine.observation_enabled)

    def test_blank_message_is_rejected_before_recall(self):
        engine = engine_module.JazAIEngine.__new__(
            engine_module.JazAIEngine
        )
        engine.recall = Mock()

        for message in ["", "   ", "\n\t", None]:
            with self.subTest(message=message):
                with self.assertRaises(ValueError):
                    engine.respond(message)

        engine.recall.assert_not_called()

    def test_conversation_history_is_limited(self):
        engine = engine_module.JazAIEngine.__new__(
            engine_module.JazAIEngine
        )
        engine.system_prompt = "Test"
        engine.model = "qwen3.5:2b"
        engine.ollama_url = "http://127.0.0.1:11434/api/chat"
        engine.observation_enabled = False
        engine.conversation = [
            {"role": "user", "content": f"old-{i}"}
            for i in range(24)
        ]
        engine.recall = Mock(return_value="")
        engine.persona_settings = {}
        engine.reply_will_be_spoken = False
        engine.knowledge = Mock(context_for=Mock(return_value=""))

        fake_response = Mock()
        fake_response.json.return_value = {
            "message": {"content": "Test answer"}
        }
        fake_response.raise_for_status.return_value = None

        with patch.object(
            engine_module.requests,
            "post",
            return_value=fake_response
        ):
            answer = engine.respond("Hello")

        self.assertEqual(answer, "Test answer")
        self.assertEqual(
            len(engine.conversation),
            engine_module.MAX_CONVERSATION_MESSAGES
        )
        self.assertEqual(
            engine.conversation[-1]["content"],
            "Test answer"
        )
        self.assertEqual(
            engine.conversation[-2]["content"],
            "Hello"
        )

    def test_observation_lock_prevents_storage(self):
        engine = engine_module.JazAIEngine.__new__(
            engine_module.JazAIEngine
        )
        engine.observation_enabled = False
        engine.initialize_memory_bank = Mock()

        result = engine.remember("Private test message")

        self.assertFalse(result)
        engine.initialize_memory_bank.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)

