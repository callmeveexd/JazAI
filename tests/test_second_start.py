"""Starting JazAI while another one is still opening or already closing. Windows delivers the notice of a new pipe
connection as a posted event, so one that came while the window was closing arrives before the program's own Quit."""
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = str(ROOT / "src")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, SRC)

try:
    from app.ui import chat_app
except ImportError:
    chat_app = None
from app.core import local_traffic  # noqa: E402

ASK = """
    from PySide6.QtWidgets import QApplication
    keep = QApplication([])
    print('running:', ca.show_running_instance(ca.instance_name()))
    """


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class SecondStart(unittest.TestCase):
    def run_app(self, folder, body):
        code = ("import sys, time\nsys.path.insert(0, %r)\nfrom app.ui import chat_app as ca\n"
                "from PySide6.QtCore import QObject, Qt, QTimer, Signal\n"
                "ca.start_required_services = lambda: None\nca.online = lambda url: False\n" % SRC) + textwrap.dedent(body)
        env = dict(os.environ, LOCALAPPDATA=folder, QT_QPA_PLATFORM="offscreen")
        process = subprocess.Popen([sys.executable, "-W", "ignore", "-c", code], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        watchdog = threading.Timer(180, process.kill)       # a program that hangs must not hang the tests
        watchdog.start()
        self.addCleanup(watchdog.cancel)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def test_a_first_start_that_is_slow_to_open_is_still_found(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            first = self.run_app(folder, """
                real = ca.JazAIWindow.__init__
                def slow(window, *args, **options):
                    print("building", flush=True)
                    time.sleep(12)
                    real(window, *args, **options)
                ca.JazAIWindow.__init__ = slow
                ca.main()
                """)
            self.assertIn("building\n", first.stdout)        # reads up to that line; Qt may have printed others before it
            output, _ = self.run_app(folder, ASK).communicate(timeout=150)
            self.assertIn("running: True", output)

    def test_a_start_during_closing_does_not_bring_the_closed_window_back(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            first = self.run_app(folder, """
                class Socket(QObject):                  # stands in for the connection of a second start
                    disconnected = Signal()
                    def write(self, data):
                        print("answered", flush=True)
                    def flush(self):
                        pass
                class Server(QObject):
                    newConnection = Signal()
                    SocketOption = ca.QLocalServer.SocketOption
                    waiting = []
                    removeServer = staticmethod(lambda name: True)
                    setSocketOptions = listen = lambda self, value: True
                    hasPendingConnections = lambda self: bool(self.waiting)
                    nextPendingConnection = lambda self: self.waiting.pop()
                    came = Signal()
                    def __init__(self):
                        super().__init__()
                        servers.append(self)
                        self.came.connect(self.newConnection, Qt.QueuedConnection)
                servers = []
                ca.QLocalServer = Server
                closing = ca.JazAIWindow.closeEvent
                def close(window, event):
                    closing(window, event)
                    Server.waiting.append(Socket(servers[0]))
                    servers[0].came.emit()
                ca.JazAIWindow.closeEvent = close
                shown = ca.JazAIWindow.show
                ca.JazAIWindow.show = lambda w: (shown(w), QTimer.singleShot(300, w.close))
                ca.main()
                """)
            try:
                output, _ = first.communicate(timeout=90)
            except subprocess.TimeoutExpired:
                self.fail("the closed window came back and JazAI did not end")
        self.assertEqual(first.returncode, 0, output)
        self.assertNotIn("answered", output)            # the second start waits for the end of this one instead

    def test_the_right_to_come_forward_is_given_before_the_other_one_is_asked(self):
        order = []
        socket = mock.Mock()
        socket.connectToServer.side_effect = lambda name: order.append("connect")
        with mock.patch.object(chat_app, "QLocalSocket", return_value=socket), \
                mock.patch.object(chat_app, "let_others_come_forward", lambda: order.append("allow")):
            chat_app.show_running_instance("x")
        self.assertEqual(order, ["allow", "connect"])


class SocksProxy(unittest.TestCase):
    def test_a_socks_proxy_set_in_windows_is_not_given_to_ollama(self):
        env = {"PATH": "x"}
        with mock.patch.dict(local_traffic._from_windows, clear=True):
            local_traffic.keep_local(env, lambda: {"http": "socks4://p:1080", "https": "socks4://p:1080"}, lambda: [])
            self.assertEqual(env["HTTPS_PROXY"], "socks4://p:1080")
            passed = local_traffic.for_ollama(env)
        self.assertNotIn("HTTP_PROXY", passed)
        self.assertNotIn("HTTPS_PROXY", passed)
        self.assertEqual(passed["PATH"], "x")

    def test_other_proxies_are_given_to_ollama(self):
        env = {}
        with mock.patch.dict(local_traffic._from_windows, clear=True):
            local_traffic.keep_local(env, lambda: {"https": "http://p:8080"}, lambda: [])
            self.assertEqual(local_traffic.for_ollama(env), env)
            own = {"HTTPS_PROXY": "socks4://mine:1"}            # set by the person, not taken from Windows
            self.assertEqual(local_traffic.for_ollama(own), own)


class SetupScript(unittest.TestCase):
    def test_nothing_overwrites_the_file_that_was_asked_for(self):
        """PowerShell names ignore case: "$file = <Python installer>" replaced the backup given with -File."""
        text = (ROOT / "setup" / "JazAI-Setup.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('[string]$File = ""', text)
        self.assertEqual(re.findall(r"(?im)^\s*.*(?<!\])\$file\s*=(?!=)", text), [])



@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class Patience(unittest.TestCase):
    def test_a_new_start_waits_longer_than_closing_can_take(self):
        wait = chat_app.show_running_instance.__defaults__[0]
        services = 10000                                    # the companion link, the memory connection and the services
        self.assertGreater(wait, chat_app.SAVE_WAIT_MS + chat_app.CLOSE_WAIT_MS + services)


if __name__ == "__main__":
    unittest.main()
