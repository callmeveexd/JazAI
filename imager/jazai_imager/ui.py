"""The Imager's window: one page for a Raz card, one for a companion board."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from jazai_imager import VERSION, boards, card, disks, image, pairing
from jazai_raz import purpose

STYLE = """
QWidget { background: #0f1114; color: #e8ecf0; font-size: 14px; }
QGroupBox { border: 1px solid #30363d; border-radius: 8px; margin-top: 12px; padding: 14px 10px 8px 10px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; color: #46bec8; }
QLineEdit, QComboBox { background: #161b22; border: 1px solid #3d444d; border-radius: 6px; padding: 6px 8px; min-height: 20px; }
QLineEdit:focus, QComboBox:focus { border-color: #46bec8; }
QComboBox QAbstractItemView { background: #161b22; selection-background-color: #1d3a40; }
QPushButton { background: #21262d; border: 1px solid #3d444d; border-radius: 6px; padding: 7px 14px; }
QPushButton:hover { border-color: #46bec8; }
QPushButton#go { background: #46bec8; color: #06222a; font-weight: 700; border: 0; padding: 10px 22px; }
QPushButton:disabled, QPushButton#go:disabled { background: #1b1f24; color: #7d8590; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #7d8590; border-radius: 4px; background: #161b22; }
QCheckBox::indicator:checked { background: #46bec8; border-color: #46bec8; }
QCheckBox::indicator:disabled { border-color: #30363d; }
QCheckBox:disabled, QLabel:disabled, QLineEdit:disabled { color: #7d8590; }
QLabel#note { color: #9aa4af; font-size: 13px; }
QTabBar::tab { background: #161b22; padding: 9px 18px; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px; }
QTabBar::tab:selected { background: #1d3a40; color: #ffffff; }
QTabWidget::pane { border: 1px solid #30363d; }
QProgressBar { background: #161b22; border: 1px solid #3d444d; border-radius: 6px; text-align: center; height: 20px; }
QProgressBar::chunk { background: #2b7f88; border-radius: 5px; }
QScrollArea { border: 0; }
"""


def note(text):
    label = QLabel(text)
    label.setObjectName("note")
    label.setWordWrap(True)
    return label


def secret(placeholder=""):
    line = QLineEdit()
    line.setEchoMode(QLineEdit.EchoMode.Password)
    line.setPlaceholderText(placeholder)
    return line


def box(title):
    group = QGroupBox(title)
    return group, QFormLayout(group)


class Work(QThread):
    progress = Signal(str, float)            # what, and how far (0 to 1, or -1 when that is not known)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self._job, self._stop = job, threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        try:
            self.done.emit(self._job(lambda what, done, total: self.progress.emit(what, done / total if total else -1.0), self._stop.is_set))
        except image.Stopped:
            self.failed.emit("Stopped. A card that was being written is empty now and has to be written again.")
        except Exception as error:
            self.failed.emit(str(error) or type(error).__name__)


class Page(QScrollArea):
    """A form with one button that starts work, a progress bar, and a line that says what happened."""
    go_text = ""

    def __init__(self, folder):
        super().__init__()
        self.folder, self.work, self._told = Path(folder), None, ""
        self.setWidgetResizable(True)
        inside = QWidget()
        self.layout_ = QVBoxLayout(inside)
        self.setWidget(inside)
        self.build()
        self.go = QPushButton(self.go_text)
        self.go.setObjectName("go")
        self.go.clicked.connect(self.start)
        self.stop = QPushButton("Stop")
        self.stop.setEnabled(False)
        row = QHBoxLayout()
        row.addWidget(self.go)
        row.addWidget(self.stop)
        row.addStretch()
        self.bar = QProgressBar()
        self.bar.hide()
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.layout_.addLayout(row)
        self.layout_.addWidget(self.bar)
        self.layout_.addWidget(self.status)
        self.layout_.addStretch()

    def confirm(self, title, text, yes):
        asking = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self)
        agree = asking.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        asking.setDefaultButton(asking.addButton("Cancel", QMessageBox.ButtonRole.RejectRole))
        asking.exec()
        return asking.clickedButton() is agree

    def run(self, job, finished):
        self.work = Work(job, self)
        self.go.setEnabled(False)
        self.stop.setEnabled(True)
        self.stop.clicked.connect(self.work.stop)
        self.bar.show()
        self.status.setText("Starting...")

        def moved(what, part):
            self.status.setText(what + "...")
            self.bar.setRange(0, 0 if part < 0 else 1000)
            self.bar.setValue(int(part * 1000))

        def over(text):
            self.go.setEnabled(True)
            self.stop.setEnabled(False)
            self.bar.hide()
            self.status.setText(text)
            self.ensureWidgetVisible(self.status)

        self.work.progress.connect(moved)
        self.work.done.connect(lambda result: over(finished(result)))
        self.work.failed.connect(over)
        self.work.start()


class RazPage(Page):
    go_text = "Write the card"

    def build(self):
        group, form = box("This Raz")
        self.name = QLineEdit("JazAI Raz")
        self.purpose = QComboBox()
        for key, (name, _uses) in purpose.PURPOSES.items():
            self.purpose.addItem(name if purpose.available(key) else name + " (not ready yet)", key)
            self.purpose.model().item(self.purpose.count() - 1).setEnabled(purpose.available(key))
        self.purpose.addItem("My own mix", "custom")
        form.addRow("Name", self.name)
        form.addRow("Purpose", self.purpose)
        self.uses = self._choices(form, purpose.USES)
        form.addRow(note("Work for the PC and Home base need an AI model on the Pi. On its first start the Pi then downloads Ollama with its "
                         "own installer from ollama.com, and a model of 1 to 3 GB."))
        self.layout_.addWidget(group)
        self.purpose.currentIndexChanged.connect(self._purpose_chosen)
        for tick in self.uses.values():
            tick.toggled.connect(self._use_changed)
        self._purpose_chosen()

        group, form = box("How it connects")
        self.links = self._choices(form, purpose.LINKS)
        self.links["wifi"].setChecked(True)
        self.links["ethernet"].setChecked(True)
        self.wifi_name, self.wifi_password, self.country = QLineEdit(), secret("empty for an open network"), QLineEdit("US")
        self.country.setMaxLength(2)
        self.country.setFixedWidth(60)
        form.addRow("Wi-Fi name", self.wifi_name)
        form.addRow("Wi-Fi password", self.wifi_password)
        form.addRow("Country", self.country)
        for line in (self.wifi_name, self.wifi_password, self.country):
            self.links["wifi"].toggled.connect(line.setEnabled)
        form.addRow(note("USB-C and a cable straight into the PC do not give the Pi internet by themselves, and its first start needs it. "
                         "Use Wi-Fi or your router at least that once."))
        self.pair = QCheckBox("Pair it with JazAI on this PC now (turns on JazAI's companion link for your network)")
        self.pair.setChecked(True)
        form.addRow(self.pair)
        self.layout_.addWidget(group)

        group, form = box("Signing in to the Pi")
        self.user, self.password = QLineEdit(), secret("at least 8 characters")
        self.user.setPlaceholderText("for example pi")
        form.addRow("Login name", self.user)
        form.addRow("Login password", self.password)
        self.layout_.addWidget(group)

        group, form = box("What to write")
        self.source = QComboBox()
        self.source.addItem("Download " + image.OS_NAME, "")
        pick = QPushButton("Use a file...")
        pick.clicked.connect(self._pick_image)
        row = QHBoxLayout()
        row.addWidget(self.source, 1)
        row.addWidget(pick)
        form.addRow("System", row)
        self.target = QComboBox()
        again = QPushButton("Look again")
        again.clicked.connect(self.look)
        row = QHBoxLayout()
        row.addWidget(self.target, 1)
        row.addWidget(again)
        form.addRow("Write to", row)
        self.target_note = note("")
        form.addRow(self.target_note)
        self.layout_.addWidget(group)
        self.target.currentIndexChanged.connect(self._target_chosen)
        self.found = []
        self._show_disks([])

    def _choices(self, form, table):
        ticks = {}
        for key, (name, what, ready) in table.items():
            tick = QCheckBox("%s: %s%s" % (name, what, "" if ready else " Not ready yet."))
            tick.setEnabled(ready)
            form.addRow(tick)
            ticks[key] = tick
        return ticks

    def _purpose_chosen(self):
        wanted = purpose.PURPOSES.get(self.purpose.currentData())
        if wanted:
            for key, tick in self.uses.items():
                tick.blockSignals(True)
                tick.setChecked(key in wanted[1])
                tick.blockSignals(False)

    def _use_changed(self):
        self.purpose.blockSignals(True)
        self.purpose.setCurrentIndex(self.purpose.findData(purpose.purpose_of([k for k, t in self.uses.items() if t.isChecked()])))
        self.purpose.blockSignals(False)

    def _pick_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "A Raspberry Pi OS Lite (64-bit) image", "", "Images (*.img *.img.xz)")
        if path:
            self.source.addItem(Path(path).name, path)
            self.source.setCurrentIndex(self.source.count() - 1)

    def look(self):
        try:
            self._show_disks(disks.find())
        except Exception as error:
            self._show_disks([])
            self.status.setText("Could not look for cards: %s" % error)

    def _show_disks(self, found):
        self.found = found
        self.target.clear()
        for disk in found:
            self.target.addItem(disk.label(), disk)
        self.target.addItem("An image file (.img) to write later", None)
        self._target_chosen()

    def _target_chosen(self):
        disk = self.target.currentData()
        self.target_note.setText("Everything on this card will be erased." if disk else
                                 "No card was found. Put one in and press Look again, or save an image file." if not self.found else
                                 "The file holds your Wi-Fi key and pairing. Do not share it.")
        if hasattr(self, "go"):
            self.go.setText("Write the card" if disk else "Save the image")

    def values(self):
        return card.Raz(name=self.name.text().strip(), hostname=card.hostname_from(self.name.text()), user=self.user.text().strip(),
                        password=self.password.text(), uses=[k for k, t in self.uses.items() if t.isChecked()],
                        links=[k for k, t in self.links.items() if t.isChecked()], wifi_name=self.wifi_name.text(),
                        wifi_password=self.wifi_password.text(), country=self.country.text().strip().upper(),
                        timezone=card.this_timezone(), pair=self.pair.isChecked())

    def start(self):
        raz = self.values()
        wrong = card.problems(raz)
        if wrong:
            self.status.setText("\n".join(wrong))
            self.ensureWidgetVisible(self.status)
            return
        disk, save_to = self.target.currentData(), None
        if disk:
            big = "\n\nThis is large for a Pi card. Make sure it is not a backup drive." if disk.size > disks.BIG else ""
            if not self.confirm("Erase this card?", "Everything on this card will be erased:\n\n%s%s" % (disk.label(), big), "Erase and write"):
                return
        else:
            path, _ = QFileDialog.getSaveFileName(self, "Save the Raz image", raz.hostname + ".img", "Images (*.img)")
            if not path:
                return
            save_to = Path(path)
        source, folder = self.source.currentData(), self.folder
        token, web_key = card.new_key() if raz.pair else "", card.new_key(12)

        def job(progress, stopped):
            folder.mkdir(parents=True, exist_ok=True)
            system = Path(source) if source else image.download(folder, progress, stopped)
            made = save_to or folder / "raz-card.img"
            if source and made.resolve() == system.resolve():
                raise ValueError("Save the image under another name than the one it is made from.")
            try:
                image.make(system, made, card.files(raz, token, web_key), progress, stopped)
                if disk:
                    disks.write(made, disk, progress, stopped)
            finally:
                if not save_to:
                    made.unlink(missing_ok=True)         # it holds the Wi-Fi key
            return pairing.add(raz.name, token) if raz.pair else False

        def finished(restart):
            lines = ["Done. " + ("Put the card in the Pi and switch it on." if disk else "Saved as %s." % save_to),
                     "The first start downloads a lot and can take a good while. Leave the Pi on until the web page opens.",
                     "Web page: http://%s.local:3930    Access key: %s" % (raz.hostname, web_key),
                     "Keep that key; on the Pi, jazai-raz key shows it again."]
            if restart:
                lines.append("JazAI's companion link was off. If JazAI is open now, close it and open it again.")
            return "\n".join(lines)

        self.run(job, finished)


class BoardPage(Page):
    go_text = "Set up the board"

    def build(self):
        group, form = box("This board")
        self.purpose = QComboBox()
        for key, (name, what, *_rest) in boards.PURPOSES.items():
            self.purpose.addItem("%s: %s" % (name, what), key)
        self.purpose.addItem("My own mix", "custom")
        self.screen, self.idle, self.saver = QComboBox(), QComboBox(), QComboBox()
        for combo, names in ((self.screen, boards.SCREENS), (self.idle, boards.IDLES), (self.saver, boards.SAVERS)):
            for name in names:
                combo.addItem(name.capitalize(), name)
            combo.activated.connect(lambda _i: self.purpose.setCurrentIndex(self.purpose.findData("custom")))
        form.addRow("Purpose", self.purpose)
        form.addRow("Home screen", self.screen)
        form.addRow("When idle", self.idle)
        form.addRow("Battery saver", self.saver)
        self.purpose.currentIndexChanged.connect(self._purpose_chosen)
        self._purpose_chosen()
        self.layout_.addWidget(group)

        group, form = box("How it connects")
        self.wifi_name, self.wifi_password, self.host = QLineEdit(), secret("empty for an open network"), QLineEdit()
        self.host.setPlaceholderText("empty: it finds JazAI by itself")
        form.addRow("Wi-Fi name (2.4 GHz)", self.wifi_name)
        form.addRow("Wi-Fi password", self.wifi_password)
        form.addRow("PC or Raz address", self.host)
        form.addRow(note("With a PC and a Raz on the same network, give the address of the one this board belongs to. "
                         "The board then shows a 6-digit code to type into JazAI, or on the Raz web page."))
        self.layout_.addWidget(group)

        group, form = box("What to write")
        self.port = QComboBox()
        again = QPushButton("Look again")
        again.clicked.connect(self.look)
        row = QHBoxLayout()
        row.addWidget(self.port, 1)
        row.addWidget(again)
        form.addRow("Board", row)
        self.write_firmware = QCheckBox("Write JazAI's firmware (untick to change only the choices above)")
        self.write_firmware.setChecked(True)
        self.firmware = QLineEdit()
        self.firmware.setPlaceholderText("JazAI_Companion.merged.bin from a JazAI release")
        pick = QPushButton("Choose...")
        pick.clicked.connect(self._pick_firmware)
        row = QHBoxLayout()
        row.addWidget(self.firmware, 1)
        row.addWidget(pick)
        form.addRow(self.write_firmware)
        form.addRow("Firmware", row)
        self.write_firmware.toggled.connect(self.firmware.setEnabled)
        form.addRow(note("For the Waveshare ESP32-S3-Touch-AMOLED-1.75C and the 2.06 watch."))
        self.layout_.addWidget(group)

    def _purpose_chosen(self):
        chosen = boards.PURPOSES.get(self.purpose.currentData())
        if chosen:
            for combo, value in zip((self.screen, self.idle, self.saver), chosen[2:]):
                combo.setCurrentIndex(combo.findData(value))

    def _pick_firmware(self):
        path, _ = QFileDialog.getOpenFileName(self, "JazAI's board firmware", "", "Firmware (*.bin)")
        if path:
            self.firmware.setText(path)

    def look(self):
        self.port.clear()
        try:
            for port, text in boards.ports():
                self.port.addItem(text, port)
        except Exception as error:
            self.status.setText("Could not look for boards: %s" % error)

    def values(self):
        return boards.Board(self.screen.currentData(), self.idle.currentData(), self.saver.currentData(), self.wifi_name.text(),
                            self.wifi_password.text(), self.host.text().strip() or "auto")

    def start(self):
        board, port = self.values(), self.port.currentData()
        firmware = self.firmware.text().strip() if self.write_firmware.isChecked() else ""
        wrong = boards.problems(board)
        if not port:
            wrong.append("Plug the board in with a USB-C data cable and press Look again.")
        if self.write_firmware.isChecked():
            said = boards.check_firmware(firmware) if firmware else "Choose the firmware file."
            wrong += [said] if said else []
        if wrong:
            self.status.setText("\n".join(wrong))
            self.ensureWidgetVisible(self.status)
            return
        if firmware and not self.confirm("Write this board?", "JazAI's firmware replaces what is on the board at %s." % self.port.currentText(), "Write it"):
            return

        def job(progress, stopped):
            if firmware:
                boards.flash(port, firmware, progress)
            return boards.send(port, board, progress)

        self.run(job, lambda name: "Done (%s). The board restarts and joins your Wi-Fi, then shows a 6-digit code to pair it." % name)
        self.stop.setEnabled(False)                     # half a firmware would leave a board that does not start


class Window(QMainWindow):
    def __init__(self, folder):
        super().__init__()
        self.setWindowTitle("JazAI Imager %s" % VERSION)
        self.setStyleSheet(STYLE)
        self.resize(820, 900)
        self.tabs = QTabWidget()
        self.raz, self.board = RazPage(folder), BoardPage(folder)
        self.tabs.addTab(self.raz, "Raz card")
        self.tabs.addTab(self.board, "Companion board")
        self.setCentralWidget(self.tabs)

    def closeEvent(self, event):
        for page in (self.raz, self.board):
            if page.work is not None and page.work.isRunning():
                page.status.setText("Still working. Press Stop first, or wait until it is done.")
                event.ignore()
                return
        event.accept()
