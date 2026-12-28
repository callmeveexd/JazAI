"""Pick which memories to copy from another brain. Choosing does nothing by itself; the Brain page asks again before copying."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)


class CopyDialog(QDialog):
    def __init__(self, source_name, items, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Copy memories to this brain")
        self.resize(560, 520)
        self.items = items
        layout = QVBoxLayout(self)
        intro = QLabel("Tick the memories to copy from <b>%s</b> into this brain. Nothing is copied until you "
                       "confirm on the next step, and the other brain is never changed." % _esc(source_name))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter memories...")
        self.filter.textChanged.connect(self._apply_filter)
        layout.addWidget(self.filter)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setWordWrap(True)
        for item in items:
            row = QListWidgetItem(item["label"] + ("   (already in this brain)" if item["duplicate"] else ""))
            row.setToolTip(item["text"])
            row.setData(Qt.UserRole, item["key"])
            if item["duplicate"]:
                row.setFlags(Qt.ItemIsSelectable)
            else:
                row.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                row.setCheckState(Qt.Unchecked)
            self.list.addItem(row)
        self.list.itemChanged.connect(lambda *_: self._update())
        layout.addWidget(self.list, 1)
        quick = QHBoxLayout()
        all_button = QPushButton("Tick all shown")
        all_button.clicked.connect(lambda: self.set_shown(True))
        none_button = QPushButton("Untick all")
        none_button.clicked.connect(lambda: self.set_shown(False, everything=True))
        quick.addWidget(all_button)
        quick.addWidget(none_button)
        quick.addStretch(1)
        self.count = QLabel("")
        quick.addWidget(self.count)
        layout.addLayout(quick)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.copy_button = self.buttons.addButton("Next: review and copy", QDialogButtonBox.AcceptRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._update()

    def _rows(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def _apply_filter(self, text):
        needle = text.strip().lower()
        for row, item in zip(self._rows(), self.items):
            row.setHidden(bool(needle) and needle not in item["text"].lower())

    def set_shown(self, on, everything=False):
        self.list.blockSignals(True)            # one count at the end, not one per memory (that is slow with 1000 of them)
        for row in self._rows():
            if row.flags() & Qt.ItemIsUserCheckable and (everything or not row.isHidden()):
                row.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.list.blockSignals(False)
        self.list.viewport().update()
        self._update()

    def ticked(self):
        keys = {row.data(Qt.UserRole) for row in self._rows()
                if row.flags() & Qt.ItemIsUserCheckable and row.checkState() == Qt.Checked}
        return [item for item in self.items if item["key"] in keys]

    def _update(self):
        n = len(self.ticked())
        self.count.setText("%d ticked" % n)
        self.copy_button.setEnabled(n > 0)


def _esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
