"""The Browser page: web pages and .zim articles as plain text, and the row that downloads a catalog archive.

It shows text only: no scripts, pictures or clickable links, and nothing on a page is given to the AI model or obeyed.
Web pages go through the same guarded reader as "look up ..." (off until you switch it on, one approval per website).
"""
from __future__ import annotations

import re

from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QTextEdit, QVBoxLayout, QWidget)

from app.core import web_research, zim_library
from app.ui import web_research_panel

ADDRESS = re.compile(r"(?:https?://\S+|[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?:/\S*)?)", re.I)


class DownloadRow(QWidget):
    """Catalog results that can be downloaded. Hidden until a search finds one."""

    def __init__(self, download, stop):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.choice = QComboBox()
        self.button = QPushButton("Download...")
        self.button.clicked.connect(lambda: download(self.choice.currentData()) if self.choice.currentData() else None)
        self.cancel = QPushButton("Cancel download")
        self.cancel.clicked.connect(stop)
        row.addWidget(self.choice, 1)
        row.addWidget(self.button)
        row.addWidget(self.cancel)
        self.cancel.hide()
        self.hide()

    def show_items(self, items):
        if not self.cancel.isHidden():
            return                                  # keep the row as it is while a download runs
        self.choice.clear()
        for item in items:
            self.choice.addItem("%s - %s (%s)" % (item["title"], item["name"], zim_library.size_text(item["size"])), item)
        self.setVisible(bool(items))

    def select(self, item):
        for row in range(self.choice.count()):
            if self.choice.itemData(row)["name"] == item["name"]:
                self.choice.setCurrentIndex(row)

    def running(self, on):
        self.button.setEnabled(not on)
        self.cancel.setVisible(on)
        if on:
            self.show()


class BrowserPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.web_page = None          # the last web page read, for Save to Library
        self.article = None           # (title, text, source) of the last .zim article
        layout = QVBoxLayout(self)
        title = QLabel("Browser")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")
        note = QLabel("Type a web address to read that page, or a few words to search your .zim files. Pages are shown "
                      "as plain text. Web addresses need Internet lookups switched on in Settings.")
        note.setWordWrap(True)
        row = QHBoxLayout()
        self.address = QLineEdit()
        self.address.setPlaceholderText("example.com/page, or words to search for")
        self.address.returnPressed.connect(self.go)
        go = QPushButton("Go")
        go.clicked.connect(self.go)
        self.save = QPushButton("Save to Library")
        self.save.setEnabled(False)
        self.save.clicked.connect(self.save_page)
        row.addWidget(self.address, 1)
        row.addWidget(go)
        row.addWidget(self.save)
        self.results = QListWidget()
        self.results.setMaximumHeight(130)
        self.results.itemClicked.connect(self.open_result)
        self.results.hide()
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        for widget in (title, note):
            layout.addWidget(widget)
        layout.addLayout(row)
        layout.addWidget(self.results)
        layout.addWidget(self.text, 1)
        layout.addWidget(self.status)

    def go(self):
        entered = self.address.text().strip()
        if not entered:
            return
        if ADDRESS.fullmatch(entered):
            self.open_web(entered if re.match(r"(?i)https?://", entered) else "https://" + entered)
        else:
            self.search_files(entered)

    # ---- web pages ----
    def open_web(self, url, tries=0):
        window = self.window_
        fetcher = window.web_fetcher()
        if not fetcher.enabled:
            self.status.setText("Internet lookups are off. You can turn them on in Settings, under Internet lookups.")
            return
        if fetcher.stopped:
            self.status.setText("Internet lookups are stopped. You can allow them again in Settings.")
            return
        try:
            host = web_research.check_url(url).host
        except web_research.WebError as error:
            self.status.setText(str(error))
            return
        if not self.approve(fetcher, host, url):
            return
        self.status.setText("Reading %s..." % host)

        def work(_progress):
            try:
                return fetcher.fetch_page(url)
            except web_research.WebError as error:
                return error

        def done(result):
            # A page that moved to another website: ask about that one too, then read again.
            if isinstance(result, web_research.NeedsApproval) and tries < web_research.MAX_REDIRECTS:
                if self.approve(fetcher, result.host, url):
                    self.open_web(url, tries + 1)
                return
            if isinstance(result, Exception):
                self.status.setText(str(result))
                return
            self.web_page, self.article = result, None
            self.show_page(result.title, result.text, result.url,
                           "Read %s. Not checked by JazAI, so treat it as unverified." % result.fetched)

        window.run_voice_task(work, done, lambda _error: self.status.setText("I could not read that page."))

    def approve(self, fetcher, host, url) -> bool:
        approved = fetcher.settings.get("approved_hosts", [])
        if host in web_research.BUILTIN_HOSTS or host in approved:
            return True
        if len(approved) >= web_research.MAX_APPROVED:
            self.status.setText("The list of approved websites is full. Forget some in Settings first.")
            return False
        if not web_research_panel.ask_site_approval(self.window_, host, url):
            self.status.setText("Not opened.")
            return False
        fetcher.settings.setdefault("approved_hosts", []).append(host)
        web_research.save_settings(fetcher.settings)
        return True

    # ---- .zim files ----
    def search_files(self, words):
        library = getattr(self.window_, "knowledge_library", None)
        files = zim_library.archives(library)
        if not files:
            self.status.setText("You have no .zim files yet. Get one on the Knowledge Library page.")
            return
        self.status.setText("Searching %d .zim file(s)..." % len(files))

        def work(_progress):
            try:
                return zim_library.search(words, files, 10)
            except zim_library.ZimError as error:
                return error

        def done(hits):
            if isinstance(hits, Exception):
                self.status.setText(str(hits))
                return
            self.results.clear()
            for hit in hits:
                item = QListWidgetItem("%s  (%s)" % (hit["title"], hit["archive"].replace("\\", "/").rsplit("/", 1)[-1]))
                item.setData(256, hit)
                self.results.addItem(item)
            self.results.setVisible(bool(hits))
            self.status.setText("%d result(s). Click one to read it." % len(hits) if hits else "Nothing found.")

        self.window_.run_voice_task(work, done, lambda _error: self.status.setText("The search failed."))

    def open_result(self, item):
        hit = item.data(256)

        def work(_progress):
            try:
                return zim_library.read(hit["archive"], hit["path"])
            except zim_library.ZimError as error:
                return error

        def done(page):
            if isinstance(page, Exception):
                self.status.setText(str(page))
                return
            name = hit["archive"].replace("\\", "/").rsplit("/", 1)[-1]
            self.show_text(page["title"], page["text"], name)

        self.window_.run_voice_task(work, done, lambda _error: self.status.setText("That article could not be read."))

    # ---- showing and keeping ----
    def show_text(self, title, text, source):
        """An article from a .zim file or the library."""
        self.web_page, self.article = None, (title, text, source)
        self.show_page(title, text, source, "From %s. Not checked by JazAI, so treat it as unverified." % source)

    def show_page(self, title, text, source, status):
        self.text.setPlainText("%s\n%s\n\n%s" % (title, source, text))
        self.status.setText(status)
        self.save.setEnabled(True)

    def save_page(self):
        window = self.window_
        if not window.engine.observation_enabled:
            self.status.setText("Observation Lock is on, so nothing was saved.")
            return
        library = window.knowledge_library
        try:
            if self.web_page is not None:
                saved = web_research.store_page(library, self.web_page, observation_lock=False)
            else:
                title, text, source = self.article
                number = library._source_for("kiwix-article", source, source,
                                             "See archive metadata; source-specific license applies",
                                             "Retain the archive's original attribution and license notices.")
                saved = library.add_document(number, title, title, text)
        except Exception:
            saved = False
        self.status.setText("Saved to your Knowledge Library, marked unverified." if saved else "That could not be saved.")
        window.refresh_knowledge_status()
