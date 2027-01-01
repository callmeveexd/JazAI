"""Several tasks in one message run in order; the AI model is not asked to act them out."""
import concurrent.futures
import threading
import unittest
from unittest import mock

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.core import guide_lookup, help_tools, skill_math, skills, subtasks, task_list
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

    def test_a_lead_in_of_ones_own(self):
        said = "we are gonna test soke tasks: grab me the first aid english kiwix, 120 digits of pi, then search survival guides"
        first, second, third = task_list.parse(said, known)
        self.assertEqual(guide_lookup.parse(first), guide_lookup.Request("catalog", "first aid english"))
        self.assertIn("3.14159", skill_math.answer(second) or "")
        self.assertEqual(guide_lookup.parse(third), guide_lookup.Request("guide", "survival"))
        self.assertIsNone(task_list.parse("what are good first tasks: sorting, lifting", known))
        self.assertIsNone(guide_lookup.parse("i need help with kiwix"))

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


class Wording(unittest.TestCase):
    def test_a_list_item_with_commas_stays_one_task(self):
        tasks = task_list.parse("today's tasks: add milk, eggs, and bread to my shopping list, flip a coin", known)
        self.assertEqual(tasks, ["add milk, eggs, bread to my shopping list", "flip a coin"])

    def test_and_between_actions_under_a_heading(self):
        for said in ("tasks: flip a coin and roll a die", "here are your tasks: flip a coin and roll a die",
                     "todays task: flip a coin and roll a die"):
            with self.subTest(said):
                self.assertEqual(task_list.parse(said, known), ["flip a coin", "roll a die"])

    def test_a_comma_after_then(self):
        self.assertEqual(task_list.parse("flip a coin then, roll a die", known), ["flip a coin", "roll a die"])

    def test_polite_lead_ins(self):
        for said in ("can you do these tasks: flip a coin, roll a die", "could you run these tasks: flip a coin, roll a die",
                     "do these tasks for me: flip a coin, roll a die", "i got some tasks for you: flip a coin then roll a die"):
            with self.subTest(said):
                self.assertEqual(task_list.parse(said, known), ["flip a coin", "roll a die"])
        self.assertIsNone(task_list.parse("can you help me with my tasks: flip a coin, roll a die", known))

    def test_notes_and_reminders_keep_their_words(self):
        for said in ("add a note: flip a coin then mute", "jazai, make me a note that I should mute, then volume up",
                     "can you remind me to feed the cat then flip a coin", "make a note of my tasks: flip a coin, mute",
                     "remind me at 5 about these tasks: flip a coin, mute"):
            with self.subTest(said):
                self.assertIsNone(task_list.parse(said, lambda _task: True))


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

    def send(self, text):
        self.window.chat_input.setText(text)
        self.window.send_message()

    def shown(self):
        return self.window.chat_display.toPlainText()

    def busy_search(self):
        return mock.patch.object(chat_app.JazAIWindow, "search_kiwix_catalog",
                                 lambda *_a, **_k: setattr(self.window, "web_busy", True))

    def test_the_next_task_gets_the_late_result(self):
        window, asked = self.window, []
        window.services_ready.set()
        with self.busy_search(), mock.patch.object(window.engine, "note_exchange"), \
                mock.patch.object(window.engine, "complete", side_effect=lambda _r, q: asked.append(q) or "Short."):
            self.send("find a zim for first aid then summarize it")
            window.last_command_reply, window.web_busy = "Bees are insects.", False
            self.pump(lambda: "All tasks" in self.shown())
        self.assertIn("Bees are insects.", asked[0])

    def test_the_catalog_list_is_the_result_of_a_search(self):
        self.window.zim_list = [{"title": "First aid", "name": "aid.zim", "size": 1000}]
        self.window.offer_found(None)
        self.assertIn("aid.zim", self.window.last_command_reply)

    def test_sub_agent_and_website_results_are_kept_for_the_next_task(self):
        window = self.window
        window.services_ready.set()
        with mock.patch.object(window.engine, "complete", return_value="A poem."), \
                mock.patch.object(window.engine, "note_exchange"):
            self.send("sub agent: write a poem")
            self.pump(lambda: window.subtask_stop is None)
        self.assertEqual(window.last_command_reply, "A poem.")
        window.teardown_silent = True
        window.teardown_done("Built with plain HTML.")
        self.assertEqual(window.last_command_reply, "Built with plain HTML.")

    def test_stop_wordings(self):
        for said in ("stop all tasks", "stop the task list", "jazai, cancel my tasks please"):
            self.assertTrue(subtasks.asks_to_stop(said), said)
        self.assertFalse(subtasks.asks_to_stop("stop the music"))

    def test_a_device_can_stop_the_list(self):
        with self.busy_search():
            self.send("find a zim for first aid then flip a coin")
        future = concurrent.futures.Future()
        self.window.companion_ask("stop all tasks", future)
        self.assertFalse(self.window.task_queue.active())
        self.assertIn("Stopped.", future.result(timeout=1))
        self.window.web_busy = False

    def test_a_message_during_a_task_is_still_shown(self):
        window = self.window

        def search(*_a, **_k):                  # stands for a question box, with a device message arriving
            window.companion_ask("flip a coin", concurrent.futures.Future())

        with mock.patch.object(chat_app.JazAIWindow, "search_kiwix_catalog", search):
            self.send("find a zim for first aid then roll a die")
        self.assertIn("You: flip a coin", self.shown())

    def test_a_download_already_running_does_not_hold_the_list(self):
        self.window.zim_stop = threading.Event()
        self.send("flip a coin then roll a die")
        self.pump(lambda: "All tasks" in self.shown())
        self.window.zim_stop = None

    def test_a_new_list_waits_for_the_lookup_still_running(self):
        self.window.web_busy = True
        self.send("flip a coin then roll a die")
        self.assertNotIn("Task 1", self.shown())
        self.window.web_busy = False
        self.pump(lambda: "All tasks" in self.shown())

    def test_nothing_starts_while_closing(self):
        with self.busy_search():
            self.send("find a zim for first aid then flip a coin")
        self.window.closing, self.window.web_busy = True, False
        for _ in range(60):
            QTest.qWait(10)
        self.window.closing = False
        self.assertNotIn("Task 2", self.shown())
        self.assertFalse(self.window.task_queue.active())


for _name in dir(test_window.WindowTests):          # only its set-up is wanted here, not its tests again
    if _name.startswith("test_"):
        setattr(InOrder, _name, None) if _name not in InOrder.__dict__ else None
del _name

if __name__ == "__main__":
    unittest.main()
