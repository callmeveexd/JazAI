"""Settings > Internet Access > Companion > Network: the port, the addresses a board can use, and the phone (internet) path.

The panel only edits the companion settings file and shows information. It never starts Tailscale and never runs
the commands it displays; you type those yourself.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from app.core import companion, companion_net

EXPLAIN = (
    "The board finds JazAI by this computer's address and a port. 3920 is the default; change it only if something "
    "else on this computer already uses it, and then change it on the board too (its Settings page). "
    "Say \"hey jaz open settings\" to the board to open its page."
)
PHONE_TEXT = (
    "Phone hotspot path (off by default). When your home Wi-Fi is not available, the board can join your iPhone or "
    "Android hotspot and reach this computer over the internet through a Tailscale Funnel address. This opens a "
    "second, separate listener (below) that only accepts boards you have already paired, never new pairings, and "
    "locks itself after repeated wrong tokens. Setup steps and what it exposes: docs/companion-phone.md."
)


class CompanionNetworkPanel(QWidget):
    addresses_found = Signal(str)

    def __init__(self, on_change=None, parent=None, load=companion.load_settings, save=companion.save_settings,
                 tailscale=companion_net.tailscale_status, addresses=companion_net.local_addresses):
        super().__init__(parent)
        self._on_change = on_change or (lambda: None)
        self._load, self._save, self._tailscale, self._addresses = load, save, tailscale, addresses
        settings = load()

        heading = QLabel("Companion network")
        heading.setStyleSheet("font-size: 16px; font-weight: bold; padding-top: 8px;")
        info = QLabel(EXPLAIN)
        info.setWordWrap(True)

        self.port_box = QSpinBox()
        self.port_box.setRange(companion_net.MIN_PORT, companion_net.MAX_PORT)
        self.port_box.setValue(settings["port"])
        self.apply_button = QPushButton("Use this port (restarts the companion link)")
        self.apply_button.clicked.connect(self.apply_port)
        self.port_status = QLabel("")
        self.port_status.setWordWrap(True)
        port_row = QHBoxLayout()
        port_row.addWidget(QLabel("Port:"))
        port_row.addWidget(self.port_box)
        port_row.addStretch()

        self.check_button = QPushButton("Show the addresses a board can use")
        self.check_button.clicked.connect(self.refresh_addresses)
        self.addresses_found.connect(self.show_addresses)
        self.addresses_view = QPlainTextEdit()
        self.addresses_view.setReadOnly(True)
        self.addresses_view.setMaximumHeight(130)
        self.addresses_view.setPlaceholderText("Press the button above.")

        phone = QLabel(PHONE_TEXT)
        phone.setWordWrap(True)
        self.remote_box = QCheckBox("Allow the phone hotspot path (internet, paired boards only)")
        self.remote_box.setChecked(settings["remote"])
        self.remote_box.toggled.connect(self.remote_toggled)
        self.remote_port_box = QSpinBox()
        self.remote_port_box.setRange(companion_net.MIN_PORT, companion_net.MAX_PORT)
        self.remote_port_box.setValue(settings["remote_port"])
        self.remote_port_box.setKeyboardTracking(False)     # typing a number restarts the link once, not at every digit
        self.remote_port_box.valueChanged.connect(self.remote_port_changed)
        remote_row = QHBoxLayout()
        remote_row.addWidget(QLabel("Port for the tunnel:"))
        remote_row.addWidget(self.remote_port_box)
        remote_row.addStretch()
        self.commands_view = QPlainTextEdit()
        self.commands_view.setReadOnly(True)
        self.commands_view.setMaximumHeight(110)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (heading, info):
            layout.addWidget(widget)
        layout.addLayout(port_row)
        for widget in (self.apply_button, self.port_status, self.check_button, self.addresses_view, phone, self.remote_box):
            layout.addWidget(widget)
        layout.addLayout(remote_row)
        layout.addWidget(self.commands_view)
        self.refresh_commands()

    def store(self, settings):
        try:
            self._save(settings)
            return True
        except OSError as error:
            self.port_status.setText("Could not save the companion settings: %s" % error)
            return False

    # -- the port
    def apply_port(self):
        settings = self._load()
        port = companion_net.valid_port(self.port_box.value())
        if port is None:
            self.port_status.setText("Use a port between %d and %d." % (companion_net.MIN_PORT, companion_net.MAX_PORT))
            return
        if port == settings["remote_port"]:
            self.port_status.setText("That is the tunnel port. Pick a different one.")
            return
        settings["port"] = port
        if not self.store(settings):
            return
        self.port_status.setText("Saved. The companion link uses port %d now. Set the same port on the board." % port)
        self._on_change()

    # -- the phone path
    def remote_toggled(self, checked):
        settings = self._load()
        settings["remote"] = bool(checked)
        if not self.store(settings):
            return
        self.refresh_commands()
        self._on_change()

    def remote_port_changed(self, value):
        settings = self._load()
        port = companion_net.valid_port(value)
        if port is None or port == settings["port"]:
            self.refresh_commands()
            return
        settings["remote_port"] = port
        if not self.store(settings):
            return
        self.refresh_commands()
        if settings["remote"]:
            self._on_change()

    def refresh_commands(self):
        settings = self._load()
        if not settings["remote"]:
            self.commands_view.setPlainText("The phone hotspot path is off, so there is nothing to run.")
            return
        commands = companion_net.funnel_commands(settings["remote_port"])
        self.commands_view.setPlainText(
            "In a PowerShell window, once Tailscale is set up (see docs/companion-phone.md):\n"
            "  start:  %s\n  check:  %s\n  stop:   %s\n"
            "JazAI never runs these for you." % (commands["on"], commands["status"], commands["off"]))

    # -- what is available
    def refresh_addresses(self):
        """Windows can take seconds to look up its own name, and Tailscale to answer: not on the window's thread."""
        self.check_button.setEnabled(False)
        self.addresses_view.setPlainText("Looking...")

        def work():
            try:
                text = self.addresses_text()
            except Exception as error:
                text = "Could not read the addresses: %s" % error
            try:
                self.addresses_found.emit(text)
            except RuntimeError:                # JazAI was closed in the meantime
                pass

        threading.Thread(target=work, name="companion-addresses", daemon=True).start()

    def show_addresses(self, text):
        self.addresses_view.setPlainText(text)
        self.check_button.setEnabled(True)

    def addresses_text(self):
        lines = []
        rows = companion_net.describe_addresses(self._addresses())
        for address, what in rows:
            lines.append("%s  (%s)" % (address, what))
        if not rows:
            lines.append("No network address found on this computer.")
        lines.append("Mobile Hotspot (if you turn it on in Windows): 192.168.137.1")
        status = self._tailscale()
        lines.append(status["note"])
        if status.get("name"):
            lines.append("Tailscale name: %s" % status["name"])
        return "\n".join(lines)
