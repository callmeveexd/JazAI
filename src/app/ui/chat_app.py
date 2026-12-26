
import sys
import re
import subprocess
import time
import os
import json
import shutil
import uuid
import concurrent.futures
from urllib.parse import quote
from pathlib import Path

import requests

from PySide6.QtCore import QThread, Signal, QTimer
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

from app.core.engine import JazAIEngine
from app.core.model_settings import load_model
from app.core import voice_client
from app.core import commands
from app.core import updater
from app.core import persona
from app.core import companion
from app.ui import companion_network_panel
from app.core import reminders
from app.core import teardown
from app.core import agenda
from datetime import datetime
from app.ui.brain_view import BrainPage
from app.ui.hud import HudHeader
from app.ui.sprite import SpriteWindow
from app.ui import sprite as sprite_config

APP_DATA_DIR = Path(
    os.environ.get(
        "LOCALAPPDATA",
        str(Path.home() / "AppData" / "Local")
    )
) / "JazAI"

CONFIG_DIR = APP_DATA_DIR / "config"
DATA_DIR = APP_DATA_DIR / "data"
HINDSIGHT_DATA_DIR = DATA_DIR / "hindsight"

OBSERVATION_FILE = CONFIG_DIR / "observation.json"
MEMORY_FILE = CONFIG_DIR / "memory.json"

OLLAMA_URL = "http://127.0.0.1:11434/api/tags"
HINDSIGHT_URL = "http://127.0.0.1:8888"
HINDSIGHT_HEALTH_URL = HINDSIGHT_URL + "/openapi.json"
DASHBOARD_URL = "http://127.0.0.1:9999"


def find_ollama():
    discovered = shutil.which("ollama")
    if discovered:
        return discovered

    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
        Path(os.environ.get("PROGRAMFILES", "C:\\Program Files")) / "Ollama" / "ollama.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "JazAI" / "ollama" / "ollama.exe",   # installed by JazAI Setup
    ]

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    return None


def find_hindsight():
    discovered = shutil.which("hindsight-api")
    if discovered:
        return discovered

    candidates = [
        Path(sys.executable).parent / "Scripts" / "hindsight-api.exe",
        Path(sys.prefix) / "Scripts" / "hindsight-api.exe",
    ]

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    return None


def find_npx():
    return shutil.which("npx")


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
    except (OSError, ValueError, TypeError):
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


