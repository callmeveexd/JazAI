"""The Settings page: five tabs across the top. Each tab is built from the window's own control methods."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton,
                               QScrollArea, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from app.core import commands, examples, safe_files, zim_library, updater
from app.core import platform_support as plat

TABS = ("Voice / Persona", "Internet Access", "Wiki", "Folder Access", "About")

STYLE = """
QTabWidget::pane { border: none; border-top: 1px solid #394252; }
QTabBar::tab { background: transparent; color: #aab2c0; padding: 10px 18px; border-bottom: 3px solid transparent; }
QTabBar::tab:selected { color: #ffffff; border-bottom: 3px solid #4a90c8; }
QTabBar::tab:hover { color: #ffffff; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #8a94a6; border-radius: 3px; background: #202530; }
QCheckBox::indicator:checked { background: #4a90c8; border-color: #4a90c8; }
"""


def _heading(layout, text, note=""):
    heading = QLabel(text)
    heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
    layout.addWidget(heading)
    if note:
        label = QLabel(note)
        label.setWordWrap(True)
        layout.addWidget(label)


def _button(layout, text, action):
    button = QPushButton(text)
    button.clicked.connect(lambda _checked=False: action())
    layout.addWidget(button)
    return button


def _open(window, folder):
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        plat.open_folder(str(folder))
    except OSError as error:
        QMessageBox.warning(window, "Could not open the folder", str(error))


# ------------------------------------------------------------ wiki
def archive_list() -> str:
    lines = []
    for found in zim_library.archives():
        try:
            lines.append("%s (%s)" % (Path(found).name, zim_library.size_text(Path(found).stat().st_size)))
        except OSError:
            continue
    return "\n".join(lines) or 'None yet. In the chat, type it like for example "find zim for first aid"'


def _wiki(window, layout):
    _heading(layout, "Kiwix and Wikipedia",
             "What JazAI may do when you ask. A download always shows the name and size and waits for your yes.")
    current = zim_library.load_permissions()
    for key, text in (("search", "Search the Kiwix catalog"), ("download", "Download .zim archives after I say yes"),
                      ("save", "Save Wikipedia articles to the Knowledge Library")):
        box = QCheckBox(text)
        box.setChecked(current[key])

        def changed(on, key=key, box=box):
            try:
                zim_library.save_permission(key, on)
            except OSError as error:
                QMessageBox.warning(window, "Not saved", str(error))
                box.blockSignals(True)
                box.setChecked(not on)
                box.blockSignals(False)

        box.toggled.connect(changed)
        layout.addWidget(box)
    _heading(layout, "Downloaded archives")
    window.wiki_files = QLabel(archive_list())
    window.wiki_files.setWordWrap(True)
    layout.addWidget(window.wiki_files)
    _button(layout, "Open the archive folder", lambda: _open(window, zim_library.FOLDER))


# ------------------------------------------------------------ folders
def change_folders(change) -> None:
    """change(folders) edits {name: path} from commands.json. A file that cannot be read is never overwritten."""
    path = commands.ensure_targets_file()
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("commands.json is not a list of names. Fix it with the edit button first.")
    if not isinstance(data.get("folders"), dict):
        data["folders"] = dict(commands.load_targets()["folders"])
    change(data["folders"])
    safe_files.save_text(path, json.dumps(data, indent=4))


def _forget(name):
    """A removed or re-used name must ask again before it opens."""
    approved = commands.load_approved()
    if "folder:" + name in approved:
        commands.save_approved(approved - {"folder:" + name})


def add_folder(folder: str) -> str:
    taken = commands.load_targets()["folders"]
    base = commands._norm(Path(folder).name) or "folder"          # the name exactly as "open ..." will know it
    name, number = base, 2
    while name in taken:
        name, number = "%s %d" % (base, number), number + 1
    _forget(name)
    change_folders(lambda folders: folders.update({name: str(Path(folder))}))
    return name


def remove_folder(name: str) -> None:
    def drop(folders):
        for key in [k for k in folders if commands._norm(k) == name]:
            del folders[key]

    change_folders(drop)
    _forget(name)


def _folders(window, layout):
    _heading(layout, "JazAI's own folder", "Settings, memory and the Knowledge Library are kept here.\n%s" % plat.local_dir())
    _button(layout, "Open JazAI's folder", lambda: _open(window, plat.local_dir()))
    _heading(layout, "Folders JazAI can open when you ask",
             "Say \"open\" and the name. It opens the folder for you and does not read it. It asks the first time.")
    listing = window.folder_list = QListWidget()
    listing.setMaximumHeight(160)

    def refresh():
        listing.clear()
        for name, value in commands.load_targets()["folders"].items():
            listing.addItem("%s  -  %s" % (name, os.path.expandvars(value)))

    def apply(work):
        try:
            work()
        except (OSError, ValueError) as error:
            QMessageBox.warning(window, "The list was not changed", str(error))
        refresh()

    def add():
        folder = QFileDialog.getExistingDirectory(window, "Choose a folder JazAI may open")
        if folder:
            apply(lambda: add_folder(folder))

    def remove():
        row = listing.currentRow()
        if row >= 0:
            name = list(commands.load_targets()["folders"])[row]
            apply(lambda: remove_folder(name))

    layout.addWidget(listing)
    _button(layout, "Add a folder...", add)
    _button(layout, "Remove the selected folder", remove)
    refresh()
    _heading(layout, "Obsidian notes", "JazAI reads notes only from the vault you choose here, and never changes them.")
    window.add_obsidian_controls(layout)
    window.add_command_controls(layout)


# ------------------------------------------------------------ about
def changelog_text(root=None) -> str:
    """CHANGELOG.md from its first released version on, for the About tab."""
    try:
        text = ((root or updater.app_root()) / "CHANGELOG.md").read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return "The changelog file could not be read."
    start = re.search(r"^## \[\d", text, re.M)
    return text[start.start():] if start else text


def _changelog(window, layout):
    _heading(layout, "What's new", "You are on JazAI %s. Newest changes are at the top." % updater.current_version())
    window.changelog_view = QTextBrowser()
    window.changelog_view.setOpenLinks(False)
    window.changelog_view.setMarkdown(changelog_text())
    window.changelog_view.setMinimumHeight(320)
    layout.addWidget(window.changelog_view)


def _about(window, layout):
    window.add_update_controls(layout)
    _changelog(window, layout)
    _heading(layout, "Status")
    window.service_labels = [QLabel("Ollama: Checking"), QLabel("Hindsight: Checking")]
    for label in window.service_labels:
        layout.addWidget(label)
    addresses = QLabel("Ollama: localhost:11434\nHindsight (memory): localhost:8888")
    addresses.setStyleSheet("color: #aab2c0;")
    layout.addWidget(addresses)
    window.settings_observation_status = QLabel()
    layout.addWidget(window.settings_observation_status)
    row = QHBoxLayout()
    _button(row, "Check Services", window.check_services)
    row.addStretch()
    layout.addLayout(row)
    window.add_model_controls(layout)


# ------------------------------------------------------------ example bank
def _examples(window, layout):
    _heading(layout, "Your own chat examples",
             "Optional. Pick a text file with lines starting Q: and A: (or a JSON list). A copy stays on this "
             "computer, and a close match may be shown to the model to guide how it answers.")
    status = window.examples_status = QLabel()
    status.setWordWrap(True)

    def refresh():
        status.setText("Imported examples: %d" % examples.imported_count())

    def add():
        path, _filter = QFileDialog.getOpenFileName(window, "Choose your chat examples", "",
                                                    "Text or JSON (*.txt *.json)")
        if not path:
            return
        try:
            examples.import_file(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(window, "Not imported", str(error))
        refresh()

    def remove():
        try:
            examples.remove_imported()
        except OSError as error:
            QMessageBox.warning(window, "Not removed", str(error))
        refresh()

    _button(layout, "Import examples...", add)
    _button(layout, "Remove imported examples", remove)
    layout.addWidget(status)
    refresh()


def build(window) -> QTabWidget:
    tabs = QTabWidget()
    tabs.setStyleSheet(STYLE)
    fill = ((window.add_voice_controls, window.add_persona_controls, window.add_avatar_controls,
             lambda layout: _examples(window, layout)),
            (window.add_web_controls, window.add_companion_controls, window.add_calendar_controls,
             window.add_home_controls),
            (lambda layout: _wiki(window, layout),), (lambda layout: _folders(window, layout),),
            (lambda layout: _about(window, layout),))
    for title, parts in zip(TABS, fill):
        page = QWidget()
        layout = QVBoxLayout(page)
        for part in parts:
            part(layout)
        layout.addStretch()
        for button in page.findChildren(QPushButton):
            button.setMaximumWidth(380)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, title)
    return tabs
