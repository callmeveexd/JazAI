"""Windows cannot rename a folder that any program has as its current folder. An Ollama started by JazAI stays open
after JazAI closes, so neither JazAI nor anything it starts may run inside the app folder."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    from app.ui import chat_app
except ImportError:
    chat_app = None


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.data = Path(folder.name).resolve() / "JazAI"
        patch = mock.patch.object(chat_app, "APP_DATA_DIR", self.data)
        patch.start()
        self.addCleanup(patch.stop)

    def test_services_and_jazai_itself_run_outside_the_app_folder(self):
        app = self.data / "app" / "src"
        app.mkdir(parents=True)
        os.chdir(app)
        chat_app.CLOSING.clear()
        chat_app.leave_app_folder()
        self.assertEqual(Path.cwd().resolve(), self.data)
        note = self.data / "where.txt"
        code = "import os,sys; open(sys.argv[1] + '.new', 'w').write(os.getcwd()); os.replace(sys.argv[1] + '.new', sys.argv[1])"
        with mock.patch.object(chat_app.subprocess, "CREATE_NO_WINDOW", 0, create=True):
            self.assertTrue(chat_app.start_service([sys.executable, "-c", code, str(note)]))
        end = time.monotonic() + 90
        while not note.exists() and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(Path(note.read_text()).resolve(), self.data)

    def test_it_is_the_first_thing_the_program_does(self):
        text = Path(chat_app.__file__).read_text(encoding="utf-8-sig")
        body = text[text.index("def main():"):]
        self.assertLess(body.index("leave_app_folder()"), body.index("QApplication("))

    def test_a_folder_that_cannot_be_used_does_not_stop_jazai(self):
        with mock.patch.object(chat_app.os, "chdir", side_effect=PermissionError("no")):
            chat_app.leave_app_folder()

    def test_setup_recognises_an_open_jazai(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "setup"))
        self.addCleanup(sys.path.pop, 0)
        import jazai_setup
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.data.parent)}):
            context = jazai_setup.Context(yes=True)
        jazai_setup.require_closed(context)
        with mock.patch.object(jazai_setup, "open_pipes", lambda: [chat_app.instance_name()]):
            self.assertRaisesRegex(jazai_setup.SetupError, "JazAI is open", jazai_setup.require_closed, context)

    def test_the_start_menu_setup_is_refreshed_when_jazai_starts(self):
        window = mock.Mock()
        with mock.patch.object(chat_app.updater, "installed_layout", lambda: True), \
                mock.patch.object(chat_app.updater, "refresh_setup_tools") as refresh, \
                mock.patch.object(chat_app.updater, "check_latest", lambda force: (None, "")):
            chat_app.JazAIWindow.check_for_update(window)
            window.run_voice_task.call_args[0][0](None)
        refresh.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
