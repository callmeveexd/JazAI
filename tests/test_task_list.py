"""Several tasks in one message run in order; the AI model is not asked to act them out."""
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication

from app.core import guide_lookup, help_tools, skill_math, skills, task_list
from app.ui import chat_app
import test_window

SEEN = "morning, todays tasks: run through what you can do and can't do, run 40 digits of pi, grab first aid english wik"


def known(task):
    return bool(help_tools.asked(task) or skills.recognises(task) or guide_lookup.parse(task))


class Splitting(unittest.TestCase):
    def test_the_message_from_the_screenshot(self):
        first, second, third = [task_list.tidy(t) for t in task_list.parse(SEEN)]
        self.assertTrue(help_tools.asked(first), first)
        self.assertIn("3.14159", skill_math.answer(second) or "")
        self.assertEqual(guide_lookup.parse(third).kind, "catalog", third)

    def test_no_heading_is_needed(self):
        for said, count in (
                (SEEN.split("tasks: ")[1], 3),
                ("40 digits of pi then find a zim for first aid", 2),
                ("flip a coin and roll 2d6", 2),
                ("add milk to my shopping list, flip a coin", 2),
                ("40 digits of pi, then write a haiku about winter", 2),
                ("flip a coin; explain what a zim file is", 2)):
            with self.subTest(said):
                self.assertEqual(len(task_list.parse(said, known) or []), count)

    def test_ordinary_messages_are_left_alone(self):
        for said in ("add milk, eggs and bread to my shopping list", "my tasks are piling up, any advice?",
                     "tasks: flip a coin", "what are good tasks for a robot: sorting, lifting",
                     "remind me to feed the cat then flip a coin", "make a note: buy solder and flip a coin",
                     "use kiwix to find survival wikis and download them", "write a story then make it shorter",
                     "i got up then had breakfast", "what is 5,000 plus 2", "find a guide on knots and splices"):
            with self.subTest(said):
                self.assertIsNone(task_list.parse(said, known))

    def test_looking_does_not_change_a_list(self):
        with mock.patch("app.core.skill_daily._list_answer") as change:
            self.assertTrue(skills.recognises("add milk to my shopping list"))
        change.assert_not_called()


class InOrder(test_window.WindowTests):
    def pump(self, until, seconds=10):
        import time
        end = time.time() + seconds
        while not until() and time.time() < end:
            QApplication.processEvents()
            time.sleep(0.01)
        self.assertTrue(until(), self.window.chat_display.toPlainText())

    def test_each_waits_for_the_one_before(self):
        window = self.window
        window.services_ready.set()
        calls, finish = [], []

        def search(_window, *_a, **_k):
            calls.append("search")
            window.web_busy = True                      # a search that takes a while
            finish.append(True)

        with mock.patch.object(chat_app.JazAIWindow, "search_kiwix_catalog", search), \
                mock.patch.object(window.engine, "complete", side_effect=lambda *_a: calls.append("model") or "A haiku."), \
                mock.patch.object(window.engine, "note_exchange"):
            window.chat_input.setText("find a zim for first aid then write a haiku then flip a coin")
            window.send_message()
            self.assertEqual(calls, ["search"])
            for _ in range(80):
                QApplication.processEvents()
            self.assertNotIn("Task 2", window.chat_display.toPlainText())
            window.web_busy = False
            self.pump(lambda: "All tasks on the list are finished." in window.chat_display.toPlainText())
        shown = window.chat_display.toPlainText()
        self.assertEqual(calls, ["search", "model"])
        self.assertLess(shown.index("A haiku."), shown.index("Task 3 of 3"))

    def test_stop_tasks(self):
        window = self.window
        window.services_ready.set()
        with mock.patch.object(chat_app.JazAIWindow, "search_kiwix_catalog",
                               lambda *_a, **_k: setattr(window, "web_busy", True)):
            window.chat_input.setText("find a zim for first aid then flip a coin")
            window.send_message()
        window.chat_input.setText("stop tasks")
        window.send_message()
        window.web_busy = False
        self.assertIn("Stopped. 1 task not started.", window.chat_display.toPlainText())
        self.assertFalse(window.task_queue.active())


for _name in dir(test_window.WindowTests):          # only its set-up is wanted here, not its tests again
    if _name.startswith("test_"):
        setattr(InOrder, _name, None) if _name not in InOrder.__dict__ else None
del _name

if __name__ == "__main__":
    unittest.main()
