"""JazAI Setup window: Repair, Update, Backup, Restore and Diagnostics.

Runs inside JazAI's own environment (PySide6). The first install is done by
JazAI-Setup.ps1; uninstalling is done from there too, because a program cannot
remove the folder it is running from.
"""
import json
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jazai_setup as js  # noqa: E402
from PySide6.QtCore import QObject, QThread, Signal, Slot  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPushButton, QTextEdit, QVBoxLayout, QWidget,
)


class Bridge(QObject):
    message = Signal(str)
    question = Signal(str, bool)
    finished = Signal(bool)
    terms = Signal(str)
    extras = Signal(list)


class GuiContext(js.Context):
    capture_output = True           # no console: pip's and Ollama's messages go to the window

    def __init__(self, bridge, **kwargs):
        super().__init__(**kwargs)
        self.bridge = bridge
        self._event = threading.Event()
        self._answer = False

    def log(self, text=""):
        self.bridge.message.emit(text)
        try:
            self.paths.logs.mkdir(parents=True, exist_ok=True)
            with open(self.paths.logs / "setup-gui.log", "a", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except OSError:
            pass

    def ask(self, question, default=True):
        self._event.clear()
        self.bridge.question.emit(question, default)
        self._event.wait()
        return self._answer

    def ask_terms(self, text):
        self._event.clear()
        self.bridge.terms.emit(text)
        self._event.wait()
        return self._answer

    def answer(self, value):
        self._answer = bool(value)
        self._event.set()

    def choose_extras(self, items):
        self._event.clear()
        self.bridge.extras.emit(list(items))
        self._event.wait()
        return self._chosen

    def answer_extras(self, chosen):
        self._chosen = chosen
        self._event.set()


def extras_dialog(items, parent=None):
    """A checkbox per optional part. Returns (dialog, boxes); the dialog is accepted when the user chooses Continue."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("JazAI optional extras")
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Tick what you want added. JazAI works without any of these."))
    boxes = {}
    for key, label, text, ticked in items:
        box = QCheckBox(label[0].upper() + label[1:])
        box.setChecked(bool(ticked))
        layout.addWidget(box)
        note = QLabel(text)
        note.setWordWrap(True)
        note.setIndent(24)
        layout.addWidget(note)
        boxes[key] = box
    buttons = QDialogButtonBox()
    buttons.addButton("Continue", QDialogButtonBox.ButtonRole.AcceptRole)
    buttons.addButton("Skip", QDialogButtonBox.ButtonRole.RejectRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.setMinimumWidth(460)
    return dialog, boxes


def chosen_from(dialog, boxes):
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return [key for key, box in boxes.items() if box.isChecked()]


class Worker(QThread):
    def __init__(self, context, action, file=None):
        super().__init__()
        self.context = context
        self.action = action
        self.file = file

    def run(self):
        ok = True
        try:
            if self.action == "restore":
                js.restore(self.context, self.file)
            else:
                js.ACTIONS[self.action](self.context)
        except js.PROBLEMS as error:
            self.context.log("\nProblem: %s" % js.explain(error))
            ok = False
        except Exception as error:  # keep the window alive
            self.context.log("\nUnexpected error: %s" % error)
            ok = False
        self.context.bridge.finished.emit(ok)


class SetupWindow(QMainWindow):
    BUTTONS = [("Diagnostics", "diagnostics"), ("Repair", "repair"), ("Update", "update"),
               ("Backup", "backup"), ("Restore", "restore"), ("Extras", "extras")]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("JazAI Setup")
        self.resize(760, 520)
        self.bridge = Bridge()
        self.context = GuiContext(self.bridge)
        self.worker = None
        self.bridge.message.connect(self.add_text)
        self.bridge.question.connect(self.on_question)
        self.bridge.terms.connect(self.on_terms)
        self.bridge.extras.connect(self.on_extras)
        self.bridge.finished.connect(self.on_finished)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(QLabel("Manage your JazAI installation. Your settings and memory are never deleted here."))
        row = QHBoxLayout()
        self.buttons = {}
        for label, action in self.BUTTONS:
            button = QPushButton(label)
            button.clicked.connect(lambda _=False, a=action: self.start(a))
            row.addWidget(button)
            self.buttons[action] = button
        layout.addLayout(row)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log)
        self.setCentralWidget(root)

    @Slot(str)
    def add_text(self, text):
        self.log.append(text)

    @Slot(str, bool)
    def on_question(self, question, default):
        answer = QMessageBox.question(self, "JazAI Setup", question)
        self.context.answer(answer == QMessageBox.StandardButton.Yes)

    @Slot(str)
    def on_terms(self, text):
        dialog = QDialog(self)
        dialog.setWindowTitle("JazAI Terms of Use")
        dialog.resize(640, 520)
        layout = QVBoxLayout(dialog)
        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        layout.addWidget(view)
        layout.addWidget(QLabel("Choose I agree to accept these terms. Nothing is installed or changed if you decline."))
        buttons = QDialogButtonBox()
        buttons.addButton("I agree", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Decline", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        self.context.answer(dialog.exec() == QDialog.DialogCode.Accepted)

    @Slot(list)
    def on_extras(self, items):
        self.context.answer_extras(chosen_from(*extras_dialog(items, self)))

    @Slot(bool)
    def on_finished(self, ok):
        self.set_busy(False)
        self.log.append("\nDone." if ok else "\nStopped.")

    def set_busy(self, busy):
        for button in self.buttons.values():
            button.setEnabled(not busy)

    def start(self, action):
        if self.worker is not None and self.worker.isRunning():
            return
        file = None
        if action == "restore":
            start = str(self.context.paths.backups)
            file, _ = QFileDialog.getOpenFileName(self, "Choose a backup", start, "JazAI backups (*.zip)")
            if not file:
                return
        self.log.clear()
        self.set_busy(True)
        self.worker = Worker(self.context, action, file)
        self.worker.start()

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "JazAI Setup", "Please wait for the current task to finish.")
            event.ignore()
            return
        event.accept()


def main():
    app = QApplication(sys.argv)
    if len(sys.argv) == 4 and sys.argv[1] == "--choose-extras":      # asked by the console setup
        items = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        chosen = chosen_from(*extras_dialog(items))
        Path(sys.argv[3]).write_text(json.dumps(chosen), encoding="utf-8")
        return 0
    window = SetupWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
