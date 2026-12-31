import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from app.core import commands, home, home_actions as acts


def state(entity, value, **attributes):
    return {"entity_id": entity, "state": value, "attributes": attributes}


def house():
    return {s["entity_id"]: s for s in (
        state("light.kitchen", "on"), state("light.hall", "on"), state("light.porch", "unavailable"),
        state("lock.front_door", "locked"), state("cover.garage", "closed", device_class="garage"),
        state("switch.space_heater", "off"), state("switch.desk", "off"),
        state("climate.hall", "heat", temperature=19, min_temp=7, max_temp=30),
        state("alarm_control_panel.home", "armed_away", code_format="number"))}


NAMES = {"light.kitchen": "Kitchen Light", "light.hall": "Hall Light", "light.porch": "Porch Light",
         "lock.front_door": "Front Door Lock", "cover.garage": "Garage Door", "switch.space_heater": "Space Heater",
         "switch.desk": "Desk", "climate.hall": "Hall Thermostat", "alarm_control_panel.home": "Home Alarm"}
AFTER = {"turn_on": "on", "turn_off": "off", "lock": "locked", "unlock": "unlocked", "open_cover": "open", "close_cover": "closed"}


class Handler(BaseHTTPRequestHandler):
    states, posts, stuck = {}, [], False

    def reply(self, body):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        self.reply(list(self.states.values()))

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.posts.append((self.path, data))
        service = self.path.rsplit("/", 1)[1]
        if not self.stuck:
            entry = self.states[data["entity_id"]]
            if service == "set_temperature":
                entry["attributes"]["temperature"] = data["temperature"]
            else:
                entry["state"] = AFTER[service]
        self.reply([])

    def log_message(self, *args):
        pass


class Base(unittest.TestCase):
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
        Handler.states, Handler.posts, Handler.stuck = house(), [], False
        home.save(self.url, NAMES, "good")
        acts.save_control(set(NAMES), set())

    def parse(self, text):
        return acts.parse(text, NAMES, acts.load_control()["control"])

    def do(self, text):
        return acts.execute(acts.plan(self.parse(text)), pause=lambda _s: None)


class ActionTests(Base):
    def test_requests(self):
        for text, service, entity in (
                ("Turn off the kitchen light.", "turn_off", "light.kitchen"), ("turn the desk on", "turn_on", "switch.desk"),
                ("can you unlock the front door?", "unlock", "lock.front_door"), ("open the garage door", "open_cover", "cover.garage"),
                ("disarm the alarm", "alarm_disarm", "alarm_control_panel.home"), ("arm the alarm night", "alarm_arm_night", "alarm_control_panel.home"),
                ("set the thermostat to 21.5 degrees", "set_temperature", "climate.hall")):
            got = self.parse(text)
            self.assertEqual((got["service"], got["entities"]), (service, [entity]), text)
        self.assertEqual(self.parse("set the thermostat to 21.5")["value"], 21.5)
        for chat in ("don't unlock the front door", "did you lock the front door", "how do I open a garage door",
                     "turn on the charm", "open the pod bay doors", "stop the music", "set a timer to 5"):
            self.assertIsNone(self.parse(chat), chat)
        self.assertIn("nothing was changed", self.parse("unlock the front door right now")["problem"])

    def test_nothing_is_controllable_until_ticked_and_a_new_address_clears_it(self):
        acts.save_control(set(), set())
        self.assertIn("only read", self.parse("unlock the front door")["problem"])
        acts.save_control({"lock.front_door"}, set())
        home.save("http://other.local:8123", NAMES, "good")
        self.assertEqual(acts.load_control()["control"], set())

    def test_what_is_asked_every_time(self):
        def asks(entity, device_class=""):
            return acts.sensitive(entity, NAMES.get(entity, entity), device_class)
        for entity in ("lock.front_door", "climate.hall", "alarm_control_panel.home", "switch.space_heater", "scene.movie", "script.x"):
            self.assertTrue(asks(entity), entity)
        for device_class in ("garage", "gate", "door", ""):
            self.assertTrue(asks("cover.garage", device_class))
        self.assertFalse(asks("cover.office", "blind"))
        self.assertFalse(asks("light.kitchen") or asks("switch.desk"))
        self.assertTrue(acts.sensitive("switch.desk", "Desk", ask={"switch.desk"}))

    def test_changes_once_and_reports_the_real_state(self):
        self.assertEqual(self.do("unlock the front door"), "Front Door Lock is now unlocked.")
        self.assertEqual(Handler.posts, [("/api/services/lock/unlock", {"entity_id": "lock.front_door"})])
        self.assertEqual(self.do("set the thermostat to 21"), "Hall Thermostat is set to 21.")
        Handler.stuck = True
        self.assertEqual(self.do("close the garage door"), "Garage Door is now closed.")
        self.assertEqual(self.do("open the garage door"), "I sent it, but Garage Door says closed.")

    def test_refuses_what_it_should_not_do(self):
        with self.assertRaisesRegex(home.HomeError, "needs a code"):
            self.do("disarm the alarm")
        with self.assertRaisesRegex(home.HomeError, "cannot be set"):
            self.do("set the thermostat to 45")
        with self.assertRaisesRegex(home.HomeError, "not responding"):
            self.do("turn on the porch light")
        self.assertEqual(Handler.posts, [])
        steps = acts.plan(self.parse("unlock the front door"))
        acts.save_control(set(), set())                     # unticked while the question was open
        self.assertIn("nothing was sent", acts.execute(steps))
        self.assertEqual(Handler.posts, [])

    def test_no_answer_is_not_reported_as_done_or_sent_again(self):
        steps = acts.plan(self.parse("unlock the front door"))
        with mock.patch.object(acts, "_send", side_effect=TimeoutError) as send:
            self.assertIn("do not know whether", acts.execute(steps))
        self.assertEqual(send.call_count, 1)

    def test_the_question_names_the_device_and_a_rename_still_counts(self):
        Handler.states["switch.desk"]["attributes"]["friendly_name"] = "Garage Heater"
        step = acts.plan(self.parse("turn on the desk"))[0]
        self.assertTrue(step["sensitive"])
        self.assertIn("(switch.desk)", step["shown"])

    def test_a_two_setting_thermostat_is_explained_and_left_alone(self):
        Handler.states["climate.hall"]["attributes"].update(temperature=None, target_temp_low=18, target_temp_high=24)
        with self.assertRaisesRegex(home.HomeError, "low and a high"):
            acts.plan(acts.parse("set the hall thermostat to 21", NAMES, set(NAMES)))
        self.assertEqual(Handler.posts, [])

    def test_a_door_still_moving_is_said_to_be_moving(self):
        steps = acts.plan(acts.parse("open the garage door", NAMES, set(NAMES)))
        with mock.patch.dict(AFTER, {"open_cover": "opening"}):
            self.assertEqual(acts.execute(steps, pause=lambda _: None), "Garage Door is opening.")

    def test_all_lights(self):
        self.assertEqual(self.do("turn off all the lights"), "Hall Light is now off.\nKitchen Light is now off.")
        with self.assertRaisesRegex(home.HomeError, "Porch Light"):
            self.do("turn off the lights")


