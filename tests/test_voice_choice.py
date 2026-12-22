import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "voice")); sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from app.core import voice_client as vc  # noqa: E402
import jazai_voice_helper as h  # noqa: E402
from test_voice_helper import FakeAudio, FakeSTT  # noqa: E402


class Spy:
    """A fake speech engine that remembers which voice it was asked for."""
    def __init__(self):
        self.voices = []

    def create(self, text, voice):
        self.voices.append(voice)
        return [0.0] * 100, 24000


def engine_with_spy():
    spy = Spy()
    return h.VoiceEngine(lambda: spy, FakeSTT, FakeAudio()), spy


class Catalog(unittest.TestCase):
    def test_helper_and_app_lists_are_identical(self):
        self.assertEqual(h.VOICES, vc.VOICES)
        self.assertEqual(h.DEFAULT_VOICE, vc.DEFAULT_VOICE)

    def test_emma_is_first_and_default(self):
        self.assertEqual(h.VOICES[0][0], "bf_emma")
        self.assertEqual(h.DEFAULT_VOICE, "bf_emma")
        self.assertIn("(default)", vc.voice_label("bf_emma"))
        self.assertNotIn("(default)", vc.voice_label("bf_alice"))

    def test_only_english_voices_and_no_duplicates(self):
        ids = [v[0] for v in h.VOICES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 28)
        for vid, name, accent, gender in h.VOICES:
            self.assertRegex(vid, r"^(af|am|bf|bm)_[a-z]+$")
            self.assertIn(accent, ("British", "American"))
            self.assertIn(gender, ("woman", "man"))
            self.assertEqual(name.lower(), vid.split("_")[1])

    def test_valid_voice_rejects_odd_values(self):
        for bad in (None, "", "zf_xiaoxiao", "bf_emma ", "../bf_emma", 7, ["bf_emma"]):
            self.assertFalse(h.valid_voice(bad), repr(bad))
            self.assertFalse(vc.valid_voice(bad), repr(bad))


class Engine(unittest.TestCase):
    def test_default_voice_is_used(self):
        engine, spy = engine_with_spy()
        engine.speak("Hello there.")
        self.assertEqual(set(spy.voices), {"bf_emma"})

    def test_set_voice_changes_speech_and_synthesis(self):
        engine, spy = engine_with_spy()
        engine.set_voice("am_adam")
        engine.speak("Hello there.")
        engine.synthesize("And for the device.")
        self.assertEqual(set(spy.voices), {"am_adam"})

    def test_preview_voice_does_not_change_the_current_one(self):
        engine, spy = engine_with_spy()
        engine.speak("Preview.", "af_bella")
        self.assertEqual(spy.voices, ["af_bella"])
        self.assertEqual(engine.voice, "bf_emma")

    def test_bad_voice_names_are_refused_or_ignored(self):
        engine, spy = engine_with_spy()
        with self.assertRaises(ValueError):
            engine.set_voice("nope")
        engine.speak("Hello.", "nope")
        self.assertEqual(set(spy.voices), {"bf_emma"})


class Settings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old
        self.tmp.cleanup()

    def test_defaults(self):
        self.assertEqual(vc.load_settings(), {"speak_replies": False, "voice": "bf_emma"})

    def test_saving_one_key_keeps_the_other(self):
        vc.save_settings({"voice": "bm_george"})
        vc.save_settings({"speak_replies": True})
        self.assertEqual(vc.load_settings(), {"speak_replies": True, "voice": "bm_george"})

    def test_an_old_settings_file_without_a_voice_means_emma(self):
        vc.settings_file().parent.mkdir(parents=True)
        vc.settings_file().write_text(json.dumps({"speak_replies": True}))
        self.assertEqual(vc.load_settings(), {"speak_replies": True, "voice": "bf_emma"})

    def test_a_bad_saved_voice_falls_back_to_emma(self):
        vc.settings_file().parent.mkdir(parents=True)
        vc.settings_file().write_text(json.dumps({"voice": "evil"}))
        self.assertEqual(vc.load_settings()["voice"], "bf_emma")
        vc.save_settings({"voice": "evil"})
        self.assertEqual(vc.load_settings()["voice"], "bf_emma")

    def test_the_helper_is_started_with_the_chosen_voice(self):
        vc.save_settings({"voice": "af_nova"})
        seen = {}
        original = vc.subprocess.Popen, vc.available, vc.installed
        try:
            vc.subprocess.Popen = lambda cmd, **kw: seen.setdefault("cmd", cmd) or object()
            vc.available = lambda: False
            vc.installed = lambda: True
            vc.start_helper(wait=0)
        finally:
            vc.subprocess.Popen, vc.available, vc.installed = original
        self.assertEqual(seen["cmd"][-2:], ["--voice", "af_nova"])


