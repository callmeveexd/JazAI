"""The real window, offscreen, with services that answer, refuse, or accept a connection and never reply."""
import concurrent.futures
import gc
import inspect
import os
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

SRC = str(Path(__file__).resolve().parents[1] / "src")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, SRC)

try:
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from app.core import knowledge_library
    from app.ui import chat_app
except ImportError:
    chat_app = None


class SilentServer:
    """Accepts every connection and never answers, like a program that hangs."""

    def __init__(self):
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]
        self.kept = []
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            while True:
                self.kept.append(self.socket.accept())
        except OSError:
            pass

    def close(self):
        self.socket.close()
        for connection, _address in self.kept:
            connection.close()


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="jazai \u00fc ", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.server = SilentServer()
        self.addCleanup(self.server.close)
        base = "http://127.0.0.1:%d" % self.server.port
        config = self.folder / "JazAI" / "config"
        for patch in (mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name}),
                      mock.patch.multiple(chat_app, OLLAMA_URL=base, HINDSIGHT_URL=base, HINDSIGHT_HEALTH_URL=base, DASHBOARD_URL=base,
                                          APP_DATA_DIR=self.folder / "JazAI", CONFIG_DIR=config, MEMORY_FILE=config / "memory.json",
                                          OBSERVATION_FILE=config / "observation.json", CLOSE_WAIT_MS=300),
                      mock.patch.object(knowledge_library.KnowledgeLibrary.__init__, "__defaults__", (self.folder / "k" / "k.sqlite3",)),
                      mock.patch.object(chat_app, "online", return_value=False),
                      mock.patch.object(chat_app.QApplication, "beep")):
            patch.start()
            self.addCleanup(patch.stop)
        self.window = chat_app.JazAIWindow()
        self.release = threading.Event()
        self.addCleanup(self.finish)

    def finish(self):
        self.release.set()
        self.window.close()
        for worker in self.window.running_workers():
            worker.wait(5000)
        self.window.deleteLater()

    def until(self, condition, seconds=60):
        end = time.monotonic() + seconds
        while not condition() and time.monotonic() < end:
            QTest.qWait(10)
        self.assertTrue(condition())

    def quick(self, function, *args):
        started = time.monotonic()
        function(*args)
        self.assertLess(time.monotonic() - started, 10, "the window was blocked")

    def text(self):
        return self.window.chat_display.toPlainText()

    # ---- nothing waits on the window's thread
    def test_checking_the_services_does_not_freeze_the_window(self):
        self.until(lambda: not self.window.checking_services)
        with mock.patch.object(chat_app, "online", side_effect=lambda url: self.release.wait(30)):
            self.quick(self.window.check_services)
            self.assertIn("Checking", self.window.service_labels[0].text())
            self.quick(self.window.check_services)
            self.release.set()
            self.until(lambda: "Online" in self.window.service_labels[2].text())

    def test_the_knowledge_library_does_not_freeze_the_window(self):
        library = self.window.knowledge_library
        self.window.knowledge_query.setText("abc")
        with mock.patch.object(library, "search_kiwix_catalog", side_effect=lambda q: self.release.wait(30) and []):
            self.quick(self.window.search_kiwix_catalog)
            self.assertFalse(self.window.knowledge_buttons[0].isEnabled())
            self.release.set()
            self.until(lambda: "No catalog matches" in self.window.knowledge_results.toPlainText())
        self.release.clear()
        with mock.patch.object(library, "import_zim", side_effect=lambda p, n: self.release.wait(30) and 7), \
                mock.patch.object(chat_app.QFileDialog, "getOpenFileName", return_value=("a.zim", "")), \
                mock.patch.object(chat_app.QInputDialog, "getInt", return_value=(5, True)):
            self.quick(self.window.import_knowledge_zim)
            self.release.set()
            self.until(lambda: "Imported 7" in self.window.knowledge_results.toPlainText())
        self.assertTrue(self.window.knowledge_buttons[0].isEnabled())

    def test_a_slow_calendar_does_not_freeze_the_window_and_the_device_gets_the_answer(self):
        future = concurrent.futures.Future()
        with mock.patch.object(chat_app.agenda, "respond", side_effect=lambda *a: self.release.wait(30) and "Nothing today."):
            self.quick(self.window.companion_ask, "what's on my calendar today", future)
            self.assertFalse(future.done())
            self.release.set()
            self.until(future.done)
        self.assertEqual(future.result(), "Nothing today.")
        self.assertIn("Nothing today.", self.text())
        self.assertFalse(self.window.silent_next_reply)

    def test_the_window_opens_while_the_services_are_still_starting(self):
        started = time.monotonic()
        window = chat_app.JazAIWindow(start_services=lambda: self.release.wait(30))
        try:
            self.assertLess(time.monotonic() - started, 20)
            window.engine.respond = lambda text, show: show("answer to " + text)
            window.chat_input.setText("tell me something")
            window.send_message()
            QTest.qWait(100)
            self.assertIn("still starting", window.chat_display.toPlainText())
            self.assertIn("thinking", window.chat_display.toPlainText())
            self.release.set()
            self.until(lambda: "answer to tell me something" in window.chat_display.toPlainText())
        finally:
            self.release.set()
            window.close()
            window.deleteLater()

    # ---- threads and memory
    def test_finished_tasks_are_released(self):
        def alive():
            gc.collect()
            return sum(isinstance(o, chat_app.FunctionWorker) for o in gc.get_objects())

        self.until(lambda: not self.window.voice_workers)
        before, results = alive(), []
        for number in range(40):
            self.window.run_voice_task(lambda _p, n=number: n, results.append)
        self.until(lambda: not self.window.voice_workers)
        self.assertEqual(sorted(results), list(range(40)))
        self.assertLessEqual(alive(), before + 1)

    def test_a_result_that_arrives_while_closing_starts_nothing(self):
        with mock.patch.object(chat_app, "stop_started_services"):
            self.window.close()
        called = []
        worker = self.window.run_voice_task(lambda _p: 1, called.append)
        QTest.qWait(50)
        self.assertFalse(worker.isRunning() or worker.isFinished())
        self.assertEqual(called, [])

    def test_closing_during_an_answer_does_not_wait_for_it(self):
        self.window.engine.respond = lambda text, show: show(self.release.wait(60) and "late")
        future = concurrent.futures.Future()
        self.window.companion_ask("tell me something", future)
        QTest.qWait(100)                            # until the question has really been sent
        with mock.patch.object(chat_app, "stop_started_services") as stopped, mock.patch.object(self.window.engine, "close") as closed:
            started = time.monotonic()
            self.window.close()
            self.assertLess(time.monotonic() - started, 30)
        stopped.assert_called_once()
        closed.assert_not_called()                  # it would wait behind the stuck call
        self.assertEqual(future.result(0), "JazAI is closing.")
        self.assertFalse(self.window.isVisible())

    def test_closing_waits_for_a_message_that_is_being_saved(self):
        self.window.engine.observation_enabled = True
        self.window.engine.respond = lambda text, show: show(time.sleep(1) or "saved")
        self.window.chat_input.setText("tell me something")
        self.window.send_message()
        QTest.qWait(100)
        self.window.close()
        self.assertTrue(self.window.worker.isFinished())

    def test_a_service_that_starts_while_closing_is_stopped(self):
        process = mock.Mock()
        chat_app.CLOSING.set()
        chat_app.register_service("voice", process)
        process.terminate.assert_called_once()
        self.assertNotIn("voice", chat_app.STARTED_SERVICES)

    def test_waiting_for_a_service_ends_when_it_died(self):
        started = time.monotonic()
        chat_app.wait_until_online("x", 90, mock.Mock(poll=lambda: 1))
        self.assertLess(time.monotonic() - started, 30)

    # ---- the conversation
    def test_a_reminder_during_an_answer_is_not_lost(self):
        self.window.engine.respond = lambda text, show: show(self.release.wait(30) and "the answer")
        self.window.chat_input.setText("tell me something")
        self.window.send_message()
        self.window.reminder_store.add("pay rent", datetime.now() - timedelta(minutes=1))
        self.window.check_reminders()
        self.release.set()
        self.until(lambda: "the answer" in self.text())
        self.assertIn("Reminder: pay rent.", self.text())
        self.assertNotIn("thinking", self.text())
        self.assertNotIn("\n\n", self.text())

    def test_a_message_typed_while_the_last_one_is_saved_goes_out_after_it(self):
        asked = []

        def respond(text, show):
            asked.append(text)
            show("answer to " + text)
            if text == "first":
                self.release.wait(30)               # the memory service is slow
        self.window.engine.respond = respond
        self.window.chat_input.setText("first")
        self.window.send_message()
        self.until(lambda: "answer to first" in self.text())
        self.window.chat_input.setText("second")
        self.window.send_message()
        self.window.send_message()                  # an impatient second Enter
        self.assertEqual((asked, self.window.chat_input.text()), (["first"], "second"))
        self.release.set()
        self.until(lambda: "answer to second" in self.text())
        QTest.qWait(100)
        self.assertEqual((asked, self.window.chat_input.text()), (["first", "second"], ""))

    def test_a_reminder_that_comes_due_while_closing_is_kept(self):
        self.window.reminder_store.add("pay rent", datetime.now() - timedelta(minutes=1))
        with mock.patch.object(chat_app, "stop_started_services"):
            self.window.close()
        self.window.check_reminders()               # its timer can still fire once after a long close
        self.assertEqual(len(self.window.reminder_store.pending()), 1)

    def test_a_reminder_that_cannot_be_removed_is_said_once(self):
        self.window.reminder_store.add("pay rent", datetime.now() - timedelta(minutes=1))
        with mock.patch.object(self.window.reminder_store, "remove", side_effect=PermissionError(13, "busy")):
            self.window.check_reminders()
            self.window.check_reminders()
        self.assertEqual(self.text().count("pay rent"), 1)

    def test_a_reminder_does_not_use_up_the_silence_of_a_device_answer(self):
        self.window.silent_next_reply = True
        self.window.speak_alert("Reminder")
        self.assertTrue(self.window.silent_next_reply)

    # ---- a permission question on the screen lets other messages in
    def during_the_question(self, inside, message="open notepad"):
        """Ask for something that needs a Yes, and run `inside` while the question is on the screen."""
        def question(*_args):
            inside()
            return chat_app.QMessageBox.No

        future = concurrent.futures.Future()
        with mock.patch.object(chat_app.QMessageBox, "question", side_effect=question) as asked, \
                mock.patch.object(chat_app.commands, "load_targets", return_value={"apps": {"notepad": "notepad.exe"}}):
            self.window.companion_ask(message, future)
        asked.assert_called_once()
        return future

    def test_a_second_device_during_a_permission_question_leaves_both_answered(self):
        second = concurrent.futures.Future()
        first = self.during_the_question(lambda: self.window.companion_ask("what time is it", second))
        self.assertIn("It is", second.result(0))
        self.assertEqual(first.result(0), "Okay, I will not do that.")
        self.assertFalse(self.window.silent_next_reply)
        self.assertEqual(self.window.companion_waiting, set())

    def test_a_message_on_the_pc_during_a_permission_question_does_not_take_the_devices_answer(self):
        def type_it():
            self.window.chat_input.setText("what's on my calendar today")
            self.window.send_message()

        with mock.patch.object(chat_app.agenda, "respond", return_value="Nothing today."):
            first = self.during_the_question(type_it)
            self.assertEqual(first.result(0), "Okay, I will not do that.")
            self.until(lambda: "Nothing today." in self.text())

    def test_only_the_devices_answer_stays_silent_on_the_pc(self):
        spoken = []
        self.window.voice_ready = True
        self.window.engine.respond = lambda text, show: show("for the device")
        second = concurrent.futures.Future()
        with mock.patch.object(chat_app.voice_client, "load_settings", return_value={"speak_replies": True, "voice": "bf_emma"}), \
                mock.patch.object(chat_app.voice_client, "speak", side_effect=spoken.append):
            self.during_the_question(lambda: self.window.companion_ask("tell me something", second))
            self.until(lambda: "for the device" in self.text())
            self.until(lambda: not self.window.voice_workers)
            self.assertEqual(spoken, [])
            self.window.speak_reply("for the pc")
            self.until(lambda: spoken == ["for the pc"])
        self.window.voice_ready = False

    def test_a_failing_command_still_answers_the_device(self):
        future = concurrent.futures.Future()
        with mock.patch.object(self.window, "try_command", side_effect=OverflowError("x")), mock.patch("builtins.print"):
            self.window.companion_ask("anything", future)
        self.assertEqual(future.result(0), "Sorry, something went wrong.")
        self.assertFalse(self.window.silent_next_reply)

    def test_the_device_gets_its_answer_even_if_showing_it_fails(self):
        self.window.engine.respond = lambda text, show: show("the answer")
        future = concurrent.futures.Future()
        with mock.patch.object(self.window, "show_answer", side_effect=lambda answer: self.assertTrue(future.done())) as shown:
            self.window.companion_ask("tell me something", future)
            self.until(lambda: shown.called)
        self.assertEqual(future.result(0), "the answer")

    def test_a_locked_personality_file_is_reported(self):
        with mock.patch.object(chat_app.persona, "save_settings", side_effect=PermissionError(13, "busy")):
            self.window.save_persona()
        self.assertIn("busy", self.window.persona_status.text())

    def test_the_brain_is_read_once_more_later(self):
        self.window.change_page(1)
        for _ in range(3):
            self.window.refresh_brain_soon()
        self.assertTrue(self.window.late_refresh_timer.isActive())
        with mock.patch.object(self.window.brain_page, "reload") as reload:
            self.window.refresh_brain_late()
            self.window.change_page(0)
            self.window.refresh_brain_late()
        reload.assert_called_once()
        self.window.refresh_brain_soon()

    def test_locked_companion_settings_are_reported(self):
        with mock.patch.object(chat_app.companion, "save_settings", side_effect=PermissionError(13, "busy")), \
                mock.patch.object(self.window, "start_companion_if_enabled") as started:
            self.window.companion_box.setChecked(True)
            self.assertIn("busy", self.window.companion_status.text())
            self.assertFalse(self.window.companion_box.isChecked())
            started.assert_not_called()
            self.window.companion_status.setText("")
            self.window.companion_code_label.setText("")
            self.window.companion_forget()
        self.assertIn("busy", self.window.companion_status.text())
        self.assertEqual(self.window.companion_code_label.text(), "")


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class ProcessTests(unittest.TestCase):
    def run_app(self, folder, body, **kwargs):
        code = ("import sys, os, time, threading\nsys.path.insert(0, %r)\nfrom app.ui import chat_app as ca\n"
                "from PySide6.QtCore import QTimer\nfrom PySide6.QtWidgets import QMessageBox\n"
                "ca.start_required_services = lambda: None\nca.online = lambda url: False\n" % SRC) + textwrap.dedent(body)
        env = dict(os.environ, LOCALAPPDATA=folder, QT_QPA_PLATFORM="offscreen")
        process = subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   errors="replace", **kwargs)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        watchdog = threading.Timer(180, process.kill)       # a program that hangs must not hang the tests
        watchdog.start()
        self.addCleanup(watchdog.cancel)
        return process

    def test_the_program_ends_cleanly_with_a_stuck_thread(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            process = self.run_app(folder, """
                ca.CLOSE_WAIT_MS = 200
                shown = ca.JazAIWindow.show
                def show(window):
                    shown(window)
                    window.run_voice_task(lambda p: time.sleep(300))
                    window.model_worker = ca.FunctionWorker(lambda p: time.sleep(300))
                    window.model_worker.start()
                    QTimer.singleShot(300, window.close)
                ca.JazAIWindow.show = show
                ca.main()
                """)
            try:
                output, _ = process.communicate(timeout=150)
            finally:
                process.kill()
        self.assertEqual(process.returncode, 0, output)
        # Only this message means an abort. "QThreadStorage: entry ... destroyed" is normal when Windows ends a program.
        self.assertNotIn("Destroyed while thread", output)

    def test_a_second_start_shows_the_first_window(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            first = self.run_app(folder, """
                ca.JazAIWindow.bring_to_front = lambda w: (print("front", flush=True), QTimer.singleShot(0, w.close))
                shown = ca.JazAIWindow.show
                ca.JazAIWindow.show = lambda w: (shown(w), print("open", flush=True))
                ca.main()
                """)
            try:
                self.assertIn("open\n", first.stdout)       # reads up to that line; Qt may have printed others before it
                second = self.run_app(folder, """
                    ca.JazAIWindow = None
                    ca.main()
                    """)
                output, _ = second.communicate(timeout=150)
                self.assertEqual(second.returncode, 0, output)
                self.assertIn("front", first.communicate(timeout=150)[0])
            finally:
                first.kill()

    def second_start(self, folder, action):
        """The first one does `action` in its window once it is told to; a second one is started then. Returns what both printed."""
        first = self.run_app(folder, """
            ca.stop_started_services = lambda: time.sleep(6)
            ca.JazAIWindow.bring_to_front = lambda w: print("front", flush=True)
            shown = ca.JazAIWindow.show
            def show(window):
                shown(window)
                def act():
                    print("ready", flush=True)
                    %s
                QTimer.singleShot(0, act)
            ca.JazAIWindow.show = show
            ca.main()
            """ % action)
        try:
            line = first.stdout.readline()
            while line and line.strip() != "ready":             # Qt may print a warning first
                line = first.stdout.readline()
            self.assertEqual(line.strip(), "ready")
            second = self.run_app(folder, """
                shown = ca.JazAIWindow.show
                ca.JazAIWindow.show = lambda w: (shown(w), print("second open", flush=True), QTimer.singleShot(0, w.close))
                asked = ca.show_running_instance
                ca.show_running_instance = lambda name: asked(name, wait_ms=60000)
                ca.stop_started_services = lambda: None
                ca.main()
                """)
            output, _ = second.communicate(timeout=60)
        finally:
            first.kill()
            rest = first.communicate(timeout=20)[0]
        return rest, output

    def test_a_second_start_opens_after_the_first_has_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = self.second_start(folder, "window.close()")
        self.assertIn("second open", second)
        self.assertNotIn("front", first)

    def test_a_second_start_does_not_open_beside_a_busy_first(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = self.second_start(folder, "time.sleep(6)")
        self.assertNotIn("second open", second)
        self.assertIn("front", first)

    def test_a_second_start_waits_until_the_first_has_stopped_its_services(self):
        # Opening earlier, the second one finds the memory service running and loses it when the first one stops it.
        limits = inspect.signature(chat_app.show_running_instance).parameters
        self.assertGreater(limits["wait_ms"].default, chat_app.SAVE_WAIT_MS + chat_app.CLOSE_WAIT_MS + 20000)

    def test_the_program_ends_when_a_task_fails_while_closing(self):
        # Its message box used to open after the window was gone, and JazAI then ran on without a window.
        with tempfile.TemporaryDirectory() as folder:
            process = self.run_app(folder, """
                shown = ca.JazAIWindow.show
                def show(window):
                    shown(window)
                    def act():
                        window.model_worker = ca.FunctionWorker(lambda p: time.sleep(0.5) or 1 / 0)
                        window.model_worker.failed.connect(window.model_switch_failed)
                        window.model_worker.start()
                        window.close()
                    QTimer.singleShot(0, act)
                    QTimer.singleShot(3000, lambda: ca.QApplication.activeModalWidget() and ca.QApplication.activeModalWidget().accept())
                ca.JazAIWindow.show = show
                ca.main()
                """)
            try:
                output, _ = process.communicate(timeout=30)
            finally:
                process.kill()
        self.assertEqual(process.returncode, 0, output)

    def test_drawing_does_not_wait_long_for_a_busy_thread(self):
        with tempfile.TemporaryDirectory() as folder:
            process = self.run_app(folder, """
                ca.JazAIWindow.show = lambda w: (print("interval", sys.getswitchinterval()), QTimer.singleShot(0, w.close))
                ca.main()
                """)
            output, _ = process.communicate(timeout=40)
        self.assertIn("interval 0.001", output)

    def test_a_damaged_memory_setting_is_explained(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            config = Path(folder) / "JazAI" / "config"
            config.mkdir(parents=True)
            (config / "memory.json").write_text("{")
            process = self.run_app(folder, """
                QMessageBox.critical = lambda *a: print("shown:", a[2])
                ca.main()
                """)
            output, _ = process.communicate(timeout=150)
        self.assertIn("shown: The JazAI memory configuration is invalid", output)
        self.assertEqual(process.returncode, 1)


if __name__ == "__main__":
    unittest.main()
