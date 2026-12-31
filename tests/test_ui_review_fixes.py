"""0.2.0 review of the Brain page, the chat box and Settings dialogs."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import QApplication, QDialog, QLineEdit
    from app.ui import brain_view, chat_app, home_control_dialog
except ImportError:
    brain_view = None


def graph(*names):
    nodes = [{"key": "b:" + n, "bank": "b", "id": n, "label": n, "text": "memory " + n, "context": "", "date": "",
              "entities": [], "color": "", "fact": "world", "tags": []} for n in names]
    return {"nodes": nodes, "edges": [], "banks": ["b"]}


@unittest.skipIf(brain_view is None, "PySide6 is not installed")
class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def page(self):
        document = QTextDocument()
        page = brain_view.BrainPage("b", "http://127.0.0.1:1", document, lambda text: True, lambda *a: None)
        page._document = document
        page._loaded(([], graph("a", "z"), None))
        page.view.focus_node("b:z")
        self.assertIn("memory z", page.inspector.toPlainText())
        return page

    def test_a_refresh_keeps_the_memory_you_are_reading_and_your_tab(self):
        page = self.page()
        page.tabs.setCurrentIndex(0)
        page._loaded(([], graph("a", "z", "new"), None))
        self.assertEqual((page.view.selected, page.tabs.currentIndex()), ("b:z", 0))
        self.assertIn("memory z", page.inspector.toPlainText())

    def test_a_memory_that_is_gone_is_not_left_in_the_inspector(self):
        page = self.page()
        page._loaded(([], graph("a"), None))
        self.assertIsNone(page.view.selected)
        self.assertEqual((page.inspector.toPlainText(), page.neighbor_list.count()), ("", 0))

    def window(self, send):
        window = mock.Mock()
        window.chat_input = QLineEdit("half a sentence")
        window.sent = []

        def send_message():
            if send:
                window.sent.append(window.chat_input.text())
                window.chat_input.clear()

        window.send_message = send_message
        window.send_beside_draft = lambda text: chat_app.JazAIWindow.send_beside_draft(window, text)
        window.answering.return_value = False
        return window

    def test_talking_or_using_the_orb_or_brain_chat_keeps_your_typed_draft(self):
        for call in ("heard", "quick_submit", "brain_submit"):
            window = self.window(send=True)
            getattr(chat_app.JazAIWindow, call)(window, "spoken words")
            self.assertEqual((window.sent, window.chat_input.text()), (["spoken words"], "half a sentence"), call)

    def test_words_that_could_not_be_sent_stay_in_the_box(self):
        window = self.window(send=False)
        chat_app.JazAIWindow.heard(window, "spoken words")
        self.assertEqual(window.chat_input.text(), "spoken words")

    def test_a_settings_file_that_cannot_be_written_is_said(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
            dialog = home_control_dialog.HomeControlDialog(None)
            with mock.patch.object(home_control_dialog.home_actions, "save_control", side_effect=OSError("busy")), \
                    mock.patch.object(home_control_dialog.QMessageBox, "warning") as warning:
                dialog.save()
            warning.assert_called_once()
            self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
            with mock.patch.object(chat_app.commands, "save_approved", side_effect=OSError("busy")), \
                    mock.patch.object(chat_app.QMessageBox, "warning") as warning, \
                    mock.patch.object(chat_app.QMessageBox, "information") as information:
                chat_app.JazAIWindow.forget_command_approvals(None)
            warning.assert_called_once()
            information.assert_not_called()


if __name__ == "__main__":
    unittest.main()