class Server(unittest.TestCase):
    PORT = 39127

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.token = h.load_or_create_token(Path(self.tmp.name) / "voice.token")
        self.engine, self.spy = engine_with_spy()
        self.server = h.serve(self.engine, self.token, self.PORT)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.tmp.cleanup()

    def call(self, method, path, body=None):
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (self.PORT, path), method=method,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"X-JazAI-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_list_and_switch(self):
        status, data = self.call("GET", "/voices")
        self.assertEqual((status, data["current"], len(data["voices"])), (200, "bf_emma", 28))
        self.assertEqual(self.call("POST", "/voice", {"voice": "bm_lewis"}), (200, {"voice": "bm_lewis"}))
        self.assertEqual(self.call("GET", "/voices")[1]["current"], "bm_lewis")

    def test_unknown_voice_is_a_400_and_changes_nothing(self):
        self.assertEqual(self.call("POST", "/voice", {"voice": "x"})[0], 400)
        self.assertEqual(self.call("POST", "/voice", {})[0], 400)
        self.assertEqual(self.call("POST", "/speak", {"text": "Hi.", "voice": "x"})[0], 400)
        self.assertEqual(self.engine.voice, "bf_emma")

    def test_speak_with_a_preview_voice(self):
        self.assertEqual(self.call("POST", "/speak", {"text": "Hi.", "voice": "af_sky"})[0], 200)
        for _ in range(50):
            if self.spy.voices:
                break
            threading.Event().wait(0.05)
        self.assertEqual(self.spy.voices, ["af_sky"])
        self.assertEqual(self.engine.voice, "bf_emma")

    def test_the_new_endpoints_need_the_token(self):
        request = urllib.request.Request("http://127.0.0.1:%d/voices" % self.PORT)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 401)

    def test_client_set_voice_and_speak_against_the_real_helper(self):
        old_base, old_dir = vc.BASE, os.environ.get("LOCALAPPDATA")
        vc.BASE = "http://127.0.0.1:%d" % self.PORT
        os.environ["LOCALAPPDATA"] = self.tmp.name
        try:
            vc.token_file().parent.mkdir(parents=True, exist_ok=True)
            vc.token_file().write_text(self.token)
            vc.set_voice("am_echo")
            self.assertEqual(self.engine.voice, "am_echo")
            with self.assertRaises(vc.VoiceError):
                vc.set_voice("nope")
        finally:
            vc.BASE = old_base
            if old_dir is None:
                os.environ.pop("LOCALAPPDATA", None)
            else:
                os.environ["LOCALAPPDATA"] = old_dir


try:
    from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
    from app.ui import chat_app
except Exception:
    chat_app = None


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class SettingsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old
        self.tmp.cleanup()

    def build(self, ready):
        calls = []

        class Fake:
            voice_ready = ready

            def run_voice_task(self, function, on_done=None, on_fail=None):
                try:
                    result = function(None)
                except Exception as error:  # the real worker reports it to on_fail
                    if on_fail:
                        on_fail(error)
                    return
                if on_done:
                    on_done(result)

        fake = Fake()
        box = QWidget()
        fake.box = box   # keep the window alive, or Qt deletes the controls
        layout = QVBoxLayout(box)
        original = vc.set_voice, vc.speak
        vc.set_voice = lambda voice: calls.append(("set", voice))
        vc.speak = lambda text, voice=None: calls.append(("speak", voice))
        chat_app.JazAIWindow.add_voice_controls(fake, layout)
        return fake, calls, original

    def test_dropdown_defaults_to_emma_and_saves_a_choice(self):
        fake, calls, original = self.build(ready=True)
        try:
            self.assertEqual(fake.voice_choice.currentData(), "bf_emma")
            self.assertEqual(fake.voice_choice.count(), 28)
            self.assertTrue(fake.voice_preview_button.isEnabled())
            fake.voice_choice.setCurrentIndex(fake.voice_choice.findData("am_michael"))
            self.assertEqual(vc.load_settings()["voice"], "am_michael")
            self.assertIn(("set", "am_michael"), calls)
            fake.voice_preview_button.click()
            self.assertIn(("speak", "am_michael"), calls)
        finally:
            vc.set_voice, vc.speak = original

    def test_without_voice_the_choice_is_saved_but_nothing_is_called(self):
        fake, calls, original = self.build(ready=False)
        try:
            self.assertFalse(fake.voice_preview_button.isEnabled())
            fake.voice_choice.setCurrentIndex(fake.voice_choice.findData("bf_lily"))
            self.assertEqual(vc.load_settings()["voice"], "bf_lily")
            self.assertEqual(calls, [])
        finally:
            vc.set_voice, vc.speak = original


if __name__ == "__main__":
    unittest.main()