def start_service(command, env=None, name=None):
    try:
        process = subprocess.Popen(
            command,
            cwd=str(WORKSPACE),
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        if name:
            STARTED_SERVICES[name] = process
        return True
    except Exception as error:
        print("Could not start service:", error)
        return False


def stop_embedded_postgres():
    """Stop JazAI's own memory database cleanly (only the one in JazAI's data folder)."""
    try:
        pid_files = list(HINDSIGHT_DATA_DIR.rglob("postmaster.pid"))
        pg_ctl = next((Path.home() / ".pg0").rglob("pg_ctl.exe"), None)
        if not pid_files or pg_ctl is None:
            return
        for pid_file in pid_files:
            subprocess.run(
                [str(pg_ctl), "stop", "-D", str(pid_file.parent), "-m", "fast", "-w", "-t", "20"],
                capture_output=True,
                timeout=40,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
    except Exception as error:
        print("Could not stop the memory database cleanly:", error)


def stop_started_services():
    """Stop Hindsight only if this app started it. A Hindsight that was already
    running when JazAI opened is left alone."""
    stopped_memory = False
    for name in ("voice", "dashboard", "hindsight"):
        process = STARTED_SERVICES.pop(name, None)
        if process is None or process.poll() is not None:
            continue
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=20,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
            else:
                process.terminate()
            process.wait(timeout=20)
        except Exception as error:
            print("Could not stop", name + ":", error)
        if name == "hindsight":
            stopped_memory = True
    if stopped_memory and os.name == "nt":
        stop_embedded_postgres()


def start_required_services():
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    HINDSIGHT_DATA_DIR.mkdir(parents=True, exist_ok=True)

    if not online(OLLAMA_URL):
        ollama_exe = find_ollama()

        if not ollama_exe:
            print("Ollama executable was not found.")
        else:
            start_service([ollama_exe, "serve"])

    for _ in range(30):
        if online(OLLAMA_URL):
            break
        time.sleep(1)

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

    for _ in range(90):
        if online(HINDSIGHT_HEALTH_URL):
            break
        time.sleep(1)

    # The old Node-based Brain Dashboard only starts when JAZAI_DASHBOARD=1 (the Brain page no longer needs it).
    if os.environ.get("JAZAI_DASHBOARD") == "1" and online(HINDSIGHT_HEALTH_URL) and not online(DASHBOARD_URL):
        npx = find_npx()

        if npx:
            started = start_service([
                npx,
                "-y",
                "@vectorize-io/hindsight-control-plane",
                "--hostname", "127.0.0.1",
                "--port", "9999",
                "--api-url", HINDSIGHT_URL
            ], name="dashboard")

            if started:
                for _ in range(60):
                    if online(DASHBOARD_URL):
                        break
                    time.sleep(1)


class ChatWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, engine, message):
        super().__init__()
        self.engine = engine
        self.message = message

    def run(self):
        try:
            answer = self.engine.respond(self.message)
            self.completed.emit(answer)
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


class JazAIWindow(QMainWindow):
    companion_request = Signal(str, object)

    def __init__(self):
        super().__init__()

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
            ("System Monitor", 2),
            ("Settings", 3), ("Knowledge Library", 4)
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
        self.create_monitor_page()
        self.create_settings_page()
        self.create_knowledge_page()

        main.addLayout(sidebar, 1)
        main.addWidget(self.pages, 5)

        self.change_page(0)
        self.update_observation_button()
        self.start_voice_in_background()
        self.start_companion_if_enabled()
        self.check_for_update()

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

    def brain_submit(self, text):
        self.chat_input.setText(text)
        self.send_message()

    def brain_retain(self, bank_id, content, context, tags):
        # Only ever writes into the brain JazAI is using (copying memories from another brain).
        if bank_id != self.engine.bank_id:
            raise ValueError("Memories can only be copied into this brain.")
        self.engine.initialize_memory_bank()
        self.engine.memory.retain(bank_id=bank_id, content=content, context=context, tags=tags)

    def refresh_brain_soon(self):
        if self.pages.currentIndex() == 1:
            QTimer.singleShot(6000, self.brain_page.reload)

    def create_monitor_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        title = QLabel("System Monitor")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")

        self.service_labels = [
            QLabel("Ollama: Checking"),
            QLabel("Hindsight: Checking"),
            QLabel("Brain Dashboard (optional): Checking")
        ]

        refresh = QPushButton("Check Services")
        refresh.clicked.connect(self.check_services)

        layout.addWidget(title)

        for label in self.service_labels:
            layout.addWidget(label)

        layout.addWidget(refresh)
        layout.addStretch()

        self.pages.addWidget(page)
        self.check_services()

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
        self.knowledge_status = QLabel()
        layout.addWidget(title)
        layout.addWidget(note)
        layout.addWidget(self.knowledge_query)
        layout.addLayout(row)
        layout.addWidget(self.knowledge_results)
        layout.addWidget(self.knowledge_status)
        self.pages.addWidget(page)
        self.refresh_knowledge_status()

    def refresh_knowledge_status(self):
        if hasattr(self, "knowledge_library"):
            stats = self.knowledge_library.stats()
            self.knowledge_status.setText(
                "Local library: %d documents / %d sources" % (stats["documents"], stats["sources"]))

    def search_local_knowledge(self):
        try:
            rows = self.knowledge_library.search(self.knowledge_query.text(), 12)
            blocks = []
            for x in rows:
                blocks.append("%s\nSource: %s\nVerification: %s\n%s\nURL: %s" % (
                    x["title"], x["source_title"], x["verification_status"],
                    x["content"][:1000], x["uri"] or "Not supplied"))
            self.knowledge_results.setPlainText("\n\n".join(blocks) or "No matching local documents found.")
            self.refresh_knowledge_status()
        except Exception as error:
            QMessageBox.critical(self, "Knowledge search failed", str(error))

    def search_kiwix_catalog(self):
        query = self.knowledge_query.text().strip()
        if not query:
            QMessageBox.information(self, "Kiwix Catalog", "Enter a search phrase first.")
            return
        self.knowledge_results.setPlainText("Searching Kiwix catalog...")
        try:
            rows = self.knowledge_library.search_kiwix_catalog(query)
            blocks = []
            for x in rows:
                blocks.append("%s\n%s\nCatalog ID: %s\nLinks: %s" % (
                    x["title"], x["summary"], x["id"], " | ".join(x["links"][:3])))
            self.knowledge_results.setPlainText("\n\n".join(blocks) or "No catalog matches found.")
        except Exception as error:
            self.knowledge_results.setPlainText("Kiwix catalog request failed. Check internet access.\n" + str(error))

    def import_knowledge_zim(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select ZIM archive", "", "ZIM archives (*.zim)")
        if not path:
            return
        limit, ok = QInputDialog.getInt(self, "Import limit", "Maximum HTML articles:", 1000, 1, 100000, 500)
        if not ok:
            return
        try:
            count = self.knowledge_library.import_zim(path, limit)
            self.knowledge_results.setPlainText(
                "Imported %d articles. All imported material remains unverified." % count)
            self.refresh_knowledge_status()
        except Exception as error:
            QMessageBox.critical(self, "ZIM import failed", str(error) +
                "\nInstall optional helper: py -m pip install -r requirements-knowledge-library.txt")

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
                "service was started outside JazAI, end hindsight-api.exe in Task "
                "Manager first."
            )

    def model_switch_failed(self, error):
        self.set_model_busy(False, "Current model: " + self.engine.model)
        QMessageBox.warning(
            self,
            "Model not changed",
            "JazAI is still using " + self.engine.model + ".\n\n" + error
        )

    def create_settings_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        title = QLabel("Settings")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")

        info = QLabel(
            "Memory: Hindsight\n"
            "Voice: push-to-talk (needs the voice add-on)\n"
            "Ollama: localhost:11434\n"
            "Hindsight: localhost:8888"
        )

        self.settings_observation_status = QLabel()

        layout.addWidget(title)
        layout.addWidget(info)
        layout.addWidget(self.settings_observation_status)
        self.add_model_controls(layout)
        self.add_voice_controls(layout)
        self.add_persona_controls(layout)
        self.add_command_controls(layout)
        self.add_companion_controls(layout)
        self.add_calendar_controls(layout)
        self.add_update_controls(layout)
        layout.addStretch()

        from PySide6.QtWidgets import QScrollArea

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(page)
        self.pages.addWidget(scroll)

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
                "Could not save observation setting:</b> "
                + str(error)
            )

        self.update_observation_button()

    def change_page(self, index):
        self.pages.setCurrentIndex(index)

        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)

    def send_message(self):
        message = self.chat_input.text().strip()

        if not message:
            return

        if self.worker is not None and self.worker.isRunning():
            return

        self.chat_input.clear()

        if self.try_command(message):
            return

        self.engine.reply_will_be_spoken = bool(
            self.voice_ready and voice_client.load_settings()["speak_replies"]
        )

        safe_message = (
            message.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

        self.chat_display.append(
            "<b style='color:#79b8ff'>You:</b> "
            + safe_message
        )

        self.chat_display.append("<i>JazAI is thinking...</i>")
        self.send_button.setEnabled(False)

        self.set_hud("thinking")
        self.worker = ChatWorker(self.engine, message)
        self.worker.completed.connect(self.show_answer)
        self.worker.failed.connect(self.show_error)
        self.worker.start()

    def remove_thinking_message(self):
        cursor = self.chat_display.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.select(cursor.SelectionType.BlockUnderCursor)
        cursor.removeSelectedText()
        cursor.deleteChar()

    def show_answer(self, answer):
        self.remove_thinking_message()

        safe = (
            answer.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )

        self.chat_display.append(
            "<b style='color:#8fd694'>JazAI:</b> " + safe
        )

        self.send_button.setEnabled(True)
        self.chat_input.setFocus()
        self.set_hud("ready")
        self.hud.say(answer)
        self.speak_reply(answer)
        self.refresh_brain_soon()

    def show_error(self, error):
        self.remove_thinking_message()

        safe_error = (
            error.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

        self.chat_display.append(
            "<b style='color:#ff7777'>Error:</b> "
            + safe_error
        )

        self.send_button.setEnabled(True)
        self.set_hud("ready")
        self.hud.say("Sorry, that failed: " + str(error)[:200])

    # ---- the orb as its own window
    def toggle_sprite(self):
        if self.sprite_window is not None and self.sprite_window.isVisible():
            self.sprite_window.hide_by_user()
        else:
            self.open_sprite()

    def open_sprite(self):
        if self.sprite_window is None:
            self.sprite_window = SpriteWindow()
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
        if self.worker is not None and self.worker.isRunning():
            self.sprite_window.quick.set_reply("Still working on your last message...")
            return
        self.chat_input.setText(text)
        self.send_message()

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
        worker = FunctionWorker(function)
        self.voice_workers.append(worker)
        if on_done:
            worker.finished_ok.connect(on_done)
        if on_fail:
            worker.failed.connect(on_fail)
        worker.finished.connect(
            lambda w=worker: self.voice_workers.remove(w) if w in self.voice_workers else None
        )
        worker.start()
        return worker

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
                lambda process: STARTED_SERVICES.__setitem__("voice", process)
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
            if begin is not None:
                begin.wait(10000)
            return voice_client.stop_listening()

        self.run_voice_task(stop, self.heard, self.voice_failed)

    def heard(self, text):
        self.talk_button.setEnabled(self.voice_ready)
        self.talk_button.setText("Hold to talk")
        text = (text or "").strip()
        if not text:
            self.set_hud("ready")
            return
        self.chat_input.setText(text)
        self.send_message()

    def voice_failed(self, error):
        self.voice_listening = False
        self.set_hud("ready")
        self.talk_button.setEnabled(self.voice_ready)
        self.talk_button.setText("Hold to talk" if self.voice_ready else "Voice unavailable")
        safe = error.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.chat_display.append("<i style='color:#aaaaaa'>Voice: " + safe + "</i>")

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
        self.speak_replies_box.toggled.connect(
            lambda checked: voice_client.save_settings({"speak_replies": checked})
        )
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
            voice_client.save_settings({"voice": voice})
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
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
        self.chat_display.append("<b style='color:%s'>%s:</b> %s" % (color, who, safe))

    def try_command(self, message):
        reminder = reminders.parse(message, datetime.now(), self.engine.persona_settings["name"])
        if reminder is not None:
            return self.handle_reminder(message, reminder)
        question = agenda.parse(message, datetime.now(), self.engine.persona_settings["name"])
        if question is not None:
            return self.handle_calendar(message, question)
        site = teardown.parse(message)
        if site is not None:
            return self.handle_teardown(message, site)
        action = commands.parse(message, commands.load_targets(), self.engine.persona_settings["name"])
        if action is None:
            return False

        self.say("You", "#79b8ff", message)
        label = action.key or action.kind

        if action.kind == "unknown":
            reply = action.message
            commands.log({"action": label, "text": message, "outcome": "not understood"})
        else:
            approved = commands.load_approved()
            allowed = True
            if action.needs_confirm and action.key not in approved:
                answer = QMessageBox.question(
                    self,
                    "Allow this action?",
                    "JazAI wants to " + action.description + ".\n\n"
                    "If you choose Yes, JazAI remembers this action and will run it next time without asking.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if answer == QMessageBox.Yes:
                    approved.add(action.key)
                    commands.save_approved(approved)
                else:
                    allowed = False
            if not allowed:
                reply = "Okay, I will not do that."
                commands.log({"action": label, "text": message, "outcome": "declined"})
            else:
                try:
                    reply = commands.execute(action)
                    if action.kind == "timer":
                        seconds = action.seconds
                        QTimer.singleShot(seconds * 1000, lambda s=seconds: self.timer_done(s))
                    commands.log({"action": label, "text": message, "outcome": "ran"})
                except Exception as error:
                    reply = "I could not do that: " + str(error)
                    commands.log({"action": label, "text": message, "outcome": "failed: " + str(error)})

        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        self.speak_reply(reply)
        return True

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
                    "If you choose Yes, JazAI remembers this website and will look at it next time without asking.",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if answer == QMessageBox.Yes:
                    approved.add(key)
                    commands.save_approved(approved)
                else:
                    allowed = False
            if not allowed:
                reply = "Okay, I will not open that website."
                commands.log({"action": key, "text": message, "outcome": "declined"})
            else:
                self.teardown_busy = True
                commands.log({"action": key, "text": message, "outcome": "started"})
                self.set_hud("thinking")
                self.run_voice_task(lambda _progress: teardown.teardown(url), self.teardown_done, self.teardown_failed)
                reply = "Looking at " + host + "..."
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        return True

    def teardown_done(self, text):
        self.teardown_busy = False
        self.set_hud("ready")
        self.say("JazAI", "#8fd694", text)
        self.hud.say(text.split("\n")[0])
        self.speak_reply(" ".join(text.split("\n")[:3]))

    def teardown_failed(self, error):
        self.teardown_busy = False
        self.set_hud("ready")
        text = str(error) or "I could not look at that website."
        self.say("JazAI", "#8fd694", text)
        self.speak_reply(text)

    def handle_reminder(self, message, request):
        self.say("You", "#79b8ff", message)
        try:
            reply = reminders.respond(self.reminder_store, request, datetime.now())
            outcome = "ran"
        except Exception as error:
            reply = "I could not do that: " + str(error)
            outcome = "failed: " + str(error)
        commands.log({"action": "reminder:" + request.kind, "text": message, "outcome": outcome})
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        self.speak_reply(reply)
        return True

    def handle_calendar(self, message, question):
        self.say("You", "#79b8ff", message)
        try:
            reply = agenda.respond(question, datetime.now(), agenda.load_sources())
            outcome = "ran"
        except Exception as error:
            reply = "I could not read your calendar: " + str(error)
            outcome = "failed: " + str(error)
        commands.log({"action": "calendar:" + question.kind, "text": message, "outcome": outcome})
        self.last_command_reply = reply
        self.say("JazAI", "#8fd694", reply)
        self.hud.say(reply)
        self.speak_reply(reply)
        return True

    def check_reminders(self):
        """Runs every 15 seconds, and once shortly after start-up (which announces any that came due while JazAI was closed)."""
        try:
            now = datetime.now()
            due = self.reminder_store.due(now)
        except Exception as error:
            print("Reminder check failed:", error)
            return
        for item in due:
            self.reminder_store.remove(item["id"])
            text = reminders.alert_text(item, now)
            commands.log({"action": "reminder:alert", "text": item["text"], "outcome": "announced"})
            if self.companion_server is not None:
                self.companion_server.alert(item["text"])
            self.say("JazAI", "#8fd694", text)
            QApplication.beep()
            self.hud.say(text)
            self.speak_reply(text)

    def timer_done(self, seconds):
        text = "Your " + commands.describe_seconds(seconds) + " timer is done."
        self.say("JazAI", "#8fd694", text)
        QApplication.beep()
        self.speak_reply(text)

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
        path = commands.ensure_targets_file()
        try:
            subprocess.Popen(["notepad.exe", str(path)])
        except OSError as error:
            QMessageBox.warning(self, "Could not open the list", str(error))

    def forget_command_approvals(self):
        commands.save_approved(set())
        QMessageBox.information(self, "Approvals cleared", "JazAI will ask again before running each action.")

    # ---- updates ----
    def check_for_update(self, force=False):
        if not updater.installed_layout():
            self.set_update_status("Updates apply to the installed copy of JazAI. This is a development folder.")
            return
        self.set_update_status("Checking for updates...")
        self.run_voice_task(
            lambda _progress: updater.check_latest(force=force),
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
            lambda progress: updater.stage_update(release, progress=progress) and True,
            self.update_staged,
            self.update_failed,
        )
        worker.progress.connect(self.set_update_status)

    def update_staged(self, _ok):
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
        self.engine.persona_settings = clean
        self.persona_name.setText(clean["name"])
        self.persona_status.setText("Saved. It applies to your next message.")

    # ---- companion: a small device (or the simulator) as JazAI's face
    def companion_ask_blocking(self, text):
        """Called from the companion server's thread; the work itself runs on the window's thread."""
        future = concurrent.futures.Future()
        self.companion_request.emit(text, future)
        return future.result(timeout=300)

    def companion_ask(self, text, future):
        if self.worker is not None and self.worker.isRunning():
            future.set_result("I am busy with another request. Please ask again in a moment.")
            return
        self.silent_next_reply = True          # the device speaks the answer, not this computer
        if self.try_command(text):
            future.set_result(self.last_command_reply)
            return
        self.engine.reply_will_be_spoken = True
        self.say("You (companion)", "#79b8ff", text)
        self.chat_display.append("<i>JazAI is thinking...</i>")
        self.send_button.setEnabled(False)
        self.set_hud("thinking")
        self.worker = ChatWorker(self.engine, text)

        def done(answer):
            self.show_answer(answer)
            future.set_result(answer)

        def failed(error):
            self.silent_next_reply = False
            self.show_error(error)
            future.set_result("Sorry, something went wrong.")

        self.worker.completed.connect(done)
        self.worker.failed.connect(failed)
        self.worker.start()

    def start_companion_if_enabled(self):
        settings = companion.load_settings()
        if not settings["enabled"]:
            return
        self.stop_companion()
        backend = companion.AppBackend(
            self.companion_ask_blocking, lambda: self.engine.persona_settings["name"], voice_client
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
        for widget in (heading, info, self.companion_box, self.companion_network_box, self.companion_status,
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
        except ValueError as error:
            QMessageBox.warning(self, "Calendar", str(error))
            return
        self.calendar_sync(force=True)

    def calendar_add_file(self):
        path, _filter = QFileDialog.getOpenFileName(self, "Choose a calendar file", "", "Calendar files (*.ics)")
        if not path:
            return
        try:
            count = len(agenda.load_events(path))
            agenda.add_file(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Calendar", "That file could not be added: " + str(error))
            return
        self.calendar_refresh_status("Added the file (%d events)." % count)

    def calendar_remove(self):
        sources = agenda.load_sources()
        if not sources:
            return
        names = [source.name + " (" + source.kind + ")" for source in sources]
        choice, ok = QInputDialog.getItem(self, "Remove a calendar", "Which calendar should JazAI stop using?", names, 0, False)
        if ok and choice in names:
            agenda.remove_source(sources[names.index(choice)].id)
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

    def companion_settings_changed(self, _checked=False):
        settings = companion.load_settings()
        settings["enabled"] = self.companion_box.isChecked()
        settings["network"] = self.companion_network_box.isChecked()
        companion.save_settings(settings)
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
        result = self.companion_server.submit_code(code)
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
        companion.save_settings(settings)
        if self.companion_server is not None:
            self.companion_server.settings["devices"] = {}
        self.companion_code_label.setText("All paired devices were forgotten.")

    def check_services(self):
        checks = [
            ("Ollama", OLLAMA_URL),
            ("Hindsight", HINDSIGHT_HEALTH_URL),
            ("Brain Dashboard (optional)", DASHBOARD_URL)
        ]

        for label, (name, url) in zip(self.service_labels, checks):
            label.setText(
                name + (": Online" if online(url) else ": Offline")
            )

    def closeEvent(self, event):
        if getattr(self, "sprite_window", None) is not None:
            self.sprite_window.remember_position()
            self.sprite_window.close()

        if self.worker is not None and self.worker.isRunning():
            self.worker.wait()

        for voice_worker in list(self.voice_workers):
            voice_worker.wait(3000)

        self.stop_companion()
        for process in self.companion_processes:
            if process.poll() is None:
                process.terminate()

        try:
            self.engine.close()
        except Exception as error:
            print("JazAI did not close its memory connection cleanly:", error)
        finally:
            stop_started_services()

        event.accept()


if __name__ == "__main__":
    start_required_services()

    app = QApplication(sys.argv)
    window = JazAIWindow()
    window.show()

    sys.exit(app.exec())


