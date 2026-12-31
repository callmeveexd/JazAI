"""Settings > Internet Access > Home: the address, the token and the devices JazAI may read."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout)

from app.core import home


class HomeDialog(QDialog):
    def __init__(self, parent, run_task):
        super().__init__(parent)
        self.run_task = run_task
        self.setWindowTitle("Home Assistant (read only)")
        self.resize(520, 560)
        settings = home.load()
        layout = QVBoxLayout(self)
        note = QLabel("Ticking a device here lets JazAI read it. Changing it is allowed separately.\nMake a long-lived access token on your "
                      "Home Assistant profile page and paste it here.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.url = QLineEdit(settings["url"])
        self.url.setPlaceholderText("http://homeassistant.local:8123")
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setPlaceholderText("Saved. Leave empty to keep it." if home.load_token(settings["url"]) else "Access token")
        self.load_button = QPushButton("Connect and list devices")
        self.load_button.clicked.connect(self.connect_home)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.devices = QListWidget()
        for widget in (self.url, self.token, self.load_button, self.status, self.devices):
            layout.addWidget(widget)
        self.ticked = dict(settings["entities"])
        self.fill(sorted(self.ticked.items(), key=lambda pair: pair[1].lower()))
        row = QHBoxLayout()
        for text, action in (("Save", self.save), ("Forget Home Assistant", self.forget), ("Cancel", self.reject)):
            button = QPushButton(text)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)

    def fill(self, pairs):
        self.devices.clear()
        for entity, name in pairs:
            item = QListWidgetItem("%s  (%s)" % (name, entity))
            item.setData(Qt.UserRole, (entity, name))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if entity in self.ticked else Qt.Unchecked)
            self.devices.addItem(item)

    def chosen(self) -> dict:
        items = (self.devices.item(i) for i in range(self.devices.count()))
        return {e: n for e, n in (tuple(i.data(Qt.UserRole)) for i in items if i.checkState() == Qt.Checked)}

    def connect_home(self):
        try:
            url = home.clean_url(self.url.text())
        except home.HomeError as error:
            self.status.setText(str(error))
            return
        token = self.token.text().strip() or home.load_token(url)
        if not token:
            self.status.setText("Paste the access token for this address.")
            return
        self.ticked = self.chosen()
        self.load_button.setEnabled(False)
        self.status.setText("Connecting...")

        def done(states):
            found = home.readable(states)
            self.fill(found)
            self.load_button.setEnabled(True)
            self.status.setText("%d devices. Tick the ones JazAI may tell you about, then Save." % len(found))

        def failed(error):
            self.load_button.setEnabled(True)
            self.status.setText(error)

        self.run_task(lambda _progress: home.fetch_states(url, token), done, failed)

    def save(self):
        try:
            home.save(self.url.text(), self.chosen(), self.token.text())
        except (home.HomeError, OSError) as error:
            QMessageBox.warning(self, "Home Assistant", str(error))
            return
        self.accept()

    def forget(self):
        if QMessageBox.question(self, "Forget Home Assistant?",
                                "This removes the address, token and device list from JazAI.") == QMessageBox.Yes:
            try:
                home.forget()
            except OSError as error:
                QMessageBox.warning(self, "Home Assistant", "Could not remove it: %s" % error)
                return
            self.accept()
