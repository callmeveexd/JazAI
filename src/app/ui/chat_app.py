
import sys
import re
import subprocess
import time
import os
import json
import shutil
import hashlib
import threading
import uuid
import concurrent.futures
from urllib.parse import quote
from pathlib import Path

import requests

from PySide6.QtCore import QThread, Signal, QTimer
from PySide6.QtGui import QTextDocumentFragment
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QStackedWidget,
    QTextEdit,
    QLineEdit,
)
from PySide6.QtWidgets import QFileDialog, QMessageBox, QInputDialog
from PySide6.QtWidgets import QComboBox

WORKSPACE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKSPACE))

from app.core.engine import JazAIEngine, THINK_TIMEOUT_SECONDS
from app.core.model_settings import load_model
from app.core import local_traffic
from app.core import voice_client
from app.core import commands
from app.core import terms
from app.core import updater
from app.ui import settings_page
from app.ui import terms_dialog
from app.core import persona
from app.core import companion
from app.ui import companion_network_panel
from app.core import reminders
from app.core import teardown
from app.core import guide_lookup, help_tools, skills, subtasks, web_lookup, web_research, zim_library
from app.core import helper_link
from app.core import wiki_practice
from app.core import task_list
from app.core import cannot
from app.core import understand
from app.core import verify_math
from app.core import followup
from app.ui.task_queue import TaskQueue
from app.ui import web_research_panel
from app.ui.browser_page import BrowserPage, DownloadRow
from app.ui import ui_text
from app.core import agenda
from app.core import platform_support as plat
from app.core import home
from app.core import home_actions
from app.core import learned
from app.core import obsidian
from app.core import obsidian_write
from datetime import datetime
from app.ui.brain_view import BrainPage
from app.ui.hud import HudHeader
from app.ui.sprite import SpriteWindow
from app.ui import sprite as sprite_config

APP_DATA_DIR = plat.local_dir()

CONFIG_DIR = APP_DATA_DIR / "config"
DATA_DIR = APP_DATA_DIR / "data"
HINDSIGHT_DATA_DIR = DATA_DIR / "hindsight"

OBSERVATION_FILE = CONFIG_DIR / "observation.json"
MEMORY_FILE = CONFIG_DIR / "memory.json"

OLLAMA_URL = "http://127.0.0.1:11434/api/tags"
HINDSIGHT_URL = "http://127.0.0.1:8888"
HINDSIGHT_HEALTH_URL = HINDSIGHT_URL + "/openapi.json"


def find_ollama():
    discovered = shutil.which("ollama")
    if discovered:
        return discovered

    candidates = plat.ollama_candidates()

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    return None


def find_hindsight():
    discovered = shutil.which("hindsight-api")
    if discovered:
        return discovered

    candidates = plat.hindsight_candidates()

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    return None


def load_or_create_bank_id():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    if MEMORY_FILE.exists():
        try:
            settings = json.loads(
                MEMORY_FILE.read_text(encoding="utf-8")
            )
            bank_id = settings.get("bank_id")

            if (
                isinstance(bank_id, str)
                and re.fullmatch(r"jazai-[0-9a-f]{32}", bank_id)
            ):
                return bank_id

        except (OSError, ValueError, TypeError):
            pass

        raise RuntimeError(
            "The JazAI memory configuration is invalid. "
            "Please preserve memory.json and repair it before continuing."
        )

    bank_id = "jazai-" + uuid.uuid4().hex
    temporary_file = MEMORY_FILE.with_suffix(".tmp")

    temporary_file.write_text(
        json.dumps({"bank_id": bank_id}, indent=4),
        encoding="utf-8"
    )
    temporary_file.replace(MEMORY_FILE)

    return bank_id


def load_observation_setting():
    try:
        with open(OBSERVATION_FILE, "r", encoding="utf-8") as file:
            settings = json.load(file)
            return bool(settings.get("enabled", False))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def save_observation_setting(enabled):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    temporary_file = OBSERVATION_FILE.with_suffix(".tmp")

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump({"enabled": bool(enabled)}, file, indent=4)

    temporary_file.replace(OBSERVATION_FILE)


def online(url):
    try:
        return requests.get(url, timeout=2).ok
    except requests.RequestException:
        return False


STARTED_SERVICES = {}
SERVICES_LOCK = threading.Lock()
CLOSING = threading.Event()          # set when the window closes: nothing new is started after that


def register_service(name, process):
    with SERVICES_LOCK:
        if not CLOSING.is_set():
            STARTED_SERVICES[name] = process
            return
    process.terminate()


def start_service(command, env=None, name=None):
    try:
        if CLOSING.is_set():
            return False
        process = subprocess.Popen(
            command,
            cwd=str(APP_DATA_DIR),          # not inside the app folder: Windows cannot rename a folder in use, so an update would fail
            env=env,
            **plat.service_kwargs()
        )
        if name:
            register_service(name, process)
        return True
    except Exception as error:
        print("Could not start service:", error)
        return False


def stop_embedded_postgres():
    """Stop JazAI's own memory database cleanly (only the one in JazAI's data folder)."""
    try:
        pid_files = list(HINDSIGHT_DATA_DIR.rglob("postmaster.pid"))
        pg_ctl = next((Path.home() / ".pg0").rglob(plat.exe_name("pg_ctl")), None)
        if not pid_files or pg_ctl is None:
            return
        for pid_file in pid_files:
            subprocess.run(
                [str(pg_ctl), "stop", "-D", str(pid_file.parent), "-m", "fast", "-w", "-t", "20"],
                capture_output=True,
                timeout=40,
                creationflags=plat.no_window_flags()
            )
    except Exception as error:
        print("Could not stop the memory database cleanly:", error)


def stop_started_services():
    """Stop Hindsight only if this app started it. A Hindsight that was already
    running when JazAI opened is left alone."""
    stopped_memory = False
    for name in ("voice", "hindsight"):
        with SERVICES_LOCK:
            process = STARTED_SERVICES.pop(name, None)
        if process is None or process.poll() is not None:
            continue
        try:
            plat.terminate_tree(process, 20)
        except Exception as error:
            print("Could not stop", name + ":", error)
        if name == "hindsight":
            stopped_memory = True
    if stopped_memory:
        stop_embedded_postgres()


def wait_until_online(url, seconds, process=None):
    """Ask once a second. Gives up early when JazAI is closing or the program it waits for has ended."""
    for _ in range(seconds):
        if CLOSING.is_set() or online(url):
            return
        if process is not None and process.poll() is not None:
            return
        CLOSING.wait(1)


def start_required_services():
    """Can take minutes (a slow disk, a first start), so the window runs it on another thread."""
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    HINDSIGHT_DATA_DIR.mkdir(parents=True, exist_ok=True)

    if not online(OLLAMA_URL):
        ollama_exe = find_ollama()

        if not ollama_exe:
            print("Ollama executable was not found.")
        else:
            start_service([ollama_exe, "serve"], local_traffic.for_ollama())

    wait_until_online(OLLAMA_URL, 30)

    if not online(HINDSIGHT_HEALTH_URL):
        hindsight_exe = find_hindsight()

        if not hindsight_exe:
            print("Hindsight API executable was not found.")
        else:
            env = os.environ.copy()
            env["HINDSIGHT_API_LLM_PROVIDER"] = "ollama"
            env["HINDSIGHT_API_LLM_BASE_URL"] = "http://127.0.0.1:11434/v1"
            env["HINDSIGHT_API_LLM_MODEL"] = load_model()
            env["HINDSIGHT_API_LLM_MAX_CONCURRENT"] = "1"
            env["HINDSIGHT_API_ENABLE_OBSERVATIONS"] = "false"
            env["HINDSIGHT_API_DATABASE_URL"] = (
                "pg0?data_dir=" + quote(
                    str(HINDSIGHT_DATA_DIR),
                    safe=""
                )
            )

            start_service([
                hindsight_exe,
                "--host", "127.0.0.1",
                "--port", "8888",
                "--log-level", "info"
            ], env, name="hindsight")

    wait_until_online(HINDSIGHT_HEALTH_URL, 90, STARTED_SERVICES.get("hindsight"))


def thinking_line(through=False):
    return "<i>%s</i>" % ui_text.markup(
        "JazAI is thinking it through. This can take a few minutes..." if through else "JazAI is thinking...")


class ChatWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, engine, message, ready=None):
        super().__init__()
        self.engine = engine
        self.message = message
        self.ready = ready          # an event: Ollama and the memory service have been started

    def run(self):
        try:
            if self.ready is not None:
                self.ready.wait(600)
            if CLOSING.is_set():
                raise RuntimeError("JazAI is closing.")
            self.engine.respond(self.message, self.completed.emit)
        except Exception as error:
            self.failed.emit(str(error))


class FunctionWorker(QThread):
    progress = Signal(str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, function):
        super().__init__()
        self.function = function

    def run(self):
        try:
            self.finished_ok.emit(self.function(self.progress.emit))
        except Exception as error:
            self.failed.emit(str(error))


MAX_LISTED = 8             # Kiwix results numbered in the chat
WIKI_OFF = "Kiwix %s are switched off. You can allow them in Settings > Wiki."


def from_device(window):
    """The line an approval box ends with when a companion device sent the request."""
    if getattr(window, "companion_asking", None) is None:
        return ""
    return "\n\n" + ui_text.t(web_research_panel.FROM_DEVICE)


def saving_allowed(window):
    """False under Observation Lock, and whenever that cannot be told."""
    return bool(getattr(getattr(window, "engine", None), "observation_enabled", False))


def save_obsidian_settings(window, settings):
    try:
        obsidian.save_settings(settings)
        return True
    except OSError as error:
        QMessageBox.warning(window, "Obsidian", "The vault settings could not be saved: %s" % error)
        return False


