"""More ordering words, later tasks that use an earlier number, and the summary at the end of a list."""
import unittest
from unittest import mock

from app.core import skill_math, task_list
from app.ui import chat_app
import test_task_list

known = test_task_list.known
REAL = ("Lets try out some tasks: first search for ifixit english wiki, then tel be 125 digits of pi, "
        "lastly tell me what version you are on",
        "we are gonna test soke tasks: grab me the first aid english kiwix, 120 digits of pi, then search survival guides")


class Wording(unittest.TestCase):
    def test_the_real_messages(self):
        for said in REAL:
            tasks = task_list.parse(said, known)
            self.assertEqual(len(tasks or []), 3, tasks)
            for task in tasks:
                self.assertTrue(known(task_list.tidy(task)), task)

    def test_ordering_words(self):
        for said in ("first flip a coin, second roll a die",
                     "flip a coin, and once that's done roll a die",
                     "flip a coin when you're done, roll a die",
                     "flip a coin. Next, roll a die",
                     "flip a coin and finally roll a die",
                     "flip a coin and also roll a die",
                     "flip a coin & roll a die",
                     "1) flip a coin 2) roll a die",
                     "1. flip a coin\n2. roll a die"):
            with self.subTest(said):
                self.assertEqual(task_list.parse(said, known), ["flip a coin", "roll a die"])

    def test_not_lists(self):
        for said in ("add salt & pepper to my shopping list", "wait a second and tell me why the sky is blue",
                     "what should i do first, second and third?", "next week, finally, i get a holiday",
                     "remind me to stretch and also drink water", "note: first flip a coin, second mute",
                     "when you're done with work, what do you do?", "double it then triple it",
                     "add to my shopping list:\n1. milk\n2. eggs"):
            with self.subTest(said):
                self.assertIsNone(task_list.parse(said, known))

    def test_first_aid_keeps_its_first(self):
        self.assertIn("first aid", task_list.parse("flip a coin then first aid guides", lambda _t: True)[1])

    def test_follow_ups(self):
        eight = ("8", "")
        for said, meant in (("add 5 to that", "8 plus 5"), ("double it", "8 times 2"),
                            ("subtract 3 from the result", "8 minus 3"), ("divide that by 4", "8 divided by 4"),
                            ("what is 10% of that", "10% of 8"), ("square it", "8 squared")):
            with self.subTest(said):
                self.assertEqual(task_list.follow_up(said, eight), meant)
                self.assertIsNotNone(skill_math.answer(meant))
        self.assertEqual(task_list.follow_up("square it", ("-3", "")), "(-3) squared")
        self.assertIsNone(task_list.follow_up("double it", None))
        self.assertIsNone(task_list.follow_up("convert that to feet", eight))
        miles = task_list.result_of(skill_math.answer("convert 5 miles to km"))
        self.assertIsNotNone(skill_math.answer(task_list.follow_up("convert that to feet", miles)))
        self.assertIsNone(task_list.result_of(skill_math.answer("20% off $50")))
        self.assertIsNone(task_list.result_of(skill_math.answer("12 digits of pi")))


class Running(test_task_list.InOrder):
    def run_list(self, said):
        self.window.services_ready.set()
        self.send(said)
        self.pump(lambda: "on the list are finished" in self.shown() or "list has ended" in self.shown())
        return self.shown()

    def test_each_sum_uses_the_one_before(self):
        shown = self.run_list("what is 12 times 8, then add 5 to that, then double it")
        self.assertIn("101 times 2 = 202", shown)
        self.assertIn("3. Done: double it", shown)

    def test_no_number_is_not_guessed(self):
        shown = self.run_list("flip a coin then double it then roll a die")
        self.assertIn("gave no single number", shown)
        self.assertIn("2 of 3 tasks done", shown)
        self.assertIn("2. Not done: double it", shown)

    def test_writing_is_only_answered(self):
        with mock.patch.object(self.window.engine, "complete", return_value="A haiku."), \
                mock.patch.object(self.window.engine, "note_exchange"):
            shown = self.run_list("flip a coin then write a haiku")
        self.assertIn("2. Answered: write a haiku", shown)


# only the set-up and helpers of the classes borrowed from, not their tests again
for _name in dir(test_task_list.InOrder):
    if _name.startswith("test_") and _name not in Running.__dict__:
        setattr(Running, _name, None)
del _name

if __name__ == "__main__":
    unittest.main()
