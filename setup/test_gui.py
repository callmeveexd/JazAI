import os, tempfile, unittest
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from unittest import mock

tmp = tempfile.mkdtemp()
os.environ["LOCALAPPDATA"] = tmp + "/Local"
os.environ["HOME"] = os.environ["USERPROFILE"] = tmp + "/Home"     # Windows uses the second: backups go to Documents there
os.environ["APPDATA"] = tmp + "/Roaming"

from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication.instance() or QApplication([])
import jazai_setup_gui as gui


class GuiTests(unittest.TestCase):
    def test_backup_runs_and_logs(self):
        window = gui.SetupWindow()
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            window.start("backup")
            window.worker.wait(10000)
            app.processEvents()
        self.assertIn("Backed up", window.log.toPlainText())
        self.assertIn("Done.", window.log.toPlainText())

    def test_question_is_answered_from_the_window(self):
        window = gui.SetupWindow()
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            import threading
            result = []
            t = threading.Thread(target=lambda: result.append(window.context.ask("Proceed?")))
            t.start()
            for _ in range(50):
                app.processEvents()
                t.join(0.05)
                if not t.is_alive():
                    break
        self.assertEqual(result, [False])


if __name__ == "__main__":
    unittest.main()
