"""Typos and polite lead-ins reach the fixed rules; free text and ordinary chat are left as typed."""
import unittest

from app.core import commands, guide_lookup, skills, understand
from app.ui.chat_app import JazAIWindow


class _Window:
    class engine:
        persona_settings = {"name": "JazAI"}


def read(message):
    return understand.request(message, lambda text: JazAIWindow.fixed_rule(_Window(), text))


class Understands(unittest.TestCase):
    def test_guides_and_wikis(self):
        for message in ("im looking for a first aid guide", "i'm looking for a first aid guide",
                        "hey jaz can you pls find me a first aid guide for me",
                        "could you find me a first aid guide please"):
            found = guide_lookup.parse(read(message))
            self.assertEqual((found.kind, found.query), ("guide", "first aid"), message)
        for message in ("i need the ifixit english wiki", "i need the ifixit english wik",
                        "can u dowload the ifixit english zim"):
            found = guide_lookup.parse(read(message))
            self.assertEqual((found.kind, found.query), ("catalog", "ifixit english"), message)

    def test_version(self):
        for message in ("can u get me the verison ur on", "tel be what version ur on", "i need your version"):
            self.assertIn("I am JazAI", skills.answer(read(message)) or "", message)

    def test_commands_and_search(self):
        self.assertEqual(commands.parse(read("hey jaz can you pls tel be the time for me")).kind, "time")
        self.assertEqual(read("serach wikipedia for otters"), "search wikipedia for otters")

    def test_known_action_sees_the_tidied_form(self):
        self.assertTrue(JazAIWindow.known_action(_Window(), "im looking for a first aid guide"))
        self.assertFalse(JazAIWindow.known_action(_Window(), "i need advice about my job"))


class LeavesAlone(unittest.TestCase):
    def unchanged(self, *messages):
        for message in messages:
            self.assertEqual(read(message), message)

    def test_ordinary_chat(self):
        self.unchanged("i need advice about my job", "i'm looking for a reason to get up early",
                       "i need help", "i need a break", "i want to talk about my day",
                       "can u tel be a story about a wik", "i need a tour guide", "i need to edit our company wiki",
                       "could you find me a better way to say sorry", "hey how are you",
                       "im looking for a new job pls")

    def test_saved_and_sent_text(self):
        self.unchanged("remind me to tel be the verison at 5", "can u remind me to dowload the ifixit zim",
                       "pls add wik and serach to my shopping list", "make a note: u need the verison",
                       "can you pls make a note: find me a first aid guide", "sub agent: serach for ur bug",
                       'what does "ur verison" mean', "open verison.txt please now ok",
                       "i need the ifixit english wiki\nand this")

    def test_searched_words_are_not_changed(self):
        self.unchanged("look up ur on wikipedia", "i need a wik guide")

    def test_wanting_does_not_operate_the_computer(self):
        self.unchanged("i need next", "i want mute", "i need open notepad")


if __name__ == "__main__":
    unittest.main()
