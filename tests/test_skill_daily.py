import os
import tempfile
import unittest
from datetime import date
from unittest import mock

from app.core import skill_daily as daily


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name}),
                      mock.patch.object(daily, "_today", lambda: date(2026, 12, 30))):
            patch.start()
            self.addCleanup(patch.stop)


class ListTests(Base):
    def test_examples_all_answer(self):
        for text in daily.EXAMPLES:
            self.assertIsNotNone(daily.answer(text), text)

    def test_add_show_remove_clear(self):
        daily.answer("Hey JazAI, please add Milk, mac and cheese to my shopping list.")
        self.assertIn("2. mac and cheese", daily.answer("what's on my grocery list?"))
        self.assertIn("already", daily.answer("add milk to the shopping list"))
        self.assertIn("Removed Milk", daily.answer("take milk off my shopping list"))
        self.assertIn("empty", daily.answer("show my todo list"))
        daily.answer("clear my shopping list")
        self.assertIn("empty", daily.answer("show my shopping list"))

    def test_bounds(self):
        daily.answer("add %s to my to do list" % ", ".join("a%d" % i for i in range(60)))
        self.assertIn("can hold", daily.answer("add %s to my to do list" % ", ".join("b%d" % i for i in range(60))))
        self.assertIn("too long", daily.answer("add %s to my to do list" % ("x" * 101)))

    def test_damaged_file_is_kept(self):
        path = daily.lists_file()
        path.parent.mkdir(parents=True)
        for number, bad in enumerate((b"{oops", b'{"todo": [1]}'), 1):
            path.write_bytes(bad)
            self.assertIn("left it", daily.answer("show my to do list"))
            self.assertIn("left it", daily.answer("clear my to do list"))
            self.assertEqual(path.read_bytes(), bad)
            daily.answer("add milk to my shopping list")
            self.assertEqual(path.with_name("lists.json.damaged%d" % number).read_bytes(), bad)

    def test_unopenable_file_is_not_overwritten(self):
        daily.answer("add milk to my shopping list")
        with mock.patch.object(daily.safe_files, "read_text", side_effect=PermissionError), \
                mock.patch.object(daily.safe_files, "save_text") as save:
            self.assertIn("nothing was changed", daily.answer("add eggs to my shopping list"))
        save.assert_not_called()


class OtherTests(Base):
    def test_dates(self):
        self.assertIn("360 days", daily.answer("how many days until christmas"))
        self.assertIn("63 days", daily.answer("How many days until March 3?"))
        self.assertIn("Sunday", daily.answer("what day of the week is july 4 2027"))
        self.assertIn("13 February 2027", daily.answer("what's the date in 45 days"))
        self.assertIn("2028", daily.answer("how many days until february 29"))
        self.assertIn("no such", daily.answer("what day is february 30"))

    def test_chance(self):
        self.assertIn(daily.answer("flip a coin"), ("Heads.", "Tails."))
        self.assertIn("total", daily.answer("roll 3d6"))
        self.assertIn("I can roll", daily.answer("roll 1000d6"))
        self.assertEqual(daily.answer("random number between 7 and 7"), "Your number is 7.")

    def test_ordinary_chat(self):
        for text in ("add more detail to your answer", "show me a guide", "show me a to do list", "add that to my to do list",
                     "add error handling to the to do list app", "clear the shopping list", "clear my list",
                     "make a note: buy solder", "what day is it", "what is today's date", "how many days until my exam",
                     "roll back the last change", "pick a number", "turn on the lights", "set a timer for 5 minutes",
                     "remind me to add milk to my shopping list", "how do I flip a coin in python", ""):
            self.assertIsNone(daily.answer(text), text)


if __name__ == "__main__":
    unittest.main()
