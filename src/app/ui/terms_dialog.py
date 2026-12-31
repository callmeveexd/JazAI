"""The terms of use, with a yes or a no. Closing the window any other way is a no."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTextEdit, QVBoxLayout

ROLLBACK = 2


class TermsDialog(QDialog):
    closing = False             # a second start of JazAI treats this like its window and brings it forward

    def __init__(self, text, note, parent=None, can_go_back=False):
        super().__init__(parent)
        self.setWindowTitle("JazAI Terms of Use")
        self.resize(640, 520)
        layout = QVBoxLayout(self)
        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        layout.addWidget(view)
        label = QLabel(note)
        label.setWordWrap(True)
        layout.addWidget(label)
        buttons = QDialogButtonBox()
        self.agree_button = buttons.addButton("I agree", QDialogButtonBox.ButtonRole.AcceptRole)
        self.decline_button = buttons.addButton("Decline", QDialogButtonBox.ButtonRole.RejectRole)
        self.back_button = None
        if can_go_back:
            self.back_button = buttons.addButton("Go back to the previous version", QDialogButtonBox.ButtonRole.ActionRole)
            self.back_button.clicked.connect(lambda: self.done(ROLLBACK))
        self.decline_button.setDefault(True)        # Enter on a window you did not expect must not agree
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def bring_to_front(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
