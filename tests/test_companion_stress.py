"""The companion link when things go wrong: devices that vanish, slow devices, stop and start, files that are locked."""
import asyncio
import gc
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from app.core import companion as c  # noqa: E402

try:
    import aiohttp
    HAVE_AIOHTTP = True
except ImportError:
    HAVE_AIOHTTP = False


class Backend(c.Backend):
    def __init__(self):
        self.answer = "It is noon."
        self.sound = b"\x01\x00" * 500
        self.release = None                  # an Event: ask() waits for it
        self.asking = threading.Event()

    def ask(self, text):
        self.asking.set()
        if self.release is not None:
            self.release.wait(120)
        return self.answer

    def transcribe(self, pcm):
        return "what time is it"

    def synthesize(self, text):
        return 24000, self.sound


def mask_frame(opcode, data):
    """A frame the way the firmware's wsSend() writes it."""
    head = bytes([0x80 | opcode])
    head += bytes([0x80 | len(data)]) if len(data) < 126 else bytes([0x80 | 126]) + struct.pack(">H", len(data))
    key = b"\x11\x22\x33\x44"
    return head + key + bytes(b ^ key[i & 3] for i, b in enumerate(data))


class Board:
    """A plain-socket client that behaves like firmware/JazAI_Companion (wsConnectTo, wsSend, wsPoll)."""

    def __init__(self, port, receive_buffer=None):
        self.sock = socket.socket()
        if receive_buffer:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, receive_buffer)
        self.sock.settimeout(30)
        self.sock.connect(("127.0.0.1", port))
        self.sock.sendall(b"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          b"Sec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==\r\nSec-WebSocket-Version: 13\r\n\r\n" % port)
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            byte = self.sock.recv(1)
            if not byte:
                raise ConnectionError(head)
            head += byte
        if not head.startswith(b"HTTP/1.1 101"):
            raise ConnectionError(head)

    def text(self, **fields):
        self.sock.sendall(mask_frame(1, json.dumps(fields).encode()))

    def exact(self, n):
        data = b""
        while len(data) < n:
            more = self.sock.recv(n - len(data))
            if not more:
                raise ConnectionError("closed")
            data += more
        return data

    def frame(self):
        a, b = self.exact(2)
        size = b & 0x7F
        if size == 126:
            size = struct.unpack(">H", self.exact(2))[0]
        elif size == 127:
            size = struct.unpack(">Q", self.exact(8))[0]
        return a & 15, self.exact(size)

    def until(self, kind, value=None):
        while True:
            op, data = self.frame()
            if op == 8:
                raise ConnectionError("close frame")
            if op == 9:
                self.sock.sendall(mask_frame(10, data))
            if op == 1:
                message = json.loads(data)
                if message["type"] == kind and (value is None or message.get("value") == value):
                    return message

    def vanish(self):
        """Reset the connection without a goodbye."""
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
        self.sock.close()


def wait_for(check, seconds=30.0):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(HAVE_AIOHTTP, "needs aiohttp")
class Case(unittest.TestCase):
    def start(self, save=lambda s: None, **settings):
        base = {"enabled": True, "network": False, "devices": {"d": {"name": "board", "hash": c.hash_token("secret")}}}
        base.update(settings)
        self.backend = Backend()
        self.server = c.CompanionServer(self.backend, base, save=save, port=0, remote_port=0)
        self.assertTrue(self.server.start())
        self.addCleanup(self.server.stop)
        self.port = self.server._runner.addresses[0][1]
        return self.server

    def board(self, port=None, **kw):
        board = Board(port or self.port, **kw)
        self.addCleanup(board.sock.close)
        board.text(type="hello", device="JazAI Board", token="secret")
        board.until("state", "idle")
        return board


class Stopping(Case):
    def test_stop_is_quick_with_a_connected_device_and_ends_the_thread(self):
        server = self.start()
        board = self.board()
        thread = server._thread
        began = time.time()
        server.stop()
        self.assertLess(time.time() - began, 8)            # this runs on the window's thread; stop() gives up after 5
        self.assertTrue(wait_for(lambda: not thread.is_alive()))
        board.sock.settimeout(15)
        with self.assertRaises(ConnectionError):           # and the device is told, so it reconnects
            while True:
                if board.frame()[0] == 8:
                    raise ConnectionError

    def test_stop_with_a_device_that_does_not_answer_is_quick_too(self):
        server = self.start(remote=True)
        self.board()                                       # nobody reads from these two any more
        self.board(server._remote_runner.addresses[0][1])
        thread = server._thread
        began = time.time()
        server.stop()
        self.assertLess(time.time() - began, 8)
        self.assertFalse(thread.is_alive())

    def test_stop_in_the_middle_of_a_sentence_and_start_again_on_the_same_port(self):
        server = self.start()
        self.backend.sound = b"\x01\x00" * 2000000
        board = self.board(receive_buffer=8192)
        board.text(type="say", text="tell me a story")
        board.until("speak_start")
        connection = server._runner.server.connections[0].transport.get_extra_info("socket")
        began = time.time()
        server.stop()
        self.assertLess(time.time() - began, 8)
        self.assertEqual(connection.fileno(), -1)          # closed, not left to a later garbage collection
        errors = []

        def start_again():                                 # Windows may need a moment to let go of the broken connection
            again = c.CompanionServer(Backend(), {"enabled": True, "network": False, "devices": {}}, save=lambda s: None, port=self.port)
            started = again.start()
            errors.append(again.error)
            again.stop()
            return started
        self.assertTrue(wait_for(start_again, 20 if sys.platform == "win32" else 0.01), errors[-1:])

    def test_the_program_can_exit_while_a_request_is_unanswered(self):
        code = (
            "import sys, threading, time\n"
            "sys.path[:0] = [%r, %r]\n"
            "import test_companion_stress as t\n"
            "backend = t.Backend(); backend.release = threading.Event()\n"
            "server = t.c.CompanionServer(backend, {'enabled': True, 'network': False, 'devices': {'d': {'name': 'b', 'hash': t.c.hash_token('secret')}}},"
            " save=lambda s: None, port=0)\n"
            "assert server.start()\n"
            "board = t.Board(server._runner.addresses[0][1]); board.text(type='hello', token='secret'); board.until('state', 'idle')\n"
            "board.text(type='say', text='hello there'); assert backend.asking.wait(30)\n"
            "server.stop()\n"
        ) % (str(ROOT / "src"), str(ROOT / "tests"))
        began = time.time()
        subprocess.run([sys.executable, "-W", "ignore", "-c", code], check=True, timeout=110)
        self.assertLess(time.time() - began, 100)          # the unanswered request takes 120


class Starting(Case):
    def test_a_failed_start_gives_the_port_back(self):
        blocker = socket.socket()
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        self.addCleanup(blocker.close)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        gc.disable()                                       # do not let a lucky garbage collection hide a leaked listener
        self.addCleanup(gc.enable)
        settings = {"enabled": True, "network": False, "devices": {}, "remote": True}
        server = c.CompanionServer(Backend(), settings, save=lambda s: None, port=port, remote_port=blocker.getsockname()[1])
        self.assertFalse(server.start())
        self.assertTrue(server.error)
        self.assertIsNone(server.bound)
        self.assertTrue(wait_for(lambda: not server._thread.is_alive()))
        with self.assertRaises(ConnectionRefusedError):
            socket.create_connection(("127.0.0.1", port), 30)     # Windows tries for two seconds before it says "refused"

    def test_a_missing_library_is_reported_at_once(self):
        server = c.CompanionServer(Backend(), {"enabled": True, "network": False, "devices": {}}, save=lambda s: None, port=0)
        began = time.time()
        with unittest.mock.patch.dict(sys.modules, {"aiohttp": None}):
            self.assertFalse(server.start())
        self.assertLess(time.time() - began, 4)
        self.assertTrue(server.error)

    def test_a_start_that_takes_too_long_does_not_leave_a_server_behind(self):
        server = c.CompanionServer(Backend(), {"enabled": True, "network": False, "devices": {}}, save=lambda s: None, port=0)
        real = server._serve

        async def slow():
            await asyncio.sleep(0.5)
            await real()
        server._serve = slow
        self.assertFalse(server.start(wait=0.1))
        thread = [t for t in threading.enumerate() if t.name == "companion-server"]
        self.assertTrue(server.error)
        self.assertTrue(wait_for(lambda: not any(t.is_alive() for t in thread)))

    def test_windows_gets_a_loop_that_survives_a_failed_accept(self):
        with unittest.mock.patch.object(sys, "platform", "win32"), \
                unittest.mock.patch.object(asyncio, "new_event_loop", side_effect=AssertionError("the Proactor loop")):
            loop = c.new_loop()
        self.assertIsInstance(loop, asyncio.SelectorEventLoop)
        loop.close()

    def test_too_many_connections_are_turned_away(self):
        self.start()
        idle = [socket.create_connection(("127.0.0.1", self.port), 30) for _ in range(c.MAX_CONNECTIONS + 30)]
        self.assertTrue(wait_for(lambda: 0 < len(self.server._runner.server.connections) <= c.MAX_CONNECTIONS))
        for s in idle:
            s.close()
        self.assertTrue(wait_for(lambda: not self.server._runner.server.connections))
        self.board()


class Devices(Case):
    def test_a_device_that_vanishes_during_hello_is_not_remembered(self):
        server = self.start()

        def broken_pipe(*args, **kw):
            raise ConnectionResetError("Cannot write to closing transport")
        with unittest.mock.patch.object(aiohttp.web.WebSocketResponse, "send_str", side_effect=broken_pipe):
            board = Board(self.port)
            board.text(type="hello", token="secret")
            with self.assertRaises((ConnectionError, OSError)):
                board.until("welcome")
        board.sock.close()
        self.assertTrue(wait_for(lambda: not server._live))
        self.assertEqual(server.connections, 0)

    def test_many_connections_leave_nothing_behind(self):
        server = self.start()
        self.board().vanish()
        self.assertTrue(wait_for(lambda: not server._live))
        threads = threading.active_count()
        for i in range(150):
            board = self.board()
            if i % 3 == 0:
                board.text(type="say", text="hello there")
            if i % 2:
                board.vanish()
            else:
                board.sock.close()
        self.assertTrue(wait_for(lambda: not server._live and not server._runner.server.connections))
        self.assertEqual((server.connections, server._pending), (0, {}))
        self.assertTrue(wait_for(lambda: threading.active_count() <= threads + 1))

    def test_a_stuck_device_does_not_hold_up_an_alert_for_the_others(self):
        server = self.start()
        self.backend.sound = b"\x01\x00" * 8000000
        stuck = self.board(receive_buffer=4096)
        other = self.board()
        stuck.text(type="say", text="tell me a story")
        stuck.until("speak_start")
        time.sleep(1.0)                                    # its buffers are full now
        self.assertTrue(server.alert("Take the bins out"))
        other.sock.settimeout(12)                          # the stuck one is dropped after 20
        self.assertEqual(other.until("alert")["text"], "Take the bins out")

    def test_a_question_that_interrupts_the_speech_is_answered(self):
        self.start()
        self.backend.answer = "First part. " + "x" * 270 + ". " + "y" * 270 + "."
        making, go_on = threading.Event(), threading.Event()
        self.addCleanup(go_on.set)
        pieces = []

        def synthesize(text):
            pieces.append(text)
            if len(pieces) == 2:                           # a slow PC is still making the next sentence
                making.set()
                go_on.wait(90)
            return 24000, b"\x01\x00" * 500
        self.backend.synthesize = synthesize
        board = self.board()
        board.text(type="say", text="tell me a story")
        board.until("speak_start")
        self.assertTrue(making.wait(30))
        board.text(type="listen_start")
        board.until("state", "listening")
        board.sock.sendall(mask_frame(2, b"\x01\x00" * 500) * 20)
        self.backend.answer = "It is noon."
        board.text(type="listen_end")
        board.sock.settimeout(30)
        while True:                                        # and not "Still busy with the last request."
            op, data = board.frame()
            message = json.loads(data) if op == 1 else {}
            self.assertNotEqual(message.get("type"), "error", message)
            if message.get("type") == "reply":
                break
        self.assertEqual(message["text"], "It is noon.")
        board.until("speak_start")
        board.until("speak_end")
        board.until("state", "idle")

    def test_an_answer_you_interrupted_before_it_began_is_not_spoken(self):
        self.start()
        hearing, heard = threading.Event(), threading.Event()
        self.addCleanup(heard.set)

        def transcribe(pcm):
            hearing.set()
            heard.wait(90)
            return "what time is it"
        self.backend.transcribe = transcribe
        board = self.board()
        board.text(type="listen_start")
        board.sock.sendall(mask_frame(2, b"\x01\x00" * 500) * 20)
        board.text(type="listen_end")
        self.assertTrue(hearing.wait(30))
        board.text(type="listen_start")                    # BOOT again while JazAI is still working out the first question
        board.until("state", "thinking")
        board.until("state", "listening")
        heard.set()
        kinds = []
        while not kinds or kinds[-1] != ("state", "idle"):
            op, data = board.frame()
            if op == 1:
                message = json.loads(data)
                kinds.append((message["type"], message.get("value")))
        self.assertIn(("reply", None), kinds)
        self.assertNotIn(("speak_start", None), kinds)

    def test_a_long_answer_fits_the_boards_buffer(self):
        self.start()
        self.backend.answer = "Caf\u00e9 \U0001f600 words. " * 1500
        self.backend.sound = b""
        board = self.board()
        board.text(type="say", text="tell me a story")
        while True:
            op, data = board.frame()
            self.assertLessEqual(len(data), 9000)          # rxBuf in JazAI_Companion.ino: a longer frame drops the link
            if op == 1 and json.loads(data)["type"] == "reply":
                break
        self.assertTrue(self.backend.answer.startswith(json.loads(data)["text"]))

    def test_a_forgotten_device_is_cut_off(self):
        server = self.start()
        board = self.board()
        server.settings["devices"] = {}                    # what "Forget all devices" does
        board.text(type="say", text="hello there")
        self.assertIn("Not paired", board.until("error")["message"])
        self.assertFalse(self.backend.asking.is_set())
        self.assertTrue(wait_for(lambda: not server._live))

    def test_bad_frames(self):
        self.start()
        for payload in (b"[" * 8000, b'{"type":"hello","token":"\\ud800"}', b"\xff\xfe", b"[]", b'"x"', b"{}"):
            with self.assertLogs("aiohttp", "ERROR") as logs:
                board = Board(self.port)
                board.sock.sendall(mask_frame(1, payload))
                try:
                    while board.frame()[0] != 8:
                        pass
                except ConnectionError:
                    pass
                board.sock.close()
                time.sleep(0.05)
                import logging
                logging.getLogger("aiohttp").error("marker")
            self.assertEqual(len(logs.output), 1, (payload[:20], logs.output[0][-300:]))
        self.board()                                       # and the server still works


class Pairing(Case):
    def test_other_kinds_of_digits_do_not_break_pairing(self):
        self.assertFalse(c.valid_code("\uff11\uff12\uff13\uff14\uff15\uff16"))
        server = self.start(devices={})
        strange = Board(self.port)
        strange.text(type="hello", code="\uff11\uff12\uff13\uff14\uff15\uff16", device="x")
        with self.assertRaises(ConnectionError):
            strange.until("pairing")
        strange.sock.close()
        self.assertEqual(server.submit_code("123456"), {"status": "waiting"})

    def test_pairing_works_when_the_settings_cannot_be_written(self):
        def locked(settings):
            raise PermissionError(13, "The process cannot access the file")
        server = self.start(save=locked, devices={})
        board = Board(self.port)
        board.text(type="hello", code="482913", device="board")
        board.until("pairing")
        self.assertEqual(server.submit_code("482913")["status"], "paired")
        board.sock.settimeout(30)
        self.assertTrue(board.until("welcome")["token"])
        board.sock.close()

    def test_pairing_does_not_undo_a_setting_changed_in_the_meantime(self):
        with tempfile.TemporaryDirectory() as folder, unittest.mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
            c.save_settings({"enabled": True, "remote_port": 3921})
            server = c.CompanionServer(Backend(), port=0)
            changed = c.load_settings()
            changed["remote_port"] = 4100                  # the network panel, with the phone path off: no restart
            c.save_settings(changed)
            server._issue_token("board")
            self.assertEqual(c.load_settings()["remote_port"], 4100)
            self.assertEqual(len(c.load_settings()["devices"]), 1)


class SettingsFile(unittest.TestCase):
    """Windows refuses to replace or open a file that a virus scanner has open; simulated here."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = unittest.mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name})
        patch.start()
        self.addCleanup(patch.stop)
        c.save_settings({"enabled": True, "devices": {"a": {"name": "n", "hash": "h"}}})

    def flaky(self, name, times):
        real, left = getattr(Path, name), [times]

        def sometimes(path, *args, **kw):
            if left[0]:
                left[0] -= 1
                raise PermissionError(13, "Access is denied")
            return real(path, *args, **kw)
        return unittest.mock.patch.object(Path, name, sometimes)

    def test_a_briefly_locked_file_is_still_saved(self):
        with self.flaky("replace", 2):
            c.save_settings({"enabled": False, "devices": {}})
        self.assertFalse(c.load_settings()["enabled"])

    def test_a_briefly_locked_file_does_not_look_empty(self):
        with self.flaky("read_text", 2):
            settings = c.load_settings()
        self.assertEqual(list(settings["devices"]), ["a"])      # an empty answer would be saved over the pairings

    def test_two_threads_saving_at_once(self):
        errors = []

        def work(n):
            try:
                for _ in range(15):
                    c.save_settings({"enabled": True, "devices": {str(n): {"name": "n", "hash": "h"}}})
            except Exception as error:
                errors.append(error)
        threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        self.assertTrue(c.load_settings()["enabled"])


if __name__ == "__main__":
    unittest.main()
