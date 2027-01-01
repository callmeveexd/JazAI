"""Settings > Internet lookups: the on/off switch, a stop button, the sites you approved, and the log of everything fetched.

The panel only edits the settings dictionary shared with the fetcher (app.core.web_research.Fetcher) and shows its log.
It never fetches anything itself.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from app.core import web_research as wr

EXPLAIN = (
    "Off by default. When on, JazAI reads the internet only when you ask, with phrases like \"look up the moon on "
    "wikipedia\" or \"read example.com/page\". It never goes online by itself to answer a normal question.\n\n"
    "It asks once for each website, only opens public web pages, never downloads files, keeps no cookies, and shows "
    "everything it fetched below. What it reads is saved only if you say \"save that to my library\", and then it is "
    "marked unverified."
)
FROM_DEVICE = "This was asked from a companion device."
TURN_ON_TEXT = (
    "Turn on internet lookups?\n\nJazAI will contact the internet only when you ask it to look something up. "
    "The words you ask about (for Wikipedia) or the page address you give are sent to that website, like opening it in a "
    "browser. You can stop everything at any time with the Stop button here."
)


def ask_site_approval(parent, host: str, url: str = "", device: bool = False) -> bool:
    """The first-time question for a website. Call it on the window's own thread, before the lookup starts."""
    question = (
        "JazAI wants to read a page on %s%s.\n\nIt downloads that one page (never runs its scripts or signs in) and only "
        "from the public internet. If you choose Yes, JazAI remembers this website and will read it next time without "
        "asking. You can forget approved websites in Settings." % (host, (" (" + url + ")") if url else ""))
    if device:
        question += "\n\n" + FROM_DEVICE
    answer = QMessageBox.question(parent, "Allow this website?", question, QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
    return answer == QMessageBox.Yes


def format_entry(entry: dict) -> str:
    stamp = str(entry.get("time", ""))[11:19] or "--:--:--"
    outcome = str(entry.get("outcome", ""))
    detail = ""
    if outcome == "ok":
        detail = "  (%s, %d ms)" % (_size(entry.get("bytes", 0)), entry.get("ms", 0))
    elif entry.get("trigger") == "auto":
        detail = "  (started by JazAI)"
    return "%s  %s  %s%s" % (stamp, outcome, entry.get("url", ""), detail)


def _size(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "?"
    return "%d B" % n if n < 1024 else "%.1f KB" % (n / 1024) if n < 1048576 else "%.1f MB" % (n / 1048576)


class WebResearchPanel(QWidget):
    changed = Signal()

    def __init__(self, fetcher, parent=None, save=wr.save_settings, confirm=None):
        super().__init__(parent)
        self.fetcher = fetcher
        self._save = save
        self._save_error = ""
        self._confirm = confirm or (lambda text: QMessageBox.question(
            self, "Internet lookups", text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes)

        heading = QLabel("Internet lookups")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        info = QLabel(EXPLAIN)
        info.setWordWrap(True)

        self.switch = QCheckBox("Let JazAI look things up on the internet when I ask")
        self.switch.setChecked(fetcher.enabled)
        self.switch.clicked.connect(self._switched)

        self.limit = QSpinBox()
        self.limit.setRange(1, 120)
        self.limit.setValue(int(fetcher.settings.get("max_per_hour", wr.DEFAULT_PER_HOUR)))
        self.limit.valueChanged.connect(self._limit_changed)
        limit_row = QHBoxLayout()
        limit_row.addWidget(QLabel("Most lookups per hour:"))
        limit_row.addWidget(self.limit)
        limit_row.addStretch()

        self.stop_button = QPushButton("Stop all internet lookups")
        self.stop_button.clicked.connect(self._stop_clicked)
        self.status = QLabel()

        self.sites = QListWidget()
        self.sites.setMaximumHeight(90)
        self.forget_selected_button = QPushButton("Forget selected website")
        self.forget_selected_button.clicked.connect(self._forget_selected)
        self.forget_all_button = QPushButton("Forget all approved websites")
        self.forget_all_button.clicked.connect(self._forget_all)
        site_buttons = QHBoxLayout()
        site_buttons.addWidget(self.forget_selected_button)
        site_buttons.addWidget(self.forget_all_button)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(160)
        self.log_view.setPlaceholderText("Nothing has been fetched yet.")
        self.log_note = QLabel()
        self.log_note.setWordWrap(True)
        refresh = QPushButton("Refresh the list")
        refresh.clicked.connect(self.refresh)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (heading, info, self.switch):
            layout.addWidget(widget)
        layout.addLayout(limit_row)
        layout.addWidget(self.stop_button)
        layout.addWidget(self.status)
        layout.addWidget(QLabel("Websites you approved (Wikipedia is built in):"))
        layout.addWidget(self.sites)
        layout.addLayout(site_buttons)
        layout.addWidget(QLabel("Everything it fetched:"))
        layout.addWidget(self.log_view)
        layout.addWidget(self.log_note)
        layout.addWidget(refresh)
        self.refresh()

    # -- actions
    def _persist(self):
        try:
            self._save(self.fetcher.settings)
            self._save_error = ""
        except OSError as error:
            self._save_error = "Could not save, so this lasts only until JazAI closes: %s" % error
        self.changed.emit()

    def _switched(self, checked):
        if checked and not self._confirm(TURN_ON_TEXT):
            self.switch.setChecked(False)
            return
        self.fetcher.settings["enabled"] = bool(checked)
        self._persist()
        self.refresh()

    def _limit_changed(self, value):
        self.fetcher.settings["max_per_hour"] = int(value)
        self._persist()
        self.refresh()

    def _stop_clicked(self):
        if self.fetcher.stopped:
            self.fetcher.resume()
        else:
            self.fetcher.stop()
        self.refresh()

    def _forget_selected(self):
        item = self.sites.currentItem()
        if item is None:
            return
        hosts = self.fetcher.settings.get("approved_hosts", [])
        if item.text() in hosts:
            hosts.remove(item.text())
            self._persist()
        self.refresh()

    def _forget_all(self):
        self.fetcher.settings["approved_hosts"] = []
        self._persist()
        self.refresh()

    # -- what it shows
    def refresh(self):
        stopped = self.fetcher.stopped
        self.stop_button.setText("Allow internet lookups again" if stopped else "Stop all internet lookups")
        if stopped:
            self.status.setText("Stopped. Nothing will be fetched until you allow it again.")
        elif self.fetcher.enabled:
            self.status.setText("On. JazAI looks things up only when you ask.")
        else:
            self.status.setText("Off. JazAI will not use the internet.")
        if self._save_error:
            self.status.setText(self.status.text() + "\n" + self._save_error)
        self.sites.clear()
        self.sites.addItems(self.fetcher.settings.get("approved_hosts", []))
        entries = self.fetcher.recent_log(100)
        self.log_view.setPlainText("\n".join(format_entry(e) for e in reversed(entries)))
        if self.fetcher.observation_lock():
            self.log_note.setText("Observation Lock is on, so this list is kept only until JazAI closes.")
        else:
            self.log_note.setText("Older entries are kept in %s." % wr.log_file())
