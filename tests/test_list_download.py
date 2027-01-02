import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.core import skill_app, task_list
from app.ui.task_queue import TaskQueue

app = QApplication.instance() or QApplication([])

from PySide6.QtCore import QObject  # noqa: E402


class Window(QObject):
    def __init__(self):
        super().__init__()
        self.voice_workers, self.said, self.ran = [], [], []
        self.zim_stop = self.zim_worker = None
        self.closing = False
        self.engine = mock.Mock(persona_settings={"name": "JazAI"})
        self.pages = mock.Mock()
        self.last_command_reply = ""

    def say(self, who, color, text):
        self.said.append(text)

    def answering(self):
        return False

    def change_page(self, page):
        pass

    def try_command(self, task):
        self.ran.append(task)
        if task.startswith("search for ifixit"):      # the search finds it and you say yes to the box
            self.zim_stop, self.zim_worker = object(), object()
            self.voice_workers.append(self.zim_worker)
        return True


def run(queue, window, ticks=40):
    for _ in range(ticks):
        if queue.active():
            queue._check()


class ListAndDownload(unittest.TestCase):
    def test_list_goes_on_while_a_download_runs(self):
        window = Window()
        queue = TaskQueue(window)
        queue.add(["search for ifixit english wiki", "tell me 125 digits of pi", "what version are you"])
        run(queue, window)
        self.assertEqual(len(window.ran), 3)
        self.assertFalse(queue.active())
        self.assertIn("still running", window.said[-1])

    def test_a_task_that_reads_the_files_waits(self):
        window = Window()
        queue = TaskQueue(window)
        queue.add(["search for ifixit english wiki", "search survival guides"])
        run(queue, window)
        self.assertEqual(len(window.ran), 1)
        self.assertIn("Next: search survival guides", queue.status())
        window.zim_stop = None
        window.voice_workers.clear()
        run(queue, window)
        self.assertEqual(len(window.ran), 2)


class Wording(unittest.TestCase):
    def test_the_users_message(self):
        known = lambda t: bool(skill_app.answer(t)) or "digits of pi" in t or t.startswith("search")
        self.assertEqual(len(task_list.parse("tell me 125 digits of pi, then the version you are on", known)), 2)
        self.assertEqual(task_list.tidy("tel be 125 digits of pi"), "tell me 125 digits of pi")
        self.assertEqual(task_list.tidy("lastly tell me what version you are on"), "tell me what version you are on")

    def test_version_wordings(self):
        for text in ("the version you are on", "tell me what version you are on", "what version are you on",
                     "which version you're running", "tell me your version"):
            self.assertRegex(skill_app.answer(text) or "", r"^I am JazAI \d", text)
        self.assertIsNone(skill_app.answer("what version of python do i need"))

    def test_continue(self):
        self.assertTrue(task_list.asks_to_continue("continue"))
        self.assertFalse(task_list.asks_to_continue("continue the story"))


if __name__ == "__main__":
    unittest.main()
