"""Settings > Internet Access > Home > What JazAI may control, and what it has done."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QHeaderView, QLabel, QListWidget, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from app.core import home, home_actions


def _tick(checked: bool, enabled: bool = True) -> QTableWidgetItem:
    item = QTableWidgetItem()
    item.setFlags((Qt.ItemIsUserCheckable | Qt.ItemIsEnabled) if enabled else Qt.ItemIsUserCheckable)
    item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
    return item


class HomeControlDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("What JazAI may control")
        self.resize(640, 620)
        layout = QVBoxLayout(self)
        note = QLabel("Only ticked devices can be changed. Locks, alarms, doors and gates, heating and cooling, scenes "
                      "and scripts are asked about every time. Others are asked about the first time.\n"
                      "A switch or fan can be anything: tick \"Ask every time\" if it powers something that matters.")
        note.setWordWrap(True)
        layout.addWidget(note)
        entities = home.load()["entities"]
        control = home_actions.load_control()
        self.rows = sorted((n, e) for e, n in entities.items() if e.split(".")[0] in home_actions.CONTROLLABLE)
        self.table = QTableWidget(len(self.rows), 3)
        self.table.setHorizontalHeaderLabels(["Device", "May control", "Ask every time"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for row, (name, entity) in enumerate(self.rows):
            label = QTableWidgetItem("%s  (%s)" % (name, entity))
            label.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(row, 0, label)
            self.table.setItem(row, 1, _tick(entity in control["control"]))
            # a cover's kind is only known when it is used: doors and gates are always asked about, whatever is ticked here
            forced = not entity.startswith("cover.") and home_actions.sensitive(entity, name)
            self.table.setItem(row, 2, _tick(forced or entity in control["ask"], not forced))
        layout.addWidget(self.table)
        if not self.rows:
            layout.addWidget(QLabel("First tick the devices under Settings > Internet Access > Home > Home Assistant."))
        layout.addWidget(QLabel("Recent actions"))
        log = QListWidget()
        log.addItems(home_actions.recent() or ["None yet."])
        layout.addWidget(log)
        buttons = QHBoxLayout()
        for text, action in (("Save", self.save), ("Cancel", self.reject)):
            button = QPushButton(text)
            button.clicked.connect(action)
            buttons.addWidget(button)
        layout.addLayout(buttons)

    def _ticked(self, column: int) -> set:
        return {entity for row, (_name, entity) in enumerate(self.rows)
                if self.table.item(row, column).checkState() == Qt.Checked}

    def save(self):
        chosen = {entity for entity in self._ticked(2)
                  if self.table.item([e for _n, e in self.rows].index(entity), 2).flags() & Qt.ItemIsEnabled}
        try:
            home_actions.save_control(self._ticked(1), chosen)
        except OSError as error:
            QMessageBox.warning(self, "What JazAI may control", "Nothing was saved: %s" % error)
            return
        self.accept()
