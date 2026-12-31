import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from app.core import home

STATES = [
    {"entity_id": "binary_sensor.front_door", "state": "off", "attributes": {"friendly_name": "Front Door", "device_class": "door"}},
    {"entity_id": "lock.front_door", "state": "locked", "attributes": {"friendly_name": "Front Door Lock"}},
    {"entity_id": "light.kitchen", "state": "on", "attributes": {"friendly_name": "Kitchen Light"}},
    {"entity_id": "light.hall", "state": "unavailable", "attributes": {"friendly_name": "Hall Light"}},
    {"entity_id": "sensor.living_room_temperature", "state": "21.5", "attributes": {"friendly_name": "Living Room Temperature", "unit_of_measurement": "°C"}},
    {"entity_id": "light.bedroom", "state": "on", "attributes": {"friendly_name": "Bedroom Light"}},
    {"entity_id": "camera.porch", "state": "idle", "attributes": {}},
]
TICKED = {e: n for e, n in home.readable(STATES) if e != "light.bedroom"}


class Handler(BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        self.seen.append((self.command, self.path, self.headers.get("Authorization")))
        if self.path.startswith("/moved"):
            self.send_response(302)
            self.send_header("Location", "/api/states")
            self.end_headers()
            return
        good = self.headers.get("Authorization") == "Bearer good"
        self.send_response(200 if good else 401)
        self.end_headers()
        self.wfile.write(json.dumps(STATES).encode() if good else b"no")

    def log_message(self, *args):
        pass


class HomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name})
        env.start()
        self.addCleanup(env.stop)
        Handler.seen.clear()

    def ask(self, question):
        request = home.parse(question, TICKED)
        return None if request is None else home.answer(request, TICKED, STATES)

    def test_questions(self):
        self.assertEqual(self.ask("Is the front door closed?"), "Front Door is closed.\nFront Door Lock is locked.")
        self.assertEqual(self.ask("what's the temperature in the living room"), "Living Room Temperature is 21.5 °C.")
        self.assertEqual(self.ask("hey jazai is the kitchen light on"), "Kitchen Light is on.")
        self.assertEqual(self.ask("are any lights on?"), "Lights on: Kitchen Light. I could not read: Hall Light.")
        self.assertIn("I could not read: Hall Light", self.ask("are all the lights off"))
        self.assertIn("Kitchen Light is on.", self.ask("home status"))
        self.assertNotIn("Bedroom", self.ask("home status"))

    def test_ordinary_chat_and_unticked_devices_are_left_alone(self):
        for text in ("is the bedroom light on", "what's the weather", "is python open source", "turn on the kitchen light",
                     "what is a door", "are the shops open"):
            self.assertIsNone(self.ask(text), text)
        self.assertIsNone(home.parse("is the front door closed", {}))

    def test_addresses(self):
        self.assertEqual(home.clean_url("homeassistant.local:8123/lovelace"), "http://homeassistant.local:8123")
        self.assertEqual(home.clean_url("https://x.ui.nabu.casa/"), "https://x.ui.nabu.casa")
        for bad in ("http://example.com", "ftp://ha.local", "http://user:pw@ha.local", "http://8.8.8.8", ""):
            with self.assertRaises(home.HomeError, msg=bad):
                home.clean_url(bad)

    def test_reads_only_with_the_token_for_that_address(self):
        home.save(self.url, TICKED, "good")
        self.assertIn("Kitchen Light is on", home.respond(home.parse("is the kitchen light on", TICKED)))
        self.assertEqual({(m, p) for m, p, _ in Handler.seen}, {("GET", "/api/states")})
        with self.assertRaises(home.HomeError):
            home.save("http://other.local:8123", TICKED)          # the saved token does not follow
        self.assertEqual(home.load()["url"], self.url)
        with self.assertRaisesRegex(home.HomeError, "refused"):
            home.fetch_states(self.url, "bad")
        home.forget()
        self.assertEqual(home.load(), {"url": "", "entities": {}})
        self.assertEqual(home.load_token(self.url), "")

    def test_a_redirect_is_not_followed(self):
        with mock.patch.object(home, "clean_url", lambda url: url):
            with self.assertRaisesRegex(home.HomeError, "302"):
                home.fetch_states(self.url + "/moved", "good")
        self.assertEqual(len(Handler.seen), 1)

    def test_window_asks_off_the_screen_thread_and_answers(self):
        try:
            from app.ui import chat_app
        except ImportError:
            self.skipTest("PySide6 is not installed")
        home.save(self.url, TICKED, "good")

        class Fake:
            companion_asking, silent_next_reply = None, False

            def __init__(self):
                self.said, self.hud = [], mock.Mock()

            def say(self, who, color, text):
                self.said.append((who, text))

            def speak_reply(self, text):
                pass

            def run_voice_task(self, function, done, failed):
                try:
                    done(function(None))
                except Exception as error:
                    failed(str(error))

        window = Fake()
        chat_app.JazAIWindow.handle_home(window, "q", home.parse("is the kitchen light on", TICKED))
        self.assertEqual(window.said[-1], ("JazAI", "Kitchen Light is on."))

    def test_settings_window_connects_ticks_and_saves(self):
        try:
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QApplication
            from app.ui.home_dialog import HomeDialog
        except ImportError:
            self.skipTest("PySide6 is not installed")
        app = QApplication.instance() or QApplication([])

        def run_now(function, done, failed):
            try:
                done(function(None))
            except Exception as error:
                failed(str(error))

        dialog = HomeDialog(None, run_now)
        dialog.url.setText(self.url)
        dialog.token.setText("good")
        dialog.connect_home()
        self.assertEqual(dialog.devices.count(), 6)            # the camera is not offered
        self.assertEqual(dialog.chosen(), {})                  # nothing is ticked for you
        for i in range(dialog.devices.count()):
            if "light.kitchen" in dialog.devices.item(i).text():
                dialog.devices.item(i).setCheckState(Qt.Checked)
        dialog.save()
        self.assertEqual(home.load(), {"url": self.url, "entities": {"light.kitchen": "Kitchen Light"}})
        again = HomeDialog(None, run_now)
        self.assertEqual((again.token.text(), again.chosen()), ("", {"light.kitchen": "Kitchen Light"}))


if __name__ == "__main__":
    unittest.main()