class WindowTests(Base):
    def setUp(self):
        super().setUp()
        try:
            from app.ui import chat_app
        except ImportError:
            self.skipTest("PySide6 is not installed")
        self.chat_app = chat_app

        class Fake:
            companion_asking, silent_next_reply, closing = None, False, False

            def __init__(self):
                self.said, self.hud = [], mock.Mock()
                self.to_device = []

            def say(self, who, color, text):
                self.said.append(text)

            def speak_reply(self, text):
                pass

            def companion_answer(self, future, text):
                self.to_device.append(text)

            def run_voice_task(self, function, done, failed):
                try:
                    value = function(None)
                except Exception as error:
                    failed(str(error))
                else:
                    done(value)

        Fake.save_approvals = chat_app.JazAIWindow.save_approvals
        self.window, self.asked = Fake(), []
        quiet = mock.patch.object(acts.time, "sleep", lambda _s: None)
        quiet.start()
        self.addCleanup(quiet.stop)

    def say(self, text, choice=True, device=False):
        box = self.chat_app.QMessageBox

        def question(*args):
            self.asked.append(args[2])
            return box.Yes if choice else box.No

        self.window.companion_asking = object() if device else None
        with mock.patch.object(box, "question", question):
            self.chat_app.JazAIWindow.handle_home_action(self.window, text, self.parse(text))
        return self.window.said[-1]

    def test_saying_no_changes_nothing(self):
        self.assertIn("nothing was changed", self.say("turn off the kitchen light", choice=False))
        self.assertEqual(Handler.posts, [])

    def test_lights_are_asked_once_locks_every_time(self):
        self.say("turn off the kitchen light")
        self.say("turn off the kitchen light")
        self.assertEqual(len(self.asked), 1)
        self.say("unlock the front door")
        self.say("unlock the front door")
        self.assertEqual(len(self.asked), 3)
        self.assertNotIn("\\n", self.asked[-1])               # real line breaks, not the two characters
        self.assertIn("\nJazAI will:\n  UNLOCK Front Door Lock", self.asked[-1])
        self.assertFalse(any("lock.front_door" in key for key in commands.load_approved()))
        self.assertEqual(len(acts.recent()), 4)

    def test_a_companion_device_cannot_open_anything(self):
        for text in ("unlock the front door", "open the garage door", "set the thermostat to 20"):
            self.assertIn("on the PC", self.say(text, device=True))
        self.assertEqual((Handler.posts, self.asked), ([], []))

    def test_a_device_is_answered_before_the_question_waits(self):
        box = self.chat_app.QMessageBox

        def question(*args):
            self.assertEqual(len(self.window.to_device), 1)          # the device already has its answer
            self.assertIn("asking on the PC", self.window.to_device[0])
            return box.Yes

        self.window.companion_asking = object()
        with mock.patch.object(box, "question", question):
            self.chat_app.JazAIWindow.handle_home_action(self.window, "turn off the desk", self.parse("turn off the desk"))
        self.assertEqual(len(self.window.to_device), 1)
        self.assertEqual(self.window.said[-1], "Desk is now off.")

    def test_an_old_question_does_nothing(self):
        with mock.patch.object(self.chat_app.time, "monotonic", side_effect=[0, 120]):
            self.assertIn("too long", self.say("unlock the front door"))
        self.assertEqual(Handler.posts, [])
        self.assertFalse(self.window.home_action_busy)

    def test_control_window(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from app.ui.home_control_dialog import HomeControlDialog
        app = QApplication.instance() or QApplication([])
        acts.save_control(set(), set())
        dialog = HomeControlDialog(None)
        self.assertEqual(dialog._ticked(1), set())
        row = [entity for _n, entity in dialog.rows].index("lock.front_door")
        dialog.table.item(row, 1).setCheckState(Qt.Checked)
        self.assertIn("lock.front_door", dialog._ticked(2))
        self.assertNotIn("cover.garage", dialog._ticked(2))     # blinds must not be forced to ask every time
        dialog.save()
        self.assertEqual(acts.load_control()["ask"], set())
        self.assertEqual(acts.load_control()["control"], {"lock.front_door"})


if __name__ == "__main__":
    unittest.main()
