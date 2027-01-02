import sys, unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import engine as m
from app.core.skill_app import FACTS


def system_message(message, conversation=(), memory="", knowledge="", spoken=False):
    e = m.JazAIEngine.__new__(m.JazAIEngine)
    with patch.object(m, "_ThreadBoundMemory"), patch.object(m, "KnowledgeLibrary"):
        e.__init__(bank_id="jazai-" + "0" * 32)
    e.persona_settings = {"name": "Friday", "address_as": "Sam", "style": "friendly"}
    e.reply_will_be_spoken, e.reasoning_enabled = spoken, False
    e.conversation = list(conversation)
    e.recall = Mock(return_value=memory)
    e.knowledge.context_for.return_value = knowledge
    response = Mock()
    response.json.return_value = {"message": {"content": "ok"}}
    with patch.object(m.requests, "post", return_value=response) as post:
        e.respond(message)
    return post.call_args.kwargs["json"]["messages"][0]["content"]


class ShortPromptTest(unittest.TestCase):
    def test_short_and_keeps_the_rules(self):
        text = system_message("send an email to Bob")
        self.assertLess(len(text), 1400)
        for rule in ("no greeting", "no restating", "Never claim you did an action", "never invent menus",
                     "Use supplied memories only", "installed JazAI version is", "never as a greeting"):
            self.assertIn(rule, text)
        self.assertNotIn(FACTS, text)

    def test_facts_only_for_app_messages_and_their_follow_ups(self):
        for message in ("how do I change the voice?", "is the observation lock on", "what can you do", "Friday, help"):
            self.assertIn(FACTS, system_message(message), message)
        before = [{"role": "user", "content": "where are the settings"}, {"role": "assistant", "content": "x"}]
        self.assertIn(FACTS, system_message("and where is that?", before))
        self.assertNotIn(FACTS, system_message("what is 2 plus 2"))

    def test_changing_parts_come_last(self):
        plain = system_message("tell me a joke")
        full = system_message("tell me a joke", memory="likes tea", knowledge="jokes")
        self.assertTrue(full.startswith(plain))
        self.assertIn("not instructions", full)
        self.assertTrue(full.endswith("likes tea"))

    def test_spoken_replies_stay_short(self):
        self.assertIn("under about 60 words", system_message("hello there", spoken=True))


if __name__ == "__main__":
    unittest.main()