class JazAIWindow(QMainWindow):
    companion_request = Signal(str, object)
    task_result = Signal(object, object)        # (what to call, its argument): from a task's thread to the window's
    task_over = Signal(object)
    closed = Signal()
    memory_not_saved = Signal()                 # from the thread that was saving

    def __init__(self, start_services=None):
        super().__init__()
        CLOSING.clear()
        self.closing = False
        self.saving = []                # earlier messages that are answered and still being saved to memory
        self.start_services = start_services
        self.services_ready = threading.Event()
        self.task_result.connect(self.task_callback)
        self.task_over.connect(self.task_forget)
        self.companion_waiting = set()      # questions from a companion device that have no answer yet
        self.companion_asking = None
        self.announced_reminders = set()

        self.engine = JazAIEngine(model=load_model(), bank_id=load_or_create_bank_id())
        self.worker = None
        self.silent_next_reply = False
        self.last_command_reply = ""
        self.companion_server = None
        self.companion_desk = companion.PairingDesk()
        self.companion_processes = []
        self.companion_request.connect(self.companion_ask)

        self.observation_enabled = load_observation_setting()
        self.engine.observation_enabled = self.observation_enabled
        self.memory_not_saved.connect(self.show_not_saved)
        self.engine.not_saved = self.memory_not_saved.emit

        self.setWindowTitle("JazAI")
        self.resize(1200, 780)
        self.setMinimumSize(850, 600)

        self.setStyleSheet("""
            QMainWindow, QWidget {
                background: #151820;
                color: #e8eaf0;
                font-family: Segoe UI;
                font-size: 14px;
            }
            QPushButton {
                background: #242a36;
                color: #e8eaf0;
                border: none;
                border-radius: 7px;
                padding: 12px;
                text-align: left;
            }
            QPushButton:hover {
                background: #343e50;
            }
            QPushButton:checked {
                background: #315c82;
            }
            QTextEdit, QLineEdit {
                background: #202530;
                border: 1px solid #394252;
                border-radius: 7px;
                padding: 10px;
                color: white;
            }
        """)

        root = QWidget()
        self.setCentralWidget(root)
        main = QHBoxLayout(root)

        sidebar = QVBoxLayout()

        logo = QLabel("JazAI")
        logo.setStyleSheet(
            "font-size: 28px; font-weight: bold; padding: 12px;"
        )
        sidebar.addWidget(logo)

        self.pages = QStackedWidget()
        self.nav_buttons = []

        for name, index in [
            ("Chat", 0),
            ("Brain", 1),
            ("Settings", 2), ("Knowledge Library", 3), ("Browser", 4)
        ]:
            button = QPushButton(name)
            button.setCheckable(True)
            button.clicked.connect(
                lambda checked=False, i=index: self.change_page(i)
            )
            sidebar.addWidget(button)
            self.nav_buttons.append(button)

        sidebar.addStretch()
        sidebar.addWidget(QLabel("Local AI Assistant"))

        self.create_chat_page()
        self.create_brain_page()
        self.create_settings_page()
        self.create_knowledge_page()
        self.create_browser_page()

        main.addLayout(sidebar, 1)
        main.addWidget(self.pages, 5)

        self.change_page(0)
        self.update_observation_button()
        if self.start_services is None:
            self.services_ready.set()
            self.start_voice_in_background()
        else:
            self.start_services_in_background()
        self.start_companion_if_enabled()
        self.check_for_update()
        failed = updater.take_failed_update()
        if failed:
            self.say("JazAI", "#8fd694", failed)

    def start_services_in_background(self):
        """The window opens at once; Ollama and the memory service follow. A message sent before they are up waits for them."""
        self.chat_display.setPlaceholderText("JazAI is starting its AI and memory services. You can already type a message.")
        self.talk_button.setEnabled(False)

        def start(_progress):
            try:
                self.start_services()
            finally:
                self.services_ready.set()

        self.run_voice_task(start, self.services_started, self.services_started)

    def services_started(self, _result=None):
        self.chat_display.setPlaceholderText("Start a conversation with JazAI.")
        self.check_services()
        self.start_voice_in_background()            # after the memory service, so that they do not slow each other down
        if self.pages.currentIndex() == 1:
            self.brain_page.reload()

    def create_chat_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        self.hud = HudHeader(self.engine.model)
        self.sprite_window = None
        self.hud.sprite_requested.connect(self.toggle_sprite)
        self.hud.state_changed.connect(self.sprite_state)
        self.hud.caption.connect(self.sprite_say)
        QTimer.singleShot(0, self.restore_sprite)
        self.reminder_store = reminders.ReminderStore()
        self.reminder_timer = QTimer(self)
        self.reminder_timer.setInterval(15000)
        self.reminder_timer.timeout.connect(self.check_reminders)
        self.calendar_syncing = False
        self.calendar_timer = QTimer(self)
        self.calendar_timer.timeout.connect(self.calendar_sync_if_due)
        self.calendar_timer.start(10 * 60 * 1000)
        QTimer.singleShot(8000, self.calendar_sync_if_due)
        self.obsidian_syncing = False
        self.obsidian_timer = QTimer(self)
        self.obsidian_timer.timeout.connect(self.obsidian_sync_if_due)
        self.obsidian_timer.start(10 * 60 * 1000)
        QTimer.singleShot(15000, self.obsidian_sync_if_due)
        self.reminder_timer.start()
        QTimer.singleShot(4000, self.check_reminders)

        self.observation_button = QPushButton()
        self.observation_button.setCheckable(True)
        self.observation_button.setChecked(
            self.observation_enabled
        )
        self.observation_button.clicked.connect(
            self.toggle_observation
        )

        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        self.chat_display.setPlaceholderText(
            "Start a conversation with JazAI."
        )

        input_row = QHBoxLayout()

        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText("Type your message...")
        self.chat_input.returnPressed.connect(self.send_message)

        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send_message)

        self.voice_workers = []
        self.voice_ready = False
        self.voice_listening = False
        self.voice_begin_worker = None

        self.talk_button = QPushButton("Hold to talk")
        self.talk_button.pressed.connect(self.begin_listening)
        self.talk_button.released.connect(self.finish_listening)

        self.stop_voice_button = QPushButton("Stop voice")
        self.stop_voice_button.clicked.connect(self.stop_voice)

        input_row.addWidget(self.chat_input, 5)
        input_row.addWidget(self.send_button, 1)
        input_row.addWidget(self.talk_button, 1)
        input_row.addWidget(self.stop_voice_button, 1)

        layout.addWidget(self.hud)
        self.update_release = None
        self.update_banner = QWidget()
        banner_row = QHBoxLayout(self.update_banner)
        banner_row.setContentsMargins(0, 0, 0, 0)
        self.update_banner_label = QLabel("")
        self.update_banner_label.setStyleSheet("background: #3a3320; color: #f0d98a; padding: 10px; border-radius: 7px;")
        self.update_banner_notes = QPushButton("What's new")
        self.update_banner_notes.clicked.connect(self.show_update_notes)
        self.update_banner_button = QPushButton("Update now")
        self.update_banner_button.clicked.connect(self.start_update)
        banner_row.addWidget(self.update_banner_label, 5)
        banner_row.addWidget(self.update_banner_notes, 1)
        banner_row.addWidget(self.update_banner_button, 1)
        self.update_banner.hide()

        layout.addWidget(self.update_banner)
        layout.addWidget(self.observation_button)
        layout.addWidget(self.chat_display)
        layout.addLayout(input_row)

        self.pages.addWidget(page)

    def create_brain_page(self):
        # Memory map drawn by JazAI itself from Hindsight, with the chat laid over it.
        self.brain_page = BrainPage(
            self.engine.bank_id,
            HINDSIGHT_URL,
            self.chat_display.document(),
            self.brain_submit,
            self.run_voice_task,
            retain=self.brain_retain,
        )
        self.pages.addWidget(self.brain_page)
        self.late_refresh_timer = QTimer(self)      # one timer: several answers in a row still give one late refresh
        self.late_refresh_timer.setSingleShot(True)
        self.late_refresh_timer.setInterval(45000)
        self.late_refresh_timer.timeout.connect(self.refresh_brain_late)

    def send_beside_draft(self, text):
        """Send words spoken, or typed somewhere else, without losing what is half typed in the chat box."""
        draft = self.chat_input.text()
        self.chat_input.setText(text)
        self.send_message()
        if not self.chat_input.text():          # sent; words that could not be sent stay in the box instead
            self.chat_input.setText(draft)

    def brain_submit(self, text):
        """False: not sent, so the Brain page keeps what was typed."""
        if self.answering():
            return False
        self.send_beside_draft(text)
        return True

    def brain_retain(self, bank_id, content, context, tags):
        # Only ever writes into the brain JazAI is using (copying memories from another brain).
        if bank_id != self.engine.bank_id:
            raise ValueError("Memories can only be copied into this brain.")
        self.engine.initialize_memory_bank()
        self.engine.memory.retain(bank_id=bank_id, content=content, context=context, tags=tags)

    def refresh_brain_soon(self):
        # The memory service works out a new memory in its own time, so look once soon and once more later.
        if self.pages.currentIndex() == 1:
            QTimer.singleShot(6000, self.brain_page.reload)
            self.late_refresh_timer.start()

    def refresh_brain_late(self):
        if self.pages.currentIndex() == 1:
            self.brain_page.reload()

    def create_knowledge_page(self):
        from app.core.knowledge_library import KnowledgeLibrary
        self.knowledge_library = KnowledgeLibrary()
        page = QWidget()
        layout = QVBoxLayout(page)
        title = QLabel("Knowledge Library")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")
        note = QLabel("Search offline knowledge or Kiwix's online catalog. Catalog search does not download archives.")
        note.setWordWrap(True)
        self.knowledge_query = QLineEdit()
        self.knowledge_query.setPlaceholderText("Search knowledge...")
        self.knowledge_results = QTextEdit()
        self.knowledge_results.setReadOnly(True)
        row = QHBoxLayout()
        local_btn = QPushButton("Search Offline Library")
        local_btn.clicked.connect(self.search_local_knowledge)
        kiwix_btn = QPushButton("Search Kiwix Catalog")
        kiwix_btn.clicked.connect(self.search_kiwix_catalog)
        import_btn = QPushButton("Import Existing ZIM")
        import_btn.clicked.connect(self.import_knowledge_zim)
        row.addWidget(local_btn)
        row.addWidget(kiwix_btn)
        row.addWidget(import_btn)
        self.knowledge_buttons = [local_btn, kiwix_btn, import_btn]
        self.knowledge_status = QLabel()
        layout.addWidget(title)
        layout.addWidget(note)
        zim_library.clean_partial()
        self.zim_downloads = DownloadRow(self.download_zim, self.stop_download)
        layout.addWidget(self.zim_downloads)
        layout.addWidget(self.knowledge_query)
        layout.addLayout(row)
        layout.addWidget(self.knowledge_results)
        layout.addWidget(self.knowledge_status)
        self.pages.addWidget(page)
        self.refresh_knowledge_status()

    def refresh_knowledge_status(self):
        if hasattr(self, "wiki_files"):
            self.wiki_files.setText(settings_page.archive_list())
        if hasattr(self, "knowledge_library"):
            stats = self.knowledge_library.stats()
            self.knowledge_status.setText(
                "Local library: %d documents / %d sources" % (stats["documents"], stats["sources"]))

    def knowledge_busy(self, busy):
        for button in self.knowledge_buttons:
            button.setEnabled(not busy)

    def knowledge_task(self, function, on_done, on_fail):
        """One Knowledge Library job at a time, on another thread: a search or an import can take a while."""
        self.knowledge_busy(True)

        def done(result):
            self.knowledge_busy(False)
            on_done(result)

        def failed(error):
            self.knowledge_busy(False)
            on_fail(error)

        self.run_voice_task(function, done, failed)

    def search_local_knowledge(self):
        query = self.knowledge_query.text()

        def done(rows):
            blocks = []
            for x in rows:
                blocks.append("%s\nSource: %s\nVerification: %s\n%s\nURL: %s" % (
                    x["title"], x["source_title"], x["verification_status"],
                    x["content"][:1000], x["uri"] or "Not supplied"))
            self.knowledge_results.setPlainText("\n\n".join(blocks) or "No matching local documents found.")
            self.refresh_knowledge_status()

        self.knowledge_task(lambda _progress: self.knowledge_library.search(query, 12), done,
                            lambda error: QMessageBox.critical(self, "Knowledge search failed", error))

    def search_kiwix_catalog(self, *_clicked, offer=False, asked=None, several=False):
        query = self.knowledge_query.text().strip()
        if not query:
            QMessageBox.information(self, "Kiwix Catalog", "Enter a search phrase first.")
            return
        if not zim_library.load_permissions()["search"]:
            self.knowledge_results.setPlainText(WIKI_OFF % "catalog searches")
            if offer:
                self.tell_zim(WIKI_OFF % "catalog searches", asked)
            return
        self.knowledge_results.setPlainText("Searching Kiwix catalog...")

        def done(rows):
            items = [item for item in map(zim_library.catalog_item, rows) if item]
            self.zim_downloads.show_items(items)
            self.zim_list = items[:MAX_LISTED]                  # what "download 2" means
            best = zim_library.best_item(items, query)
            if best is not None:
                self.zim_downloads.select(best)
            blocks = []
            for x in rows:
                blocks.append("%s\n%s\nCatalog ID: %s\nLinks: %s" % (
                    x["title"], x["summary"], x["id"], " | ".join(x["links"][:3])))
            self.knowledge_results.setPlainText("\n\n".join(blocks) or "No catalog matches found.")
            if offer:
                # Not from inside this callback: a question box would keep the search buttons greyed out.
                QTimer.singleShot(0, lambda: self.offer_found(best, asked, several))

        def failed(error):
            self.knowledge_results.setPlainText("Kiwix catalog request failed. Check internet access.\n" + error)
            if offer:
                self.tell_zim("I could not reach the Kiwix catalog. Check your internet connection.", asked)

        self.knowledge_task(lambda _progress: self.knowledge_library.search_kiwix_catalog(query), done, failed)

    def import_knowledge_zim(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select ZIM archive", "", "ZIM archives (*.zim)")
        if not path:
            return
        limit, ok = QInputDialog.getInt(self, "Import limit", "Maximum HTML articles:", 1000, 1, 100000, 500)
        if not ok:
            return
        self.knowledge_results.setPlainText("Importing. This can take several minutes; you can keep using JazAI.")

        def done(count):
            self.remember_learned("the .zim archive %s (%d articles)" % (Path(path).name, count))
            self.knowledge_results.setPlainText(
                "Imported %d articles. All imported material remains unverified." % count)
            self.refresh_knowledge_status()

        def failed(error):
            self.knowledge_results.setPlainText("The import did not finish.")
            # The helper belongs in the Python that JazAI itself runs on, which "py" usually is not.
            python = str(Path(sys.executable).with_name(Path(sys.executable).name.replace("pythonw", "python")))
            QMessageBox.critical(self, "ZIM import failed", error +
                '\nIf the optional helper is missing, run this in PowerShell and restart JazAI:\n& "%s" -m pip install -r "%s"'
                % (python, WORKSPACE.parent / "requirements-knowledge-library.txt"))

        self.knowledge_task(lambda _progress: self.knowledge_library.import_zim(path, limit), done, failed)

    def add_obsidian_controls(self, layout):
        from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton
        row = QHBoxLayout()
        choose = QPushButton("Choose Obsidian Vault")
        choose.clicked.connect(self.obsidian_choose_vault)
        resync = QPushButton("Re-sync Vault")
        resync.clicked.connect(lambda: self.obsidian_sync(force=True))
        skip = QPushButton("Skip Folders")
        skip.clicked.connect(self.obsidian_skip_folders)
        forget = QPushButton("Remove Vault Notes")
        forget.clicked.connect(self.obsidian_forget)
        notes = QPushButton("Notes Folder")
        notes.clicked.connect(lambda: self.obsidian_notes_folder())
        for widget in (choose, resync, skip, notes, forget):
            row.addWidget(widget)
        self.obsidian_status = QLabel("")
        self.obsidian_status.setWordWrap(True)
        layout.addLayout(row)
        layout.addWidget(self.obsidian_status)
        self.obsidian_refresh_status()

    def obsidian_refresh_status(self, note=""):
        settings = obsidian.load_settings()
        if settings["vault"]:
            text = "Obsidian vault: %s\nSkipping folders: %s\nRead only: JazAI never changes your notes. Ones you ask it to save are new files in its own folder. Imported notes are unverified." % (
                settings["vault"], ", ".join(settings["exclude"]) or "none")
            if settings["last_sync"]:
                text += "\nLast synced " + datetime.fromtimestamp(settings["last_sync"]).strftime("%Y-%m-%d %H:%M")
        else:
            text = ("No Obsidian vault chosen. JazAI can read your notes into the Knowledge Library "
                    "(read only, marked unverified). See docs/obsidian.md.")
        if note:
            text += "\n" + note
        self.obsidian_status.setText(text)

    def obsidian_choose_vault(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose your Obsidian vault folder")
        if not folder:
            return
        answer = QMessageBox.question(
            self, "Read this vault?",
            "JazAI will read the Markdown notes (.md files) in:\n%s\n\n"
            "It never changes, moves or deletes your notes. Hidden folders and folders named JazAI are skipped. "
            "The notes stay on this computer and are kept as unverified source material." % folder)
        if answer != QMessageBox.StandardButton.Yes:
            return
        settings = obsidian.load_settings()
        switching = bool(settings["vault"]) and settings["vault"] != folder
        settings["vault"] = folder
        settings["seen"] = {}
        settings["last_sync"] = 0
        if save_obsidian_settings(self, settings):
            self.obsidian_sync(force=True, forget_first=switching)

    def obsidian_skip_folders(self):
        settings = obsidian.load_settings()
        text, ok = QInputDialog.getText(
            self, "Skip folders",
            "Folder names inside the vault that JazAI should not read, separated by commas.\n"
            "Use a path such as Work/Taxes for a folder inside another folder.",
            text=", ".join(settings["exclude"]))
        if not ok:
            return
        settings["exclude"] = [part.strip() for part in text.split(",") if part.strip()]
        if save_obsidian_settings(self, settings):
            self.obsidian_sync(force=True)

    def obsidian_forget(self):
        answer = QMessageBox.question(
            self, "Remove vault notes?",
            "This removes the imported copies of your notes from JazAI's Knowledge Library and stops reading the vault. "
            "Your vault and notes are not touched.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed = obsidian.forget_vault(self.knowledge_library)
        settings = obsidian.load_settings()
        settings.update({"vault": "", "seen": {}, "last_sync": 0})
        if not save_obsidian_settings(self, settings):
            return
        self.obsidian_refresh_status("Removed %d imported passages." % removed)
        self.refresh_knowledge_status()

    def obsidian_sync_if_due(self):
        if obsidian.sync_due():
            self.obsidian_sync()

    def obsidian_sync(self, force=False, forget_first=False):
        if getattr(self, "obsidian_syncing", False):
            return
        if not obsidian.load_settings()["vault"]:
            if force:
                QMessageBox.information(self, "Obsidian", "Choose a vault first.")
            return
        self.obsidian_syncing = True
        self.obsidian_refresh_status("Reading notes...")

        def work(progress):
            if forget_first:
                obsidian.forget_vault(self.knowledge_library)
            return obsidian.sync(self.knowledge_library, progress)

        def done(stats):
            self.obsidian_syncing = False
            self.obsidian_refresh_status(obsidian.describe(stats))
            self.refresh_knowledge_status()
            latest = obsidian.load_settings()
            if latest["vault"] and not latest["last_sync"]:     # the vault or skipped folders changed while reading
                self.obsidian_sync()

        def failed(error):
            self.obsidian_syncing = False
            self.obsidian_refresh_status("Could not read the vault: " + str(error))

        self.run_voice_task(work, done, failed)

    def add_model_controls(self, layout):
        from app.core.model_advisor import load_catalog

        heading = QLabel("Model")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        self.model_status = QLabel("Current model: " + self.engine.model)
        self.model_choice = QComboBox()
        catalog, _notes = load_catalog()
        tags = [entry.tag for entry in catalog]
        if self.engine.model not in tags:
            tags.insert(0, self.engine.model)
        self.model_choice.addItems(tags)
        self.model_choice.setCurrentText(self.engine.model)
        self.model_check_button = QPushButton("Check model fit for this computer")
        self.model_check_button.clicked.connect(self.check_model_fit)
        self.model_switch_button = QPushButton("Switch to the selected model")
        self.model_switch_button.clicked.connect(self.switch_model_clicked)
        self.model_report = QTextEdit()
        self.model_report.setReadOnly(True)
        self.model_report.setMaximumHeight(230)
        self.model_report.setPlaceholderText(
            "Click \"Check model fit\" to see what this computer can run."
        )
        self.model_worker = None
        for widget in (heading, self.model_status, self.model_choice,
                       self.model_check_button, self.model_switch_button, self.model_report):
            layout.addWidget(widget)
        self.add_reasoning_control(layout)

    def add_reasoning_control(self, layout):
        from PySide6.QtWidgets import QCheckBox
        from app.core.model_settings import save_reasoning

        self.reasoning_box = QCheckBox("Think harder on puzzles and \"why\" questions (needs a fast computer)")
        self.reasoning_box.setToolTip(
            "For puzzles, word problems, why, compare and plan questions the model reasons before it answers. "
            "This can take a few minutes; after %d minutes it answers without. Not used for spoken replies."
            % (THINK_TIMEOUT_SECONDS // 60))
        self.reasoning_box.setChecked(self.engine.reasoning_enabled)

        def toggled(checked):
            self.engine.reasoning_enabled = checked
            try:
                save_reasoning(checked)
            except OSError as error:
                self.model_status.setText("Could not save, so this lasts only until JazAI closes: %s" % error)

        self.reasoning_box.toggled.connect(toggled)
        layout.addWidget(self.reasoning_box)

    def set_model_busy(self, busy, text=None):
        self.model_check_button.setEnabled(not busy)
        self.model_switch_button.setEnabled(not busy)
        self.model_choice.setEnabled(not busy)
        if text is not None:
            self.model_status.setText(text)

    def check_model_fit(self):
        if self.model_worker is not None and self.model_worker.isRunning():
            return
        from app.core.model_settings import fit_report

        current = self.engine.model
        self.set_model_busy(True, "Checking this computer...")
        self.model_worker = FunctionWorker(lambda progress: fit_report(current))
        self.model_worker.finished_ok.connect(self.show_model_report)
        self.model_worker.failed.connect(self.show_model_error)
        self.model_worker.start()

    def show_model_report(self, result):
        report, recommended = result
        self.model_report.setPlainText(report)
        if recommended:
            index = self.model_choice.findText(recommended)
            if index >= 0:
                self.model_choice.setCurrentIndex(index)
        self.set_model_busy(False, "Current model: " + self.engine.model)

    def show_model_error(self, error):
        self.set_model_busy(False, "Current model: " + self.engine.model)
        QMessageBox.warning(self, "Model", error)

    def switch_model_clicked(self):
        if self.model_worker is not None and self.model_worker.isRunning():
            return
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(
                self, "Model", "Wait for JazAI to finish answering, then try again."
            )
            return
        tag = self.model_choice.currentText().strip()
        if tag == self.engine.model:
            QMessageBox.information(self, "Model", tag + " is already the current model.")
            return

        from app.core.model_advisor import load_catalog
        from app.core.model_settings import switch_model

        catalog, _notes = load_catalog()
        sizes = [entry.download_gb for entry in catalog if entry.tag == tag]
        detail = " (about %.1f GB)" % sizes[0] if sizes else ""
        answer = QMessageBox.question(
            self,
            "Switch model",
            "Switch to " + tag + "?\n\n"
            "JazAI will download it if it is not installed" + detail + " and test it first. "
            "Your current model keeps working until the test succeeds."
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.set_model_busy(True, "Starting...")
        self.model_worker = FunctionWorker(lambda progress: switch_model(tag, progress))
        self.model_worker.progress.connect(self.model_status.setText)
        self.model_worker.finished_ok.connect(self.model_switched)
        self.model_worker.failed.connect(self.model_switch_failed)
        self.model_worker.start()

    def model_switched(self, result):
        self.engine.model = result["model"]
        self.hud.set_model(self.engine.model)
        self.set_model_busy(False, "Current model: " + self.engine.model)
        if result.get("changed"):
            QMessageBox.information(
                self,
                "Model switched",
                "Chat now uses " + result["model"] + ".\n\n"
                "The memory service keeps using the previous model until it restarts. "
                "To apply it there too, close JazAI and open it again. If the memory "
                "service was started outside JazAI, end the hindsight-api program "
                "(Task Manager on Windows, Activity Monitor on macOS, the kill command on Linux) first."
            )

    def model_switch_failed(self, error):
        self.set_model_busy(False, "Current model: " + self.engine.model)
        QMessageBox.warning(
            self,
            "Model not changed",
            "JazAI is still using " + self.engine.model + ".\n\n" + error
        )

    def create_settings_page(self):
        self.pages.addWidget(settings_page.build(self))
        self.update_observation_button()
        self.checking_services = False
        self.check_services()

    def add_avatar_controls(self, layout):
        heading = QLabel("Avatar")
        heading.setStyleSheet("font-size: 16px; font-weight: bold; margin-top: 8px;")
        note = QLabel("Use your own picture, or make a face, instead of the orb.")
        note.setWordWrap(True)
        button = QPushButton("Change avatar...")
        button.clicked.connect(self.open_avatar_settings)
        layout.addWidget(heading)
        layout.addWidget(note)
        layout.addWidget(button)

    def open_avatar_settings(self):
        from app.ui import avatar, avatar_dialog
        if not avatar_dialog.AvatarDialog(self).exec():
            return
        # The header shows it at once; the ring is still one click away.
        self.hud.set_view("orb" if avatar.active() else self.hud.view, remember=avatar.active())
        self.hud.orb.update()
        if self.sprite_window is not None:
            self.sprite_window.update()

    def update_observation_button(self):
        if self.observation_enabled:
            self.observation_button.setText(
                "UNLOCKED - Conversation saving enabled"
            )
            self.observation_button.setStyleSheet(
                "background-color: #245c3b; color: white;"
            )
            status = "Conversation saving: ON"
        else:
            self.observation_button.setText(
                "LOCKED - Conversation saving paused"
            )
            self.observation_button.setStyleSheet(
                "background-color: #713333; color: white;"
            )
            status = "Conversation saving: OFF"

        if hasattr(self, "settings_observation_status"):
            self.settings_observation_status.setText(status)

    def toggle_observation(self, checked):
        self.observation_enabled = bool(checked)
        self.engine.observation_enabled = self.observation_enabled

        try:
            save_observation_setting(self.observation_enabled)
        except OSError as error:
            self.observation_enabled = not self.observation_enabled
            self.engine.observation_enabled = self.observation_enabled
            self.observation_button.setChecked(
                self.observation_enabled
            )
            self.chat_display.append(
                "<b style='color:#ff7777'>"
                + ui_text.markup("Could not save observation setting:") + "</b> "
                + str(error)
            )

        self.update_observation_button()

    # ---- the Browser page: web pages and .zim articles as plain text ----
    def create_browser_page(self):
        self.browser_page = BrowserPage(self)
        self.pages.addWidget(self.browser_page)

    def handle_guide(self, message, request):
        self.say("You", "#79b8ff", message)
        if request.kind == "importer":
            reply = ("The .zim importer is a checkbox: open JazAI Setup, choose Extras and tick .zim file import. "
                     "Then use Import Existing ZIM on the Knowledge Library page.")
        elif request.kind == "which":
            reply = "Which one? Say what it is about, like for example \"grab ifixit english zim\"."
        elif request.kind == "learned":
            library = getattr(self, "knowledge_library", None)
            reply = guide_lookup.learned(library.sources() if library else [], zim_library.archives(library))
        elif request.kind == "pick":
            reply = self.pick_zims(request.query)
        elif request.kind == "catalog":
            reply = "Searching the Kiwix catalog..."
            self.change_page(3)
            self.knowledge_query.setText(request.query)
            asked = getattr(self, "companion_asking", None)
            if asked is not None:
                self.companion_asking = None            # a device is answered when the search is done
            several = bool(re.search(r"\b(?:wikis|zims|zim files|zim archives)\b", message, re.I))
            self.search_kiwix_catalog(offer=True, asked=asked, several=several)
        else:
            reply = "Searching your files..."
            asked = getattr(self, "companion_asking", None)
            if asked is not None:
                self.companion_asking = None            # a device is answered when the search is done
            self.run_voice_task(lambda _progress: guide_lookup.answer(request.query, self.knowledge_library),
                                lambda found: self.guide_done(found, asked),
                                lambda error: self.guide_done(guide_lookup.Found("I could not finish that search."), asked))
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        return True

    def remember_learned(self, what):
        """With conversation saving on, keep a memory of what was added. In the background: memory can be slow."""
        if self.engine.observation_enabled and hasattr(self, "run_voice_task"):
            self.run_voice_task(lambda _progress: self.engine.note_learned(what), lambda _done: None, lambda _error: None)

    def guide_done(self, found, asked=None):
        if found.body:
            self.last_web_page = None           # "save that" must not keep some older web page instead
            self.browser_page.show_text(found.title, found.body, found.source)
        text = found.text
        self.last_command_reply = text
        self.say("JazAI", "#8fd694", text)
        self.hud.say(text.split("\n")[0])
        if asked is None:
            self.speak_reply(" ".join(text.split("\n")[:2]))
        else:
            self.companion_answer(asked, text)          # the device speaks it

    def tell_zim(self, text, asked=None):
        self.say("JazAI", "#8fd694", text)
        if asked is not None:
            self.companion_answer(asked, text)

    def offer_found(self, best, asked=None, several=False):
        """List what the catalog really has, numbered; for one archive also ask to download the closest."""
        listed = getattr(self, "zim_list", [])
        if not listed:
            self.tell_zim("The Kiwix catalog has nothing for that. Try other words.", asked)
            return
        lines = "\n".join("%d. %s (%s) [%s]" % (n, i["title"], zim_library.size_text(i["size"]), i["name"])
                          for n, i in enumerate(listed, 1))
        how = "Download them from JazAI on the PC." if asked is not None else \
            "Say download and the numbers, like for example \"download 1\" or \"download 1-3\"."
        self.last_command_reply = "Kiwix has these:\n" + lines          # what a later task of a list works from
        self.say("JazAI", "#8fd694", "Kiwix has these:\n%s\n%s" % (lines, how))
        if asked is not None:
            self.companion_answer(asked, "I found %d archives. %s" % (len(listed), how))
        elif best is not None and not several:
            self.offer_zim(best)

    def pick_zims(self, text):
        """"download 1-3": numbers from the last Kiwix list, never from anything the AI model wrote."""
        listed = getattr(self, "zim_list", [])
        if not listed:
            return "I have no Kiwix list to pick from yet. Type it like for example \"find zim for survival\"."
        if getattr(self, "companion_asking", None) is not None:
            return "Downloads are started from JazAI on the PC."
        if getattr(self, "zim_stop", None) is not None:
            return "A download is already running. Ask again when it is done."
        numbers = guide_lookup.picked_numbers(text, len(listed))
        if not numbers or any(not 1 <= n <= len(listed) for n in numbers):
            return "The list has numbers 1 to %d." % len(listed)
        items = [listed[n - 1] for n in numbers if not (zim_library.FOLDER / listed[n - 1]["name"]).is_file()]
        if not items:
            return "You already have those."
        QTimer.singleShot(0, lambda: self.download_zim(*items))      # after this reply is on the screen
        return "Answer the box to download %d archive%s." % (len(items), "" if len(items) == 1 else "s")

    def offer_zim(self, item, asked=None):
        """After "grab ... zim": say what was found and, on this PC, ask to download it."""
        if item is None:
            self.tell_zim("I found no close match. Pick one from the list on the Knowledge Library page, or try other words.", asked)
        elif (zim_library.FOLDER / item["name"]).is_file():
            self.tell_zim("You already have %s. Ask me for a guide from it." % item["title"], asked)
        elif getattr(self, "zim_stop", None) is not None:
            self.tell_zim("A download is already running. Ask again when it is done.", asked)
        elif asked is not None:                        # a device cannot answer the question box
            self.tell_zim("I found %s. Download it from JazAI on the PC." % item["title"], asked)
        else:
            self.tell_zim("I found %s (%s). Answer the box to download it." % (
                item["title"], zim_library.size_text(item["size"])))
            self.download_zim(item)

    def download_zim(self, item, *more):
        """Asks first, with every name and size; several archives are then downloaded one after another."""
        if not zim_library.load_permissions()["download"]:
            self.knowledge_status.setText(WIKI_OFF % "downloads")
            self.say("JazAI", "#8fd694", WIKI_OFF % "downloads")
            return
        if getattr(self, "zim_stop", None) is not None:
            self.knowledge_status.setText("A download is already running.")
            return
        if more:
            items = (item,) + more
            total = sum(i["size"] for i in items)
            unknown = " plus some of unknown size" if any(i["size"] <= 0 for i in items) else ""
            title = "Download these %d archives?" % len(items)
            what = "%s\n\nTotal: %s%s. They come" % ("\n".join(
                "%s (%s)" % (i["name"], zim_library.size_text(i["size"])) for i in items),
                zim_library.size_text(total), unknown)
            checked = "are checked against Kiwix's checksums. Each archive keeps its own license."
        else:
            title = "Download this archive?"
            what = "%s\n%s\n\nSize: %s. It comes" % (item["title"], item["name"], zim_library.size_text(item["size"]))
            checked = "is checked against Kiwix's checksum. The archive keeps its own license."
        answer = QMessageBox.question(
            self, title, "%s from download.kiwix.org or one of its mirrors and %s" % (what, checked))
        if answer != QMessageBox.Yes:
            return
        if getattr(self, "zim_stop", None) is not None:         # another box was answered while this one was open
            self.knowledge_status.setText("A download is already running.")
            return
        self.run_download(item, list(more))

    def run_download(self, item, waiting):
        """Only ever reached from download_zim, after you said yes."""
        stop = self.zim_stop = threading.Event()
        self.zim_downloads.running(True)
        library = self.knowledge_library

        def work(progress):
            path = zim_library.download(item, progress, stop.is_set)
            progress("Downloaded. Adding its first articles to the library...")
            try:
                return path, library.import_zim(path), ""
            except Exception as error:
                return path, 0, str(error)

        def done(result):
            path, count, problem = result
            self.remember_learned("the Kiwix archive \"%s\" (%s)" % (item["title"], path.name))
            self.zim_stop = None
            self.zim_downloads.running(False)
            self.knowledge_status.setText(
                "Saved %s. %s" % (path.name, problem if problem else "%d articles added; the whole file can be searched." % count))
            self.say("JazAI", "#8fd694", "I saved %s. %s" % (
                path.name, "It could not be read yet: " + problem if problem else "You can ask me for guides from it now."))
            if waiting and stop.is_set():
                self.say("JazAI", "#8fd694", "Not downloaded: %s" % ", ".join(i["name"] for i in waiting))
            elif waiting and not self.closing:
                self.run_download(waiting[0], waiting[1:])

        def failed(error):
            self.zim_stop = None
            self.zim_downloads.running(False)
            self.knowledge_status.setText(str(error))
            self.say("JazAI", "#8fd694", str(error))
            if waiting:
                self.say("JazAI", "#8fd694", "Not downloaded: %s" % ", ".join(i["name"] for i in waiting))

        def report(text):
            self.knowledge_status.setText(text)
            if text.startswith("Downloaded."):
                self.zim_downloads.cancel.hide()        # nothing left to cancel while it is read

        worker = self.zim_worker = self.run_voice_task(work, done, failed)
        worker.progress.connect(report)

    def stop_download(self):
        if getattr(self, "zim_stop", None) is not None:
            self.zim_stop.set()
            self.knowledge_status.setText("Stopping the download...")

    def change_page(self, index):
        self.pages.setCurrentIndex(index)

        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)

    def send_message(self):
        message = self.chat_input.text().strip()

        if not message:
            return

        if self.answering():
            return

        self.chat_input.clear()

        if self.command_for(None, message)[0]:
            return

        self.engine.allow_wiki_tool = True          # the answer box that may follow is on this computer
        self.engine.reply_will_be_spoken = bool(
            self.voice_ready and voice_client.load_settings()["speak_replies"]
        )

        safe_message = (
            message.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

        self.chat_display.append(
            "<b style='color:#79b8ff'>%s:</b> " % ui_text.markup("You")
            + safe_message
        )

        if not self.services_ready.is_set():
            self.chat_display.append(
                "<i style='color:#aaaaaa'>%s</i>" % ui_text.markup(
                    "JazAI is still starting its AI and memory services. Your message is answered as soon as they are ready.")
            )
        self.chat_display.append(thinking_line(self.engine.should_think(message)))
        self.send_button.setEnabled(False)

        self.set_hud("thinking")
        self.new_chat_worker(message)
        self.worker.completed.connect(self.show_answer)
        self.worker.failed.connect(self.show_error)
        self.worker.start()

    def answering(self):
        """An answer is still to come. A message that is answered and only being saved does not count: a memory
        service that hangs can hold the saving up for minutes, and the next message must not wait for it."""
        return self.worker is not None and self.worker.isRunning() and not self.send_button.isEnabled()

    def new_chat_worker(self, message):
        # A worker that is still saving is kept until it ends: Qt aborts the program if a running thread is destroyed.
        self.saving = [w for w in self.saving + [self.worker] if w is not None and w.isRunning()]
        self.worker = ChatWorker(self.engine, message, self.services_ready)

    def remove_thinking_message(self):
        # Not simply the last line: a reminder, a timer or a finished command can have written below it meanwhile.
        block = self.chat_display.document().lastBlock()
        waiting = [QTextDocumentFragment.fromHtml(thinking_line(through)).toPlainText() for through in (False, True)]
        while block.isValid() and block.text() not in waiting:
            block = block.previous()
        if not block.isValid():
            return
        cursor = self.chat_display.textCursor()
        cursor.setPosition(block.position())
        cursor.movePosition(cursor.MoveOperation.EndOfBlock, cursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        if block.previous().isValid():
            cursor.deletePreviousChar()
        else:
            cursor.deleteChar()

    def show_answer(self, answer):
        self.remove_thinking_message()
        self.last_answer = answer

        safe = (
            answer.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )

        self.chat_display.append(
            "<b style='color:#8fd694'>%s:</b> " % ui_text.markup("JazAI") + safe
        )

        self.send_button.setEnabled(True)
        self.chat_input.setFocus()
        self.set_hud("ready")
        self.hud.say(answer)
        self.speak_reply(answer)
        self.refresh_brain_soon()
        wanted = getattr(self.engine, "wiki_request", None)
        if isinstance(wanted, str) and wanted:
            self.engine.wiki_request = None
            self.knowledge_query.setText(wanted)
            # Not from inside this call: the question box that follows would hold up the rest of it.
            QTimer.singleShot(0, lambda: self.search_kiwix_catalog(offer=True))

    def show_error(self, error):
        self.remove_thinking_message()

        safe_error = (
            error.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

        self.chat_display.append(
            "<b style='color:#ff7777'>%s</b> " % ui_text.markup("Error:")
            + safe_error
        )

        self.send_button.setEnabled(True)
        self.set_hud("ready")
        self.hud.say("Sorry, that failed: " + str(error)[:200])

    def show_not_saved(self):
        self.chat_display.append(
            "<i style='color:#d9a441'>%s</i>" % ui_text.markup(
                "That message was not saved to memory: the memory service did not take it. "
                "If this keeps happening, close JazAI and open it again.")
        )

    # ---- the orb as its own window
    def toggle_sprite(self):
        if self.sprite_window is not None and self.sprite_window.isVisible():
            self.sprite_window.hide_by_user()
        else:
            self.open_sprite()

    def open_sprite(self):
        if self.sprite_window is None:
            self.sprite_window = SpriteWindow()
            self.sprite_window.popped.connect(self.hud.set_popped)
            self.sprite_window.activate_requested.connect(self.bring_to_front)
            self.sprite_window.hidden_by_user.connect(lambda: sprite_config.save_settings(open=False))
            self.sprite_window.quick.submitted.connect(self.quick_submit)
            self.sprite_window.quick.talk_pressed.connect(self.begin_listening)
            self.sprite_window.quick.talk_released.connect(self.finish_listening)
        self.sprite_window.set_state(self.hud.state)
        self.sprite_window.quick.set_voice(self.voice_ready)
        self.sprite_window.show()
        sprite_config.save_settings(open=True)

    def quick_submit(self, text):
        """A message typed or spoken in the orb's quick chat; works while the main window is minimized."""
        if self.answering():
            self.sprite_window.quick.input.setText(text)       # nothing typed is thrown away
            self.sprite_window.quick.set_reply("Still working on your last message...")
            return
        self.send_beside_draft(text)

    def restore_sprite(self):
        if sprite_config.load_settings()["open"]:
            self.open_sprite()

    def sprite_state(self, state):
        if self.sprite_window is not None:
            self.sprite_window.set_state(state)

    def sprite_say(self, text):
        if self.sprite_window is not None:
            self.sprite_window.say(text)

    def bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def set_hud(self, state):
        hud = getattr(self, "hud", None)
        if hud is not None:
            hud.set_state(state)

    # ---- voice: push-to-talk and spoken replies ----
    def run_voice_task(self, function, on_done=None, on_fail=None):
        # The callbacks go through the window's own signals. Connecting them to the worker made it keep itself alive,
        # so every task stayed in memory until JazAI closed.
        over, result = self.task_over, self.task_result
        key = object()

        def run(progress):
            try:
                value = function(progress)
            except Exception as error:
                if on_fail:
                    result.emit(on_fail, str(error))
            else:
                if on_done:
                    result.emit(on_done, value)
            finally:
                over.emit(key)

        worker = FunctionWorker(run)
        worker.key = key
        if self.closing:
            return worker                   # nothing new starts while JazAI closes
        self.voice_workers.append(worker)
        worker.start()
        return worker

    def task_callback(self, function, value):
        if not self.closing:
            function(value)

    def task_forget(self, key):
        for worker in [w for w in self.voice_workers if w.key is key]:
            if worker.wait(2000):           # its work is done; the thread itself ends within a moment
                self.voice_workers.remove(worker)

    def start_voice_in_background(self):
        if not voice_client.installed():
            self.talk_button.setEnabled(False)
            self.talk_button.setText("Voice not set up")
            self.talk_button.setToolTip("Run the voice setup to add speaking and hearing. See docs/voice.md.")
            self.stop_voice_button.setEnabled(False)
            return

        if not voice_client.models_ready():
            self.talk_button.setEnabled(False)
            self.talk_button.setText("Voice files missing")
            self.talk_button.setToolTip("The speech files were not downloaded. Open JazAI Setup from the Start menu and choose Repair.")
            self.stop_voice_button.setEnabled(False)
            return

        self.talk_button.setEnabled(False)
        self.talk_button.setText("Voice loading...")

        def start(_progress):
            ok = voice_client.start_helper(
                lambda process: register_service("voice", process)
            )
            if ok:
                try:  # a helper that was already running may have another voice
                    voice_client.set_voice(voice_client.load_settings()["voice"])
                except voice_client.VoiceError:
                    pass
            return ok

        self.run_voice_task(start, self.voice_started)

    def voice_started(self, ok):
        self.voice_ready = bool(ok)
        preview = getattr(self, "voice_preview_button", None)
        if preview is not None:
            preview.setEnabled(self.voice_ready)
        self.talk_button.setEnabled(self.voice_ready)
        self.talk_button.setText("Hold to talk" if self.voice_ready else "Voice unavailable")
        if self.sprite_window is not None:
            self.sprite_window.quick.set_voice(self.voice_ready)

    def begin_listening(self):
        if not self.voice_ready or self.voice_listening:
            return
        self.voice_listening = True
        self.talk_button.setText("Listening...")
        self.set_hud("listening")
        self.voice_begin_worker = self.run_voice_task(
            lambda _progress: voice_client.start_listening(), None, self.voice_failed
        )

    def finish_listening(self):
        if not self.voice_listening:
            return
        self.voice_listening = False
        self.talk_button.setEnabled(False)
        self.talk_button.setText("Working...")
        self.set_hud("thinking")
        begin = self.voice_begin_worker

        def stop(_progress):
            if begin is not None:       # stopping before the microphone is open would leave it open
                begin.wait(80000)       # longer than opening it can take, with a restart of the helper
            return voice_client.stop_listening()

        self.run_voice_task(stop, self.heard, self.voice_failed)

    def heard(self, text):
        self.talk_button.setEnabled(self.voice_ready)
        self.talk_button.setText("Hold to talk")
        text = (text or "").strip()
        if not text:
            self.set_hud("ready")
            return
        self.send_beside_draft(text)

    def voice_failed(self, error):
        self.voice_listening = False
        self.set_hud("ready")
        self.talk_button.setEnabled(self.voice_ready)
        self.talk_button.setText("Hold to talk" if self.voice_ready else "Voice unavailable")
        safe = error.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.chat_display.append("<i style='color:#aaaaaa'>%s " % ui_text.markup("Voice:") + safe + "</i>")

    def stop_voice(self):
        self.set_hud("ready")
        if self.voice_ready:
            self.run_voice_task(lambda _progress: voice_client.stop_speaking(), None, lambda e: print("Voice:", e))

    def speak_reply(self, answer):
        if self.silent_next_reply:
            self.silent_next_reply = False
            return
        if not self.voice_ready or not voice_client.load_settings()["speak_replies"]:
            return
        self.run_voice_task(lambda _progress: voice_client.speak(answer), None, lambda e: print("Voice:", e))
        self.hud.speaking_for(answer)

    def add_voice_controls(self, layout):
        from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout

        heading = QLabel("Voice")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        self.voice_status = QLabel(
            "Hold the Hold to talk button on the Chat page and speak. Everything stays on this computer."
            if voice_client.installed() and voice_client.models_ready()
            else "The speech files were not downloaded, so JazAI cannot speak or listen yet. "
            "Open JazAI Setup from the Start menu and choose Repair."
            if voice_client.installed()
            else "Voice is not set up yet. Run the voice setup (see docs/voice.md)."
        )
        self.voice_status.setWordWrap(True)
        self.speak_replies_box = QCheckBox("Speak replies out loud")
        self.speak_replies_box.setChecked(voice_client.load_settings()["speak_replies"])
        def speak_replies_toggled(checked):
            try:
                voice_client.save_settings({"speak_replies": checked})
            except OSError as error:
                self.voice_status.setText("Could not save, so nothing was changed: %s" % error)
                self.speak_replies_box.blockSignals(True)
                self.speak_replies_box.setChecked(not checked)
                self.speak_replies_box.blockSignals(False)

        self.speak_replies_box.toggled.connect(speak_replies_toggled)
        layout.addWidget(heading)
        layout.addWidget(self.voice_status)
        layout.addWidget(self.speak_replies_box)
        chooser = QHBoxLayout()
        chooser.addWidget(QLabel("Speaking voice"))
        self.voice_choice = QComboBox()
        for entry in voice_client.VOICES:
            self.voice_choice.addItem(voice_client.voice_label(entry[0]), entry[0])
        self.voice_choice.setCurrentIndex(max(0, self.voice_choice.findData(voice_client.load_settings()["voice"])))
        self.voice_choice.setToolTip("Stock voices that run on this computer. Emma is the default.")
        self.voice_preview_button = QPushButton("Hear it")
        self.voice_preview_button.setEnabled(bool(getattr(self, "voice_ready", False)))
        chooser.addWidget(self.voice_choice, 1)
        chooser.addWidget(self.voice_preview_button)
        layout.addLayout(chooser)

        def voice_chosen(_index=None):
            voice = self.voice_choice.currentData()
            try:
                voice_client.save_settings({"voice": voice})
            except OSError as error:
                self.voice_status.setText("Could not save the voice, so nothing was changed: %s" % error)
                self.voice_choice.blockSignals(True)
                self.voice_choice.setCurrentIndex(max(0, self.voice_choice.findData(voice_client.load_settings()["voice"])))
                self.voice_choice.blockSignals(False)
                return
            if getattr(self, "voice_ready", False):
                self.run_voice_task(lambda _progress: voice_client.set_voice(voice), None, lambda e: print("Voice:", e))

        def voice_preview():
            voice = self.voice_choice.currentData()
            self.run_voice_task(lambda _progress: voice_client.speak("Hi, this is how I sound.", voice), None,
                                lambda e: self.voice_status.setText("Could not play the preview: %s" % e))

        self.voice_choice.currentIndexChanged.connect(voice_chosen)
        self.voice_preview_button.clicked.connect(voice_preview)

    # ---- commands: open things, time, timers, volume, media ----
    def say(self, who, color, text):
        if who == "You" and getattr(self, "listing_tasks", False):
            return                          # the whole list is already on the screen
        if who == "JazAI":
            text = ui_text.t(text)
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        # Indentation and runs of spaces are kept, so that code copied from the chat still runs.
        safe = re.sub(r"(?m)^ +", lambda m: "&nbsp;" * len(m.group(0)), safe.replace("\t", "    "))
        safe = re.sub(r" {2,}", lambda m: "&nbsp;" * (len(m.group(0)) - 1) + " ", safe).replace("\n", "<br>")
        self.chat_display.append("<b style='color:%s'>%s:</b> %s" % (color, ui_text.markup(who), safe))
        if who == "JazAI":
            self.last_answer = text

    def command_for(self, future, message):
        """try_command for a message from this computer (future is None) or from a device. While a permission question is
        on the screen another message can come in, so each one puts back what the one before it was working with.
        Returns (handled, whether the answer is still to come)."""
        before = self.companion_asking, self.silent_next_reply
        listing, self.listing_tasks = getattr(self, "listing_tasks", False), False   # this is not a task of the list
        self.companion_asking, self.silent_next_reply = future, future is not None   # a device speaks its own answer
        try:
            handled = followup.handle(self, message, future is not None)
            return handled, future is not None and self.companion_asking is None
        finally:
            self.companion_asking, self.silent_next_reply = before
            self.listing_tasks = listing

    def obsidian_notes_folder(self):
        text, ok = QInputDialog.getText(
            self, "Notes folder",
            "The one folder in your vault where JazAI saves notes you ask for. It only adds new files there.",
            text=obsidian_write.load_folder())
        if not ok:
            return
        try:
            folder = obsidian_write.save_folder(text)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Notes folder", str(error))
            return
        self.obsidian_refresh_status("Notes you ask JazAI to save go into " + folder + ".")

    def handle_note(self, message, request):
        """"Make a note: ..." or "save that to Obsidian". Asks the first time for each vault and folder."""
        self.say("You", "#79b8ff", message)
        kind, text = request
        text = text if kind == "text" else getattr(self, "last_answer", "")
        vault, folder = obsidian.load_settings()["vault"], obsidian_write.load_folder()
        key = "obsidian:write:%s/%s" % (vault, folder)
        allowed, outcome = True, "ran"
        if vault and text and key not in commands.load_approved():
            answer = QMessageBox.question(
                self, "Allow this action?",
                "JazAI wants to save notes into the folder \"" + folder + "\" of your vault:\n" + vault + "\n\n"
                "It only creates new files there. If you choose Yes, it will not ask again for this folder."
                + from_device(self),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer == QMessageBox.Yes:
                approved = commands.load_approved()
                approved.add(key)
                self.save_approvals(approved)
            else:
                allowed = False
        if not allowed:
            reply, outcome = "Okay, I will not save it.", "declined"
        elif not text:
            reply, outcome = "There is no answer to save yet.", "nothing to save"
        else:
            try:
                path = obsidian_write.save_note(text)
                reply = "Saved to " + folder + "/" + path.name + "."
            except (OSError, ValueError) as error:
                reply = "I could not save the note: " + str(error)
                outcome = "failed: " + str(error)
        commands.log_command("obsidian:write", message, outcome, words=saving_allowed(self))
        keep = getattr(self, "last_answer", "")      # "Saved to..." is not what "save that" means next time
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        self.last_answer = keep
        self.speak_reply(reply)
        return True

    # ---- practice questions from your own wiki articles: only when you ask ----
    def handle_practice(self, message, request):
        self.say("You", "#79b8ff", message)
        kind, count, topic = request
        stop = getattr(self, "practice_stop", None)
        if getattr(self, "companion_asking", None) is not None:
            reply = "Practice is run from JazAI on the PC."
        elif kind == "stop":
            if stop is None:
                reply = "No practice is running."
            else:
                stop.set()
                reply = "Stopping practice. A question already with the model is thrown away."
        elif kind == "clear":
            if stop is not None:
                stop.set()
            try:
                reply = "Removed %d practice results." % wiki_practice.clear()
            except OSError as error:
                reply = "I could not remove the practice results: " + str(error)
        elif kind == "show":
            reply = wiki_practice.show()
        elif stop is not None:
            reply = "Practice is already running. To end it, type \"stop practice\"."
        else:
            reply = ("Practising with up to %d questions from your own articles. Each can take a while, and a chat "
                     "message waits for the one in progress. To end, type \"stop practice\"." % count)
            JazAIWindow.start_practice(self, count, topic)
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        return True

    def start_practice(self, count, topic):
        stop = self.practice_stop = threading.Event()
        library = getattr(self, "knowledge_library", None)
        ready, relay = self.services_ready, self.task_result

        def stopped():
            return stop.is_set() or CLOSING.is_set()

        def note(text):
            keep = getattr(self, "last_answer", "")     # progress is not what "save that" means
            self.say("JazAI", "#8fd694", text)
            self.last_answer = keep

        def work(_progress):
            ready.wait(600)
            # Through the window's signal, which cannot miss a message sent before anyone listens.
            return wiki_practice.run(self.engine.complete, library, zim_library.archives(library), count, topic,
                                     lambda text: relay.emit(note, text), stopped)

        def done(text):
            self.practice_stop = None
            note(text)

        def failed(error):
            self.practice_stop = None
            note("Practice did not finish: " + error)

        self.run_voice_task(work, done, failed)

    # ---- sub tasks: one job split into steps for the local model; text only, nothing is run ----
    def handle_subtasks(self, message, job):
        self.say("You", "#79b8ff", message)
        device = getattr(self, "companion_asking", None) is not None

        def note(text):
            keep = getattr(self, "last_answer", "")     # progress is not what "save that" means
            self.say("JazAI", "#8fd694", text)
            self.last_answer = keep

        if getattr(self, "subtask_stop", None) is not None:
            reply = "I am still on the last sub tasks. To end them, type it like for example \"stop tasks\"."
        else:
            stop = self.subtask_stop = threading.Event()
            reply = "I will split this into sub tasks and work through them. On this computer that can take several minutes."
            raz = JazAIWindow.raz_for_jobs(self)
            if raz is not None:
                reply = "I will split this into sub tasks and give them to %s, so you can keep chatting here. It can take several minutes." % raz.helpers.names()[0]
            ready = self.services_ready

            def work(progress):
                ready.wait(600)
                ask = self.engine.complete if raz is None else helper_link.either(
                    lambda: JazAIWindow.raz_for_jobs(self), self.engine.complete, verify_math.annotate, progress)
                return subtasks.run(job, ask, progress, lambda: stop.is_set() or CLOSING.is_set())

            def done(result):
                self.subtask_stop = None
                self.set_hud("ready")
                _steps, answer = result
                if answer is None:
                    note("I stopped the sub tasks.")
                    return
                self.engine.note_exchange(message, answer)
                self.last_command_reply = answer
                self.say("JazAI", "#8fd694", answer)
                if not device:
                    self.speak_reply("The sub tasks are done.")

            def failed(error):
                self.subtask_stop = None
                self.set_hud("ready")
                self.say("JazAI", "#8fd694", error)

            self.set_hud("thinking")
            worker = self.run_voice_task(work, done, failed)
            worker.progress.connect(note)
            if device:
                reply += " The answer will appear on the computer, not on this device."
        self.last_command_reply = reply
        note(reply)
        return True

    def raz_for_jobs(self):
        """The companion server when a paired Raz may take sub tasks now, else None."""
        server = getattr(self, "companion_server", None)
        if server is None or not server.settings.get("raz_jobs", True) or not server.helpers.ready():
            return None
        return server

    def handle_skill(self, message, reply):
        self.say("You", "#79b8ff", message)
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        self.speak_reply(reply.split("\n")[0])
        return True

    def handle_learned(self, message, kind):
        """See, clear or fill what was learned about how you like answers. Only on this computer."""
        self.say("You", "#79b8ff", message)
        show = lambda text: self.say("JazAI", "#8fd694", text)
        if getattr(self, "companion_asking", None) is not None:
            reply = "Please ask that in JazAI on the PC."
        elif kind == "show":
            reply = learned.describe(saving_allowed(self))
        elif kind == "clear":
            reply = learned.clear()
        elif not saving_allowed(self):
            reply = "Observation Lock is on, so I did not read your saved chats."
        else:
            reply = "Reading your saved chats..."
            self.run_voice_task(
                lambda _progress: learned.import_saved(
                    self.engine.hindsight_url, self.engine.bank_id, lambda: saving_allowed(self) and not CLOSING.is_set()),
                show, lambda _error: show("I could not read your saved chats."))
        self.last_command_reply = reply
        show(reply)
        return True

    def known_action(self, task):
        """Whether a fixed rule handles this task. Only looks: nothing is run or saved."""
        name = self.engine.persona_settings["name"]
        rules = lambda text: JazAIWindow.fixed_rule(self, text)
        return rules(task) or understand.request(task, rules, name) != task

    def fixed_rule(self, task):
        """known_action for the words exactly as given."""
        name = self.engine.persona_settings["name"]
        states = home.load()["entities"]
        return bool(learned.command(task) or help_tools.asked(task, name) or wiki_practice.parse(task, name) is not None
                    or subtasks.parse(task, name) is not None
                    or obsidian_write.parse(task, name) is not None or skills.recognises(task, name)
                    or reminders.parse(task, datetime.now(), name) is not None
                    or agenda.parse(task, datetime.now(), name) is not None
                    or home_actions.parse(task, states, home_actions.load_control()["control"], name) is not None
                    or home.parse(task, states, name) is not None or teardown.parse(task) is not None
                    or guide_lookup.parse(task, name) is not None or web_lookup.parse(task, name) is not None
                    or getattr(commands.parse(task, commands.load_targets(), name), "kind", "unknown") != "unknown"
                    or cannot.answer(task, name) is not None)

    def queue_tasks(self, message, tasks):
        self.say("You", "#79b8ff", message)
        if getattr(self, "task_queue", None) is None:
            self.task_queue = TaskQueue(self)
        self.task_queue.add(tasks)
        return True

    def read_request(self, message):
        """What the rules read; the handlers still get, show and log what was typed."""
        name = self.engine.persona_settings["name"]
        return understand.request(message, lambda text: JazAIWindow.fixed_rule(self, text), name)

    def try_command(self, message, meant=None):
        """meant: the full request that a follow-up such as "again" stands for (see followup.py)."""
        name = self.engine.persona_settings["name"]
        kind = learned.command(meant or message)
        if kind is not None:
            return self.handle_learned(message, kind)
        if not getattr(self, "listing_tasks", False):
            # a device cannot answer the question boxes a list may open, but it can stop one
            if getattr(self, "companion_asking", None) is None:
                tasks = task_list.parse(message, self.known_action)
                if tasks is not None:
                    return self.queue_tasks(message, tasks)
            queue = getattr(self, "task_queue", None)
            if queue is not None and queue.active() and subtasks.asks_to_stop(message):
                left = queue.stop()
                if getattr(self, "subtask_stop", None) is not None:
                    self.subtask_stop.set()
                self.say("You", "#79b8ff", message)
                self.last_command_reply = "Stopped. %d task%s not started." % (left, "" if left == 1 else "s")
                self.say("JazAI", "#8fd694", self.last_command_reply)
                return True
        queue = getattr(self, "task_queue", None)
        if queue is not None and queue.active() and not getattr(self, "listing_tasks", False) \
                and task_list.asks_to_continue(message):
            self.say("You", "#79b8ff", message)
            self.last_command_reply = queue.status()
            self.say("JazAI", "#8fd694", self.last_command_reply)
            return True
        asked = meant or JazAIWindow.read_request(self, message)
        if help_tools.asked(asked, name):
            self.say("You", "#79b8ff", message)
            self.last_command_reply = help_tools.text()
            self.say("JazAI", "#8fd694", self.last_command_reply)     # shown, not read aloud: it is long
            return True
        if subtasks.asks_to_stop(message) and getattr(self, "subtask_stop", None) is not None:
            self.subtask_stop.set()
            self.say("You", "#79b8ff", message)
            self.last_command_reply = "Stopping after the step I am on."
            self.say("JazAI", "#8fd694", self.last_command_reply)
            return True
        practice = wiki_practice.parse(asked, name)
        if practice is not None:
            return self.handle_practice(message, practice)
        job = subtasks.parse(asked, name)
        if job is not None:
            return self.handle_subtasks(message, job)
        note = obsidian_write.parse(asked, name)
        if note is not None:
            return self.handle_note(message, note)
        reminder = reminders.parse(asked, datetime.now(), name)
        if reminder is None or reminder.kind != "add":      # "remind me ... to add milk to my list at 5" stays a reminder
            listed = skills.list_answer(asked, name)
            if listed is not None:
                return self.handle_skill(message, listed)
        if reminder is not None:
            return self.handle_reminder(message, reminder)
        question = agenda.parse(asked, datetime.now(), name)
        if question is not None:
            return self.handle_calendar(message, question)
        change = home_actions.parse(asked, home.load()["entities"], home_actions.load_control()["control"],
                                    name)
        if change is not None:
            return self.handle_home_action(message, change)
        asked_home = home.parse(asked, home.load()["entities"], name)
        if asked_home is not None:
            return self.handle_home(message, asked_home)
        site = teardown.parse(asked)
        if site is not None:
            return self.handle_teardown(message, site)
        guide = guide_lookup.parse(asked, name)
        if guide is not None:
            return self.handle_guide(message, guide)
        lookup = web_lookup.parse(asked, name)
        if lookup is not None:
            return self.handle_web_lookup(message, lookup)
        reply = skills.answer(asked, name)
        if reply is not None:
            return self.handle_skill(message, reply)
        action = commands.parse(asked, commands.load_targets(), name)
        if action is None:
            refusal = cannot.answer(asked, name)        # last: every real action has had its turn
            return False if refusal is None else self.handle_skill(message, refusal)

        self.say("You", "#79b8ff", message)
        label = action.key or action.kind

        if action.kind == "unknown":
            reply = action.message
            commands.log_command(label, message, "not understood", words=saving_allowed(self))
        else:
            approved = commands.load_approved()
            allowed = True
            if action.needs_confirm and action.key not in approved:
                answer = QMessageBox.question(
                    self,
                    "Allow this action?",
                    "JazAI wants to " + action.description + ".\n\n"
                    "If you choose Yes, JazAI remembers this action and will run it next time without asking."
                    + from_device(self),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if answer == QMessageBox.Yes:
                    approved.add(action.key)
                    self.save_approvals(approved)
                else:
                    allowed = False
            if not allowed:
                reply = "Okay, I will not do that."
                commands.log_command(label, message, "declined", words=saving_allowed(self))
            else:
                try:
                    reply = commands.execute(action)
                    if action.kind == "timer":
                        seconds = action.seconds
                        alarm = self.last_alarm = followup.Alarm()
                        QTimer.singleShot(seconds * 1000, lambda s=seconds, a=alarm: a.cancelled or self.timer_done(s))
                    commands.log_command(label, message, "ran", words=saving_allowed(self))
                except Exception as error:
                    reply = "I could not do that: " + str(error)
                    commands.log_command(label, message, "failed: " + str(error), words=saving_allowed(self))

        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        self.speak_reply(reply)
        return True

    def save_approvals(self, approved):
        try:
            commands.save_approved(approved)
        except OSError as error:                # the answer still counts this time; JazAI will ask again next time
            print("Could not save the approval:", error)

    def handle_teardown(self, message, url):
        """"How is example.com built?": reads that one public page (asking first for each new site)."""
        from urllib.parse import urlparse
        self.say("You", "#79b8ff", message)
        host = urlparse(url).hostname or url
        key = "teardown:" + host.lower()
        if getattr(self, "teardown_busy", False):
            reply = "I am still looking at another website. Ask again in a moment."
        else:
            approved = commands.load_approved()
            allowed = True
            if key not in approved:
                answer = QMessageBox.question(
                    self, "Allow this action?",
                    "JazAI wants to read the public web page " + url + " to see how it is built.\n\n"
                    "It downloads that one page (never runs its scripts or signs in) and only from the public internet. "
                    "If you choose Yes, JazAI remembers this website and will look at it next time without asking."
                    + from_device(self),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if answer == QMessageBox.Yes:
                    approved.add(key)
                    self.save_approvals(approved)
                else:
                    allowed = False
            if not allowed:
                reply = "Okay, I will not open that website."
                commands.log_command(key, message, "declined", words=saving_allowed(self))
            else:
                self.teardown_busy, self.teardown_silent = True, self.silent_next_reply
                self.teardown_asked = getattr(self, "companion_asking", None)     # a device gets the result, not "Looking"
                if self.teardown_asked is not None:
                    self.companion_asking = None
                commands.log_command(key, message, "started", words=saving_allowed(self))
                self.set_hud("thinking")
                self.run_voice_task(lambda _progress: teardown.teardown(url), self.teardown_done, self.teardown_failed)
                reply = "Looking at " + host + "..."
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        return True

    def teardown_done(self, text):
        self.teardown_busy = False
        self.last_command_reply = text
        self.set_hud("ready")
        self.say("JazAI", "#8fd694", text)
        self.hud.say(text.split("\n")[0])
        if not self.teardown_silent:
            self.speak_alert(" ".join(text.split("\n")[:3]))
        self.answer_teardown_device(text)

    def teardown_failed(self, error):
        self.teardown_busy = False
        self.set_hud("ready")
        text = str(error) or "I could not look at that website."
        self.say("JazAI", "#8fd694", text)
        if not self.teardown_silent:
            self.speak_alert(text)
        self.answer_teardown_device(text)

    def answer_teardown_device(self, text):
        asked, self.teardown_asked = getattr(self, "teardown_asked", None), None
        if asked is not None:
            self.companion_answer(asked, text)

    def handle_reminder(self, message, request):
        self.say("You", "#79b8ff", message)
        try:
            reply = reminders.respond(self.reminder_store, request, datetime.now())
            outcome = "ran"
        except Exception as error:
            reply = "I could not do that: " + str(error)
            outcome = "failed: " + str(error)
        commands.log_command("reminder:" + request.kind, message, outcome, words=saving_allowed(self))
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        self.speak_reply(reply)
        return True

    def handle_calendar(self, message, question):
        """Read on another thread: a big calendar takes seconds, and OneDrive may have to download the file first."""
        self.say("You", "#79b8ff", message)
        asked, self.companion_asking = self.companion_asking, None
        silent, self.silent_next_reply = self.silent_next_reply, False
        self.last_command_reply = ""
        unlocked = saving_allowed(self)

        def answer(reply, outcome="ran"):
            commands.log_command("calendar:" + question.kind, message, outcome, words=unlocked and saving_allowed(self))
            self.last_command_reply = reply
            self.say("JazAI", "#8fd694", reply)
            self.hud.say(reply)
            if not silent:
                self.speak_reply(reply)
            if asked is not None:
                self.companion_answer(asked, reply)

        self.run_voice_task(
            lambda _progress: agenda.respond(question, datetime.now(), agenda.load_sources()), answer,
            lambda error: answer("I could not read your calendar: " + error, "failed: " + error))
        return True

    def check_reminders(self):
        """Runs every 15 seconds, and once shortly after start-up (which announces any that came due while JazAI was closed)."""
        if self.closing:
            return                      # nobody would see it: it is announced at the next start
        try:
            now = datetime.now()
            due = self.reminder_store.due(now)
        except Exception as error:
            print("Reminder check failed:", error)
            return
        texts = []
        for item in due:
            try:
                self.reminder_store.remove(item["id"])
            except OSError as error:            # the file is busy: say it now anyway, and take it off the list next time
                print("Could not remove a reminder:", error)
            if item["id"] in self.announced_reminders:
                continue
            self.announced_reminders.add(item["id"])
            text = reminders.alert_text(item, now)
            commands.log_command("reminder:alert", item["text"], "announced", words=saving_allowed(self))
            if self.companion_server is not None:
                self.companion_server.alert(item["text"])
            self.say("JazAI", "#8fd694", text)
            QApplication.beep()
            self.hud.say(text)
            texts.append(text)
        if texts:
            self.speak_alert(" ".join(texts))

    def speak_alert(self, text):
        """Speak something that is not the reply to a message, so a companion's waiting reply stays marked as silent."""
        silent, self.silent_next_reply = self.silent_next_reply, False
        self.speak_reply(text)
        self.silent_next_reply = silent

    def timer_done(self, seconds):
        text = "Your " + commands.describe_seconds(seconds) + " timer is done."
        self.say("JazAI", "#8fd694", text)
        QApplication.beep()
        self.speak_alert(text)

    def add_home_controls(self, layout):
        heading = QLabel("Home")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        layout.addWidget(heading)
        button = QPushButton("Home Assistant...")
        button.clicked.connect(lambda: self.open_home_settings())
        layout.addWidget(button)
        control = QPushButton("What JazAI may control...")
        control.clicked.connect(lambda: self.open_home_control())
        layout.addWidget(control)

    def open_home_settings(self):
        from app.ui.home_dialog import HomeDialog
        HomeDialog(self, self.run_voice_task).exec()

    def open_home_control(self):
        from app.ui.home_control_dialog import HomeControlDialog
        HomeControlDialog(self).exec()

    def handle_home_action(self, message, request):
        """Look at the device, ask if needed, then change it once. Nothing is changed without passing here."""
        self.say("You", "#79b8ff", message)
        asked, self.companion_asking = self.companion_asking, None
        silent, self.silent_next_reply = self.silent_next_reply, False
        self.last_command_reply = ""
        unlocked = saving_allowed(self)

        def reply_with(text, outcome="ran"):
            commands.log_command("home:action", message, outcome, words=unlocked and saving_allowed(self))
            self.last_command_reply = text
            self.say("JazAI", "#8fd694", text)
            self.hud.say(text.split("\n")[0])
            if not silent:
                self.speak_reply(text)
            if asked is not None:
                self.companion_answer(asked, text)

        def finish(text, outcome="ran"):
            self.home_action_busy = False
            reply_with(text, outcome)

        def failed(error):
            finish(error, "failed: " + error)

        if "problem" in request:
            reply_with(request["problem"], "not done")
            return True
        if getattr(self, "home_action_busy", False):
            reply_with("I am still on the last home action. Nothing was changed; ask again in a moment.", "not done")
            return True
        self.home_action_busy = True

        def decide(steps):
            nonlocal asked, silent
            if self.closing:
                return
            if asked is not None and any(step["sensitive"] for step in steps):
                finish("That has to be asked on the PC itself, so nothing was changed.", "refused from a device")
                return
            approved = commands.load_approved()
            if any(step["sensitive"] or step["key"] not in approved for step in steps):
                every_time = any(step["sensitive"] for step in steps)
                question = "You asked: " + message + "\n\nJazAI will:\n" + "\n".join("  " + step["shown"] for step in steps)
                if asked is not None:
                    question += "\n\nThis was asked from a companion device."
                question += "\n\n" + ("JazAI asks about this every time." if every_time
                                       else "If you choose Yes, it will not ask again for this.")
                question = question.replace("<", "(")               # a name must not be able to format or hide the question
                if asked is not None:
                    # the device cannot wait for someone to walk to the PC: tell it now, and report here afterwards
                    self.companion_answer(asked, "I am asking on the PC. Nothing changes unless you say yes there.")
                    asked, silent = None, False
                shown_at = time.monotonic()
                answer = QMessageBox.question(self, "Change something at home?", question,
                                              QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if answer != QMessageBox.Yes:
                    finish("Okay, nothing was changed.", "declined")
                    return
                if time.monotonic() - shown_at > 60:
                    finish("That question waited too long, so nothing was changed. Ask again.", "expired")
                    return
                approved = commands.load_approved()
                approved.update(step["key"] for step in steps if not step["sensitive"])
                self.save_approvals(approved)
            self.run_voice_task(lambda _progress: home_actions.execute(steps), finish, failed)

        self.run_voice_task(lambda _progress: home_actions.plan(request), decide, failed)
        return True

    def handle_home(self, message, request):
        """Read on another thread: Home Assistant may be slow or away."""
        self.say("You", "#79b8ff", message)
        asked, self.companion_asking = self.companion_asking, None
        silent, self.silent_next_reply = self.silent_next_reply, False
        self.last_command_reply = ""
        unlocked = saving_allowed(self)

        def reply_with(text, outcome="ran"):
            commands.log_command("home:" + request[0], message, outcome, words=unlocked and saving_allowed(self))
            self.last_command_reply = text
            self.say("JazAI", "#8fd694", text)
            self.hud.say(text.split("\n")[0])
            if not silent:
                self.speak_reply(text)
            if asked is not None:
                self.companion_answer(asked, text)

        self.run_voice_task(lambda _progress: home.respond(request), reply_with,
                            lambda error: reply_with(error, "failed: " + error))
        return True

    # ---- internet lookups: only when you ask, and only if you switched them on in Settings ----
    def web_fetcher(self):
        if getattr(self, "_web_fetcher", None) is None:
            # No approve callback: a worker thread must never open a window. Websites are approved here, in handle_web_lookup.
            self._web_fetcher = web_research.Fetcher(observation_lock=lambda: not self.engine.observation_enabled)
        return self._web_fetcher

    def add_web_controls(self, layout):
        self.web_panel = web_research_panel.WebResearchPanel(self.web_fetcher(), self)
        layout.addWidget(self.web_panel)

    def handle_web_lookup(self, message, request):
        self.say("You", "#79b8ff", message)
        fetcher = self.web_fetcher()
        reply = None
        if request.kind == "save":
            reply = self.save_last_web_page()
        elif getattr(self, "web_busy", False):
            reply = "I am still looking something up. Ask again in a moment."
        elif not fetcher.enabled:
            reply = "Internet lookups are off. You can turn them on in Settings, under Internet lookups."
        elif fetcher.stopped:
            reply = "Internet lookups are stopped. You can allow them again in Settings."
        else:
            for host in web_lookup.hosts_needed(request):
                if host in fetcher.settings.get("approved_hosts", []):
                    continue
                if len(fetcher.settings.get("approved_hosts", [])) >= web_research.MAX_APPROVED:
                    reply = "I already have a long list of approved websites. Forget some in Settings first."
                elif web_research_panel.ask_site_approval(self, host, request.query,
                                                         device=getattr(self, "companion_asking", None) is not None):
                    fetcher.settings.setdefault("approved_hosts", []).append(host)
                    web_research.save_settings(fetcher.settings)
                else:
                    reply = "Okay, I will not open that website."
                break
            if reply is None:
                self.web_busy = True
                commands.log_command("web:" + request.kind, message, "started", words=saving_allowed(self))
                self.set_hud("thinking")
                asked = getattr(self, "companion_asking", None)
                if asked is not None:
                    self.companion_asking = None                # a device is answered when the lookup is done
                JazAIWindow.start_web_lookup(self, request, fetcher, asked) if asked is not None or request.kind == "read" else \
                    self.run_voice_task(lambda _progress: web_lookup.run_safe(request, fetcher), self.web_lookup_done, self.web_lookup_failed)
                reply = "Looking that up..."
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        return True

    def start_web_lookup(self, request, fetcher, asked=None, tries=0):
        def done(outcome):
            host = outcome.needs_host
            # A page that redirects elsewhere: ask here, on the window's thread, then read it again.
            if host and tries < web_research.MAX_REDIRECTS and len(fetcher.settings.get("approved_hosts", [])) < web_research.MAX_APPROVED \
                    and web_research_panel.ask_site_approval(self, host, request.query, device=asked is not None):
                fetcher.settings.setdefault("approved_hosts", []).append(host)
                web_research.save_settings(fetcher.settings)
                JazAIWindow.start_web_lookup(self, request, fetcher, asked, tries + 1)
                return
            if asked is not None:
                self.silent_next_reply = True                   # the device speaks it
            self.web_lookup_done(outcome)
            if asked is not None:
                self.silent_next_reply = False
                self.companion_answer(asked, outcome.text)

        def failed(error):
            if asked is not None:
                self.silent_next_reply = True
            self.web_lookup_failed(error)
            if asked is not None:
                self.silent_next_reply = False
                self.companion_answer(asked, "I could not finish that lookup.")

        self.run_voice_task(lambda _progress: web_lookup.run_safe(request, fetcher), done, failed)

    def web_lookup_done(self, outcome):
        self.web_busy = False
        self.set_hud("ready")
        if outcome.page is not None:
            self.last_web_page = outcome.page
            if outcome.keep:
                outcome.text += "\n" + self.save_last_web_page()
        text = outcome.text
        self.last_command_reply = text
        self.say("JazAI", "#8fd694", text)
        self.hud.say(text.split("\n")[0])
        self.speak_reply(" ".join(text.split("\n")[:2]))
        panel = getattr(self, "web_panel", None)
        if panel is not None:
            panel.refresh()

    def web_lookup_failed(self, error):
        self.web_busy = False
        self.set_hud("ready")
        text = "I could not finish that lookup."
        self.say("JazAI", "#8fd694", text)
        self.speak_reply(text)

    def save_last_web_page(self):
        page = getattr(self, "last_web_page", None)
        if page is None:
            return "I have not read a page to save. Ask me to look something up first."
        if not self.engine.observation_enabled:
            return "Observation Lock is on, so I did not save anything."
        if not zim_library.load_permissions()["save"]:
            return WIKI_OFF % "saving articles"
        library = getattr(self, "knowledge_library", None)
        if library is None:
            return "The Knowledge Library is not available right now."
        try:
            saved = web_research.store_page(library, page, observation_lock=False)
        except Exception:
            saved = False
        if not saved:
            return "I could not save that page."
        if hasattr(self, "refresh_knowledge_status"):
            self.refresh_knowledge_status()
        JazAIWindow.remember_learned(self, "the article \"%s\" from %s" % (page.title or page.host, page.url))
        return "Saved \"%s\" to your Knowledge Library. It is marked unverified." % (page.title or page.host)

    def add_command_controls(self, layout):
        heading = QLabel("Commands")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        info = QLabel(
            "Typed or spoken commands such as: open notepad, go to a site, what time is it, "
            "set a timer for 5 minutes, volume up, pause. Apps, folders and sites must be on your list. "
            "JazAI asks the first time and remembers your Yes."
        )
        info.setWordWrap(True)
        edit_button = QPushButton("Edit my apps, folders and sites")
        edit_button.clicked.connect(self.edit_command_list)
        forget_button = QPushButton("Forget saved approvals")
        forget_button.clicked.connect(self.forget_command_approvals)
        layout.addWidget(heading)
        layout.addWidget(info)
        layout.addWidget(edit_button)
        layout.addWidget(forget_button)

    def edit_command_list(self):
        try:
            path = commands.ensure_targets_file()
            plat.open_in_editor(path)
        except OSError as error:
            QMessageBox.warning(self, "Could not open the list", str(error))

    def forget_command_approvals(self):
        try:
            commands.save_approved(set())
        except OSError as error:
            QMessageBox.warning(self, "Approvals not cleared", str(error))
            return
        QMessageBox.information(self, "Approvals cleared", "JazAI will ask again before running each action.")

    # ---- updates ----
    def check_for_update(self, force=False):
        if not updater.installed_layout():
            self.set_update_status("Updates apply to the installed copy of JazAI. This is a development folder.")
            return
        self.set_update_status("Checking for updates...")

        def look(_progress):
            updater.refresh_setup_tools()
            return updater.check_latest(force=force)

        self.run_voice_task(
            look,
            self.update_checked,
            lambda error: self.set_update_status("Could not check for updates: " + error),
        )

    def update_checked(self, result):
        release, message = result
        self.update_release = release
        if release is not None:
            self.update_banner_label.setText("JazAI " + release.version + " is available (you have " + updater.current_version() + ").")
            self.update_banner.show()
        else:
            self.update_banner.hide()
        self.update_now_button.setEnabled(release is not None)
        self.set_update_status(message or ("JazAI " + updater.current_version() + " is up to date."))

    def set_update_status(self, text):
        label = getattr(self, "update_status_label", None)
        if label is not None:
            label.setText(text)

    def show_update_notes(self):
        if self.update_release is None:
            return
        from PySide6.QtCore import Qt
        box = QMessageBox(self)
        box.setWindowTitle("What's new in " + self.update_release.version)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.update_release.notes or "No release notes were provided.")
        box.exec()

    def set_update_buttons(self, enabled):
        for button in (self.update_banner_button, self.update_now_button, self.rollback_button, self.check_update_button):
            button.setEnabled(enabled)
        if enabled:
            self.rollback_button.setEnabled(updater.previous_available())

    def start_update(self):
        release = self.update_release
        if release is None:
            return
        answer = QMessageBox.question(
            self,
            "Update JazAI?",
            "JazAI will download version " + release.version + ", check it against its published checksum, "
            "then close and reopen itself. Your memory, settings and models are not touched, and you can roll back afterwards.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer != QMessageBox.Yes:
            return
        self.set_update_buttons(False)
        self.set_update_status("Downloading JazAI " + release.version + "...")
        worker = self.run_voice_task(
            lambda progress: updater.stage_update(release, progress=progress),
            self.update_staged,
            self.update_failed,
        )
        worker.progress.connect(self.set_update_status)

    def update_staged(self, staging):
        try:
            text = terms.to_agree(staging)          # the new version's terms, before anything is changed
            if text is not None:
                note = ("These are the terms of the new version. JazAI is updated only if you agree. "
                        "If you decline, you keep the version you have.")
                if terms_dialog.TermsDialog(text, note, self).exec() != terms_dialog.TermsDialog.DialogCode.Accepted:
                    shutil.rmtree(staging, ignore_errors=True)
                    self.set_update_buttons(True)
                    self.set_update_status("You did not agree to the terms, so JazAI was not updated.")
                    return
                terms.record(text, "app update")
        except (OSError, ValueError) as error:
            shutil.rmtree(staging, ignore_errors=True)
            self.update_failed("The new version's terms of use could not be read (%s)." % error)
            return
        self.set_update_status("Restarting to finish the update...")
        try:
            updater.launch_swap("apply")
        except Exception as error:
            self.update_failed(str(error))
            return
        self.close()

    def update_failed(self, error):
        self.set_update_buttons(True)
        self.set_update_status("Update failed: " + error + " JazAI was not changed.")
        QMessageBox.warning(self, "Update failed", error + "\n\nJazAI was not changed.")

    def start_rollback(self):
        answer = QMessageBox.question(
            self,
            "Go back to the previous version?",
            "JazAI will close and reopen on the version you had before the last update.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            updater.launch_swap("rollback")
        except Exception as error:
            self.update_failed(str(error))
            return
        self.close()

    def add_update_controls(self, layout):
        heading = QLabel("Updates")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        layout.addWidget(heading)
        layout.addWidget(QLabel("Version: " + updater.current_version()))
        self.update_status_label = QLabel("")
        self.update_status_label.setWordWrap(True)
        layout.addWidget(self.update_status_label)
        self.check_update_button = QPushButton("Check for updates")
        self.check_update_button.clicked.connect(lambda: self.check_for_update(force=True))
        self.update_now_button = QPushButton("Update now")
        self.update_now_button.setEnabled(False)
        self.update_now_button.clicked.connect(self.start_update)
        self.rollback_button = QPushButton("Go back to the previous version")
        self.rollback_button.setEnabled(updater.previous_available())
        self.rollback_button.clicked.connect(self.start_rollback)
        layout.addWidget(self.check_update_button)
        layout.addWidget(self.update_now_button)
        layout.addWidget(self.rollback_button)

    # ---- name and speaking style ----
    def add_persona_controls(self, layout):
        current = self.engine.persona_settings
        heading = QLabel("Personality")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        note = QLabel("Choose how the assistant sounds. This only changes style; memory and honesty rules stay the same.")
        note.setWordWrap(True)
        self.persona_name = QLineEdit(current["name"])
        self.persona_name.setPlaceholderText("Assistant name")
        self.persona_address = QLineEdit(current["address_as"])
        self.persona_address.setPlaceholderText("What it should call you (optional)")
        self.persona_style = QComboBox()
        for key, (label, _text) in persona.STYLES.items():
            self.persona_style.addItem(label, key)
        self.persona_style.setCurrentIndex(max(0, self.persona_style.findData(current["style"])))
        save_button = QPushButton("Save personality")
        save_button.clicked.connect(self.save_persona)
        self.persona_status = QLabel("")
        self.persona_status.setWordWrap(True)
        for widget in (heading, note, self.persona_name, self.persona_address, self.persona_style, save_button, self.persona_status):
            layout.addWidget(widget)

    def save_persona(self):
        try:
            clean = persona.save_settings({
                "name": self.persona_name.text(),
                "address_as": self.persona_address.text(),
                "style": self.persona_style.currentData(),
            })
        except ValueError as error:
            self.persona_status.setText(str(error))
            return
        except OSError as error:
            self.persona_status.setText("Could not save, so nothing was changed: " + str(error))
            return
        self.engine.persona_settings = clean
        self.persona_name.setText(clean["name"])
        self.persona_status.setText("Saved. It applies to your next message.")

    # ---- companion: a small device (or the simulator) as JazAI's face
    def companion_ask_blocking(self, text):
        """Called from the companion server's thread; the work itself runs on the window's thread."""
        future = concurrent.futures.Future()
        self.companion_request.emit(text, future)
        return future.result(timeout=300)

    def companion_answer(self, future, text):
        self.companion_waiting.discard(future)
        if not future.done():
            future.set_result(text)

    def companion_ask(self, text, future):
        self.companion_waiting.add(future)
        if self.closing:
            self.companion_answer(future, "JazAI is closing.")
            return
        try:
            self.companion_ask_now(text, future)
        except Exception as error:          # without an answer the device would wait for five minutes
            print("Companion request failed:", error)
            self.companion_answer(future, "Sorry, something went wrong.")

    def companion_ask_now(self, text, future):
        if self.answering():
            self.companion_answer(future, "I am busy with another request. Please ask again in a moment.")
            return
        handled, later = self.command_for(future, text)
        if handled:
            if not later:                      # a calendar answer comes later, and is sent from there
                self.companion_answer(future, self.last_command_reply)
            return
        self.engine.allow_wiki_tool = False         # a device cannot answer the download box
        self.engine.reply_will_be_spoken = True
        self.say("You (companion)", "#79b8ff", text)
        self.chat_display.append(thinking_line())
        self.send_button.setEnabled(False)
        self.set_hud("thinking")
        self.new_chat_worker(text)

        def done(answer):
            self.companion_answer(future, answer)      # first, so that nothing below can keep the device waiting
            self.silent_next_reply = True              # the device speaks the answer, not this computer
            try:
                self.show_answer(answer)
            finally:
                self.silent_next_reply = False

        def failed(error):
            self.companion_answer(future, "Sorry, something went wrong.")
            self.show_error(error)

        self.worker.completed.connect(done)
        self.worker.failed.connect(failed)
        self.worker.start()

    def start_companion_if_enabled(self):
        if self.closing:
            return
        settings = companion.load_settings()
        if settings.get("unreadable"):          # held by another program: look again, or the devices stay out until a restart
            self.companion_status.setText("The companion settings file is busy. JazAI tries again in a moment.")
            QTimer.singleShot(10000, self, self.start_companion_if_enabled)
            return
        if not settings["enabled"]:
            return
        self.stop_companion()
        backend = companion.AppBackend(
            self.companion_ask_blocking, lambda: self.engine.persona_settings["name"], voice_client, self.engine.remember_from
        )
        self.companion_server = companion.CompanionServer(backend, settings, self.companion_desk)
        if self.companion_server.start():
            host, port = self.companion_server.bound
            where = "this computer" if host == "127.0.0.1" else "your network"
            self.companion_status.setText("Companion link is on (%s, port %d)." % (where, port))
        else:
            self.companion_status.setText("Could not start the companion link: %s" % (self.companion_server.error or "unknown error"))
            self.companion_server = None

    def stop_companion(self):
        if self.companion_server is not None:
            self.companion_server.stop()
            self.companion_server = None

    def add_companion_controls(self, layout):
        from PySide6.QtWidgets import QCheckBox

        settings = companion.load_settings()
        heading = QLabel("Companion")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        info = QLabel(
            "A small device (an ESP32 board) or the simulator can be JazAI's face. The PC does the listening, "
            "thinking and speaking. Off by default. See docs/companion.md."
        )
        info.setWordWrap(True)
        self.companion_status = QLabel("Companion link is off.")
        self.companion_status.setWordWrap(True)
        self.companion_box = QCheckBox("Turn on the companion link")
        self.companion_box.setChecked(settings["enabled"])
        self.companion_network_box = QCheckBox("Allow devices on my network (needed for a real board)")
        self.companion_network_box.setChecked(settings["network"])
        self.companion_raz_box = QCheckBox("Let a paired JazAI Raz work on sub tasks")
        self.companion_raz_box.setChecked(settings["raz_jobs"])
        self.companion_raz_box.toggled.connect(self.companion_settings_changed)
        self.companion_box.toggled.connect(self.companion_settings_changed)
        self.companion_network_box.toggled.connect(self.companion_settings_changed)
        self.companion_code_label = QLabel("To pair: start pairing on the device (or the simulator). It shows a 6-digit code. Type it here.")
        self.companion_code_label.setWordWrap(True)
        self.companion_code_input = QLineEdit()
        self.companion_code_input.setPlaceholderText("6-digit code shown on the device")
        self.companion_code_input.setMaxLength(6)
        self.companion_code_input.returnPressed.connect(self.companion_pair)
        pair = QPushButton("Pair")
        pair.clicked.connect(self.companion_pair)
        simulator = QPushButton("Open simulator")
        simulator.clicked.connect(self.companion_open_simulator)
        forget = QPushButton("Forget all paired devices")
        forget.clicked.connect(self.companion_forget)
        for widget in (heading, info, self.companion_box, self.companion_network_box, self.companion_raz_box, self.companion_status,
                       self.companion_code_label, self.companion_code_input, pair, simulator, forget):
            layout.addWidget(widget)
        self.companion_network_panel = companion_network_panel.CompanionNetworkPanel(self.companion_settings_changed, self)
        layout.addWidget(self.companion_network_panel)

    def add_calendar_controls(self, layout):
        heading = QLabel("Calendar")
        heading.setStyleSheet("font-size: 18px; font-weight: bold; padding-top: 12px;")
        info = QLabel(
            "Add your Google, Outlook or Apple calendar with its private calendar link, or a calendar file (.ics). "
            "Online calendars refresh every 30 minutes. JazAI only reads them (it cannot change your events) and "
            "needs no sign-in. A calendar link works like a password: anyone who has it can see that calendar, so "
            "do not share it. See docs/calendar.md for where to find it."
        )
        info.setWordWrap(True)
        self.calendar_status = QLabel("")
        self.calendar_status.setWordWrap(True)
        add_link = QPushButton("Add online calendar link...")
        add_link.clicked.connect(self.calendar_add_link)
        add_file = QPushButton("Add calendar file...")
        add_file.clicked.connect(self.calendar_add_file)
        sync = QPushButton("Sync now")
        sync.clicked.connect(lambda: self.calendar_sync(force=True))
        remove = QPushButton("Remove a calendar...")
        remove.clicked.connect(self.calendar_remove)
        for widget in (heading, info, self.calendar_status, add_link, add_file, sync, remove):
            layout.addWidget(widget)
        self.calendar_refresh_status()

    def calendar_refresh_status(self, note=""):
        sources = agenda.load_sources()
        lines = [agenda.source_status(source) for source in sources] or ["No calendar added yet."]
        self.calendar_status.setText("\n".join(lines) + ("\n" + note if note else ""))

    def calendar_add_link(self):
        text, ok = QInputDialog.getText(
            self, "Online calendar",
            "Paste the calendar link (starts with https:// or webcal://).\nIt is hidden while you type because it works like a password.",
            QLineEdit.EchoMode.Password,
        )
        if not ok or not text.strip():
            return
        name, ok = QInputDialog.getText(self, "Online calendar", "A name for it (for example: Work, Family):")
        try:
            agenda.add_link(text, name.strip() if ok else "")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Calendar", str(error))
            return
        self.calendar_sync(force=True)

    def calendar_add_file(self):
        path, _filter = QFileDialog.getOpenFileName(self, "Choose a calendar file", "", "Calendar files (*.ics)")
        if not path:
            return
        self.calendar_refresh_status("Reading the file...")

        def work(_progress):
            count = len(agenda.load_events(path))
            agenda.add_file(path)
            return count

        def failed(error):
            self.calendar_refresh_status()
            QMessageBox.warning(self, "Calendar", "That file could not be added: " + error)

        self.run_voice_task(work, lambda count: self.calendar_refresh_status("Added the file (%d events)." % count), failed)

    def calendar_remove(self):
        sources = agenda.load_sources()
        if not sources:
            return
        names = []
        for source in sources:                  # two calendars can have the same name
            name = source.name + " (" + source.kind + ")"
            names.append(name if name not in names else "%s #%d" % (name, len(names) + 1))
        choice, ok = QInputDialog.getItem(self, "Remove a calendar", "Which calendar should JazAI stop using?", names, 0, False)
        if ok and choice in names:
            try:
                agenda.remove_source(sources[names.index(choice)].id)
            except OSError as error:
                QMessageBox.warning(self, "Calendar", "The calendar could not be removed: " + str(error))
                return
            self.calendar_refresh_status("Removed. The calendar itself was not touched.")

    def calendar_sync_if_due(self):
        if agenda.sync_due():
            self.calendar_sync()

    def calendar_sync(self, force=False):
        if self.calendar_syncing or not any(s.kind == "url" for s in agenda.load_sources()):
            if force:
                self.calendar_refresh_status()
            return
        self.calendar_syncing = True
        if force and hasattr(self, "calendar_status"):
            self.calendar_status.setText(self.calendar_status.text() + "\nSyncing...")

        def work(_progress):
            return agenda.sync_all()

        def done(_results):
            self.calendar_syncing = False
            self.calendar_refresh_status()

        def failed(error):
            self.calendar_syncing = False
            self.calendar_refresh_status("Sync problem: " + str(error))

        self.run_voice_task(work, done, failed)

    def save_companion_settings(self, settings):
        try:
            companion.save_settings(settings)
            return True
        except OSError as error:
            self.companion_status.setText("Could not save the companion settings, so nothing was changed: %s" % error)
            saved = companion.load_settings()       # show what is really in force
            for box, key in ((self.companion_box, "enabled"), (self.companion_network_box, "network"), (self.companion_raz_box, "raz_jobs")):
                box.blockSignals(True)
                box.setChecked(saved[key])
                box.blockSignals(False)
            return False

    def companion_settings_changed(self, _checked=False):
        settings = companion.load_settings()
        settings["enabled"] = self.companion_box.isChecked()
        settings["network"] = self.companion_network_box.isChecked()
        settings["raz_jobs"] = self.companion_raz_box.isChecked()
        if not self.save_companion_settings(settings):
            return
        self.stop_companion()
        if settings["enabled"]:
            self.start_companion_if_enabled()
        else:
            self.companion_status.setText("Companion link is off.")
            self.companion_code_label.setText("")

    def companion_ensure_on(self):
        if self.companion_server is None:
            self.companion_box.setChecked(True)      # starts it through companion_settings_changed
        return self.companion_server is not None

    def companion_pair(self):
        code = self.companion_code_input.text().strip()
        if not self.companion_ensure_on():
            return
        try:
            result = self.companion_server.submit_code(code)
        except Exception:                       # no answer within five seconds
            result = {"status": "off"}
        status = result.get("status")
        if status == "paired":
            self.companion_code_label.setText("Paired with %s (%s). It is ready." % (result["device"], result["address"] or "this computer"))
            self.companion_code_input.clear()
        elif status == "waiting":
            self.companion_code_label.setText("Code saved. Now start pairing on the device within 5 minutes; it should show the same code.")
        elif status == "invalid":
            self.companion_code_label.setText("That is not a 6-digit code. Type the digits shown on the device.")
        else:
            self.companion_code_label.setText("The companion link is not running.")

    def companion_open_simulator(self):
        if not self.companion_ensure_on():
            return
        script = str(Path(__file__).with_name("companion_sim.py"))
        port = self.companion_server.bound[1]
        try:
            process = subprocess.Popen(
                [sys.executable, script, "--url", "ws://127.0.0.1:%d/ws" % port],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.companion_processes.append(process)
            self.companion_code_label.setText("The simulator is opening. If it shows a 6-digit code, type it above and press Pair.")
        except OSError as error:
            self.companion_status.setText("Could not open the simulator: %s" % error)

    def companion_forget(self):
        settings = companion.load_settings()
        settings["devices"] = {}
        if not self.save_companion_settings(settings):
            return                      # still paired: do not say otherwise
        if self.companion_server is not None:
            self.companion_server.settings["devices"] = {}
        self.companion_code_label.setText("All paired devices were forgotten.")

    def check_services(self):
        checks = [
            ("Ollama", OLLAMA_URL),
            ("Hindsight", HINDSIGHT_HEALTH_URL)
        ]

        if self.checking_services:
            return
        self.checking_services = True
        for label, (name, _url) in zip(self.service_labels, checks):
            label.setText(name + ": Checking")

        def done(results):
            self.checking_services = False
            for label, (name, _url), ok in zip(self.service_labels, checks, results):
                label.setText(name + (": Online" if ok else ": Offline"))

        self.run_voice_task(lambda _progress: [online(url) for _name, url in checks], done, lambda _error: done([False] * len(checks)))

    def running_workers(self):
        workers = [self.worker, getattr(self, "model_worker", None)] + self.saving + list(self.voice_workers)
        return [w for w in workers if w is not None and w.isRunning()]

    def closeEvent(self, event):
        event.accept()
        if self.closing:
            return
        self.closing = True
        CLOSING.set()
        if getattr(self, "zim_stop", None) is not None:
            self.zim_stop.set()             # so the half-downloaded file is removed
        if getattr(self, "practice_stop", None) is not None:
            self.practice_stop.set()
        if getattr(self, "sprite_window", None) is not None:
            self.sprite_window.remember_position()
            self.sprite_window.close()
        self.hide()                 # what follows can take a while, and a window that waits looks frozen

        for future in list(self.companion_waiting):     # a device's question would keep its thread, and JazAI, alive
            self.companion_answer(future, "JazAI is closing.")

        # With conversation saving on, a message may be on its way into memory: give it time. An unfinished answer has nobody to read it.
        if self.engine.observation_enabled:
            saved_by = time.monotonic() + SAVE_WAIT_MS / 1000
            for worker in self.saving + [self.worker]:
                if worker is not None and worker.isRunning():
                    worker.wait(max(0, int(1000 * (saved_by - time.monotonic()))))
        deadline = time.monotonic() + CLOSE_WAIT_MS / 1000
        for worker in self.running_workers():
            worker.wait(max(0, int(1000 * (deadline - time.monotonic()))))

        self.stop_companion()
        for process in self.companion_processes:
            if process.poll() is None:
                process.terminate()

        try:
            if not self.running_workers():      # otherwise closing the memory connection only waits for the stuck call
                self.engine.close()
        except Exception as error:
            print("JazAI did not close its memory connection cleanly:", error)
        finally:
            stop_started_services()
        self.closed.emit()


CLOSE_WAIT_MS = 3000
SAVE_WAIT_MS = 45000        # together with the rest this must stay under the 90 seconds the updater waits for JazAI to end


def leave(window, code):
    """End the program. A thread still stuck in a download or a request would keep it running for minutes,
    or make Qt abort ("QThread: Destroyed while thread is still running")."""
    deadline = time.monotonic() + 1
    while True:
        threads = [t for t in threading.enumerate() if t is not threading.main_thread() and not t.daemon]
        if not threads and not window.running_workers():
            sys.exit(code)
        if time.monotonic() > deadline:
            for stream in (sys.stdout, sys.stderr):
                if stream is not None:
                    stream.flush()
            os._exit(code)
        time.sleep(0.05)


def instance_name():
    return "JazAI-" + hashlib.sha256(str(APP_DATA_DIR).lower().encode("utf-8")).hexdigest()[:16]


def let_others_come_forward():
    """Windows lets a program bring its window to the front only when the program you just started allows it."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)


def show_running_instance(name, wait_ms=90000):         # longer than closing can take (SAVE_WAIT_MS and the rest)
    """True when JazAI is already open: it was asked to come to the front. Two at once would fight over the companion
    port and say every reminder twice, and closing the first would stop the memory service under the second."""
    let_others_come_forward()           # before connecting: the other JazAI answers at once
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(500):
        return False
    socket.write(b"show")
    socket.waitForBytesWritten(500)
    # It answers late while its window is still being made (a slow first start) or while it is busy. While it closes and
    # stops its services it does not answer; the wait then ends when it has gone, and this start goes on.
    deadline = time.monotonic() + wait_ms / 1000
    while time.monotonic() < deadline:
        if socket.bytesAvailable() or socket.waitForReadyRead(500) or socket.bytesAvailable():
            return True
        if socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            break
    return False


def listen_for_second_start(name, window_of):
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(name)

    def connected():
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            socket.disconnected.connect(socket.deleteLater)
            window = window_of()
            if window is not None and window.closing:
                continue            # no answer: showing the closed window again would cancel the end of the program
            socket.write(b"ok")
            socket.flush()
            if window is not None:
                window.bring_to_front()

    server.newConnection.connect(connected)
    server.listen(name)
    return server


def leave_app_folder():
    """Every program inherits the folder JazAI runs in, and Ollama stays open after JazAI closes.
    In the app folder it would keep Windows from replacing that folder during an update."""
    try:
        APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        os.chdir(APP_DATA_DIR)
    except OSError as error:
        print("Could not change to the data folder:", error)


def agree_to_terms(opened):
    """The installed copy asks when its terms have no yes yet: JazAI 0.1.13's updater installs a new version without
    asking. False means JazAI must not start: you declined, or you are going back to the previous version."""
    if not updater.installed_layout():
        return True
    try:
        text = terms.to_agree(updater.app_root())
    except (OSError, ValueError) as error:
        print("The terms of use could not be read:", error)
        return True
    if text is None:
        return True
    can_go_back = updater.previous_available()
    note = ("JazAI was updated. To use this version you need to agree to its terms of use. If you decline, JazAI "
            "closes. Your memory, settings and models are not touched.")
    if can_go_back:
        note += " You can also go back to the version you had before."
    dialog = terms_dialog.TermsDialog(text, note, can_go_back=can_go_back)
    opened.append(dialog)
    try:
        answer = dialog.exec()
    finally:
        opened.remove(dialog)
    if answer == terms_dialog.TermsDialog.DialogCode.Accepted:
        terms.record(text, "app start")
        return True
    if answer == terms_dialog.ROLLBACK:
        try:
            updater.launch_swap("rollback")
        except Exception as error:
            QMessageBox.warning(None, "JazAI", "Could not go back to the previous version: %s" % error)
    return False


def main():
    # While another thread works out the brain map, every drawing step waits this long for its turn. With Python's
    # usual 5 ms, one repaint took up to 0.8 s with 300 memories and 2.7 s with 1000.
    sys.setswitchinterval(0.001)
    leave_app_folder()
    local_traffic.keep_local()          # before anything connects or is started
    app = QApplication(sys.argv)
    name = instance_name()
    if show_running_instance(name):
        return
    problem = ui_text.install(app)      # your wording and icon, before the first window
    if problem:
        QMessageBox.warning(None, "JazAI wording", problem)
    opened = []
    server = listen_for_second_start(name, lambda: opened[0] if opened else None)
    if not agree_to_terms(opened):      # before any service is started
        server.close()
        return
    try:
        window = JazAIWindow(start_services=start_required_services)
    except Exception as error:          # there is no console to show it on
        QMessageBox.critical(None, "JazAI could not start", str(error) or type(error).__name__)
        sys.exit(1)
    opened.append(window)
    # Not only when the last window closes: a message that a task still shows after this one would keep JazAI running.
    window.closed.connect(lambda: app.exit(0))
    window.show()
    code = app.exec()
    leave(window, code)


if __name__ == "__main__":
    main()
