import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QLineEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget
    from app.ui import ui_text
except ImportError:
    ui_text = None


@unittest.skipIf(ui_text is None, "PySide6 is not installed")
class WordingTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(ui_text.uninstall, self.app)

    def write(self, text):
        (self.folder / "ui_text.toml").write_text(text, encoding="utf-8-sig")

    def test_your_file_can_be_read(self):
        data = tomllib.loads((SRC / "app/branding/ui_text.toml").read_text(encoding="utf-8-sig"))
        self.assertIn("Main window", data)

    def test_unchanged_lines_touch_nothing(self):
        before = QLabel.__dict__.get("setText")
        self.write('["a"]\n"Send" = "Send"\n')
        self.assertIsNone(ui_text.install(self.app, self.folder))
        self.assertIs(QLabel.__dict__.get("setText"), before)

    def test_a_mistake_keeps_the_built_in_wording(self):
        self.write('["a"]\n"Send" = Go\n')
        self.assertIn("line 2", ui_text.install(self.app, self.folder))
        self.assertEqual(ui_text.t("Send"), "Send")

    def test_windows_buttons_tabs_and_later_changes_are_reworded(self):
        self.write('["a"]\n"Send" = "Go"\n"Title" = "Mine"\n"Type" = "Write"\n"Find" = "Look"\n'
                   '"Model: {}" = "Brain: {}"\n"{}: {}" = "nonsense {}"\n')
        self.assertIsNone(ui_text.install(self.app, self.folder))
        window = QDialog()
        window.setWindowTitle("Title")
        layout = QVBoxLayout(window)
        button, label, entry, tabs = QPushButton("Send"), QLabel("x"), QLineEdit(), QTabWidget()
        entry.setPlaceholderText("Type")
        tabs.addTab(QWidget(), "Find")
        for widget in (button, label, entry, tabs):
            layout.addWidget(widget)
        window.show()
        self.app.processEvents()
        label.setText("Model: qwen")
        self.assertEqual((window.windowTitle(), button.text(), entry.placeholderText(), tabs.tabText(0), label.text()),
                         ("Mine", "Go", "Write", "Look", "Brain: qwen"))
        self.assertEqual(ui_text.t("a: b"), "a: b")
        window.close()

    def test_swapped_or_longer_wording_is_applied_once(self):
        self.write('["a"]\n"Send" = "Chat"\n"Chat" = "Send"\n"Version: {}" = "Version: {} (mine)"\n')
        ui_text.install(self.app, self.folder)
        window = QDialog()
        layout = QVBoxLayout(window)
        built, later, label = QPushButton("Send"), QPushButton(), QLabel("Version: 1")
        later.setText("Chat")
        for widget in (built, later, label):
            layout.addWidget(widget)
        for _ in range(3):
            window.show()
            self.app.processEvents()
            window.hide()
        self.assertEqual((built.text(), later.text(), label.text()), ("Chat", "Send", "Version: 1 (mine)"))

    def test_marks_in_your_wording_are_shown_in_the_chat_and_thinking_is_removed(self):
        from PySide6.QtWidgets import QTextEdit
        from app.ui import chat_app
        self.write('["a"]\n"JazAI is thinking..." = "<3 A  & <b>B</b>"\n')
        ui_text.install(self.app, self.folder)
        window = type("Window", (), {})()
        window.chat_display = QTextEdit()
        window.chat_display.append("hello")
        window.chat_display.append(chat_app.thinking_line())
        self.assertIn("<b>B</b>", window.chat_display.toPlainText())
        chat_app.JazAIWindow.remove_thinking_message(window)
        self.assertEqual(window.chat_display.toPlainText(), "hello")

    def test_the_icon_slot(self):
        self.write('["App icon"]\nfile = "app-icon.png"\n')
        self.assertFalse(ui_text.set_icon(self.app, self.folder))
        (self.folder / "app-icon.png").write_bytes(b"not a picture")
        self.assertFalse(ui_text.set_icon(self.app, self.folder))


if __name__ == "__main__":
    unittest.main()
