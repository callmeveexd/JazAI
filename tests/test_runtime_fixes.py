"""A memory save that hangs, typed text while busy, holding the talk button, and a few odd inputs."""
import concurrent.futures
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SRC = str(Path(__file__).resolve().parents[1] / "src")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, SRC)
NOWHERE = "http://127.0.0.1:9"

from app.core import commands
from app.core.knowledge_library import KnowledgeLibrary

try:
    from PySide6.QtWidgets import QApplication
    from app.ui import chat_app
except ImportError:
    chat_app = None


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="jazai runtime ", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        config = Path(folder.name) / "JazAI" / "config"
        for patcher in (mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name}),
                        mock.patch.object(chat_app, "CONFIG_DIR", config),
                        mock.patch.object(chat_app, "MEMORY_FILE", config / "memory.json"),
                        mock.patch.object(chat_app, "OBSERVATION_FILE", config / "observation.json"),
                        mock.patch.object(chat_app, "online", return_value=False),
                        # never the real services or data folder of the computer the tests run on
                        mock.patch.multiple(chat_app, OLLAMA_URL=NOWHERE, HINDSIGHT_URL=NOWHERE, HINDSIGHT_HEALTH_URL=NOWHERE,
                                            DASHBOARD_URL=NOWHERE, APP_DATA_DIR=Path(folder.name) / "JazAI"),
                        mock.patch("app.core.knowledge_library.KnowledgeLibrary.__init__.__defaults__",
                                   (Path(folder.name) / "k.sqlite3",))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.window = chat_app.JazAIWindow()
        self.saving = threading.Event()             # set: the memory service answers again
        self.addCleanup(self.window.close)
        self.addCleanup(self.saving.set)

        def respond(text, show):
            show("answer to " + text)
            if text == "first":
                self.saving.wait(30)

        self.window.engine.respond = respond

    def until(self, condition, seconds=10):
        end = time.monotonic() + seconds
        while not condition() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        return condition()

    def shown(self, text):
        return text in self.window.chat_display.toPlainText()

    def send(self, text):
        self.window.chat_input.setText(text)
        self.window.send_message()

    def first_is_being_saved(self):
        self.send("first")
        self.assertTrue(self.until(lambda: self.shown("answer to first")))

    def test_the_next_message_does_not_wait_for_a_save_that_hangs(self):
        self.first_is_being_saved()
        first = self.window.worker
        self.send("second")
        self.assertTrue(self.until(lambda: self.shown("answer to second")))
        self.assertIn(first, self.window.running_workers())     # still looked after until it ends
        self.saving.set()
        self.assertTrue(first.wait(5000))

    def test_a_device_is_not_told_busy_while_a_message_is_being_saved(self):
        self.first_is_being_saved()
        future = concurrent.futures.Future()
        self.window.companion_ask("hello from the board", future)
        self.assertTrue(self.until(future.done))
        self.assertEqual(future.result(), "answer to hello from the board")

    def test_closing_still_waits_for_an_earlier_save(self):
        self.window.engine.observation_enabled = True
        self.first_is_being_saved()
        first = self.window.worker
        self.send("second")
        self.assertTrue(self.until(lambda: self.shown("answer to second")))
        threading.Timer(1, self.saving.set).start()
        self.window.close()
        self.assertTrue(first.isFinished())

    def test_typed_text_stays_when_jazai_is_busy(self):
        release = threading.Event()
        self.addCleanup(release.set)
        self.window.engine.respond = lambda text, show: release.wait(20)
        self.send("slow one")
        page = self.window.brain_page
        page.chat_line.setText("from the brain page")
        page.send()
        self.assertEqual(page.chat_line.text(), "from the brain page")
        self.window.open_sprite()
        quick = self.window.sprite_window.quick
        quick.input.setText("from the orb")
        quick.send()
        self.assertEqual(quick.input.text(), "from the orb")

    def test_letting_go_of_talk_waits_for_a_microphone_that_opens_slowly(self):
        order = []

        def start():
            time.sleep(11)          # a Bluetooth microphone, or a helper that has to be started again
            order.append("start")

        with mock.patch.object(chat_app.voice_client, "start_listening", start), \
                mock.patch.object(chat_app.voice_client, "stop_listening", lambda: order.append("stop") or ""):
            self.window.voice_ready = True
            self.window.begin_listening()
            self.window.finish_listening()
            self.assertTrue(self.until(lambda: len(order) == 2, 30))
        self.assertEqual(order, ["start", "stop"])

    def test_a_message_that_could_not_be_saved_is_said(self):
        del self.window.engine.respond              # the real one
        engine = self.window.engine
        engine.observation_enabled = True
        reply = mock.Mock(**{"json.return_value": {"message": {"content": "hello there"}}})
        with mock.patch("app.core.engine.requests.post", return_value=reply), \
                mock.patch.object(engine, "recall", return_value=""), \
                mock.patch.object(engine, "initialize_memory_bank", side_effect=ConnectionError("down")):
            self.send("remember this")
            self.assertTrue(self.until(lambda: self.shown("was not saved to memory")))
        self.assertTrue(self.shown("hello there"))

    def test_a_setting_file_that_holds_the_wrong_thing(self):
        chat_app.OBSERVATION_FILE.parent.mkdir(parents=True, exist_ok=True)
        for text in ("[]", "null", "5"):
            chat_app.OBSERVATION_FILE.write_text(text)
            self.assertFalse(chat_app.load_observation_setting())


class Parsing(unittest.TestCase):
    def test_one_endless_word_does_not_freeze_the_command_check(self):
        started = time.monotonic()
        self.assertIsNone(commands.parse("timer " + "a" * 32000, commands.DEFAULT_TARGETS))
        self.assertLess(time.monotonic() - started, 5)


class Import(unittest.TestCase):
    def test_importing_an_archive_again_does_not_double_it(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        library = KnowledgeLibrary(Path(folder.name) / "k.sqlite3")
        archive = Path(folder.name) / "a.zim"
        archive.write_bytes(b"x")
        helper = Path(folder.name) / "helper.py"
        helper.write_text("import json\nfor i in range(3):\n"
                          "    print(json.dumps({'path': str(i), 'title': 'Cats %d' % i, 'text': 'cats purr ' * 20}))\n")
        with mock.patch.object(Path, "with_name", lambda self, name: helper):
            library.import_zim(archive)
            library.import_zim(archive)
        self.assertEqual((library.stats()["documents"], library.stats()["sources"]), (3, 1))
        helper.write_text("raise SystemExit(3)\n")
        other = Path(folder.name) / "b.zim"
        other.write_bytes(b"x")
        with mock.patch.object(Path, "with_name", lambda self, name: helper), self.assertRaises(RuntimeError):
            library.import_zim(other)
        self.assertEqual(library.stats()["sources"], 1)


if __name__ == "__main__":
    unittest.main()
