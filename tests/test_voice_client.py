import os, sys, tempfile, threading, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "voice")); sys.path.insert(0, str(Path(__file__).parent))
from app.core import voice_client as vc
import jazai_voice_helper as h
from test_voice_helper import make_engine


class Client(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LOCALAPPDATA"] = self.tmp.name
        vc.BASE = "http://127.0.0.1:39111"         # never the helper of a JazAI that is open on this PC

    def tearDown(self):
        self.tmp.cleanup()

    def test_settings_roundtrip(self):
        self.assertFalse(vc.load_settings()["speak_replies"])
        vc.save_settings({"speak_replies": True})
        self.assertTrue(vc.load_settings()["speak_replies"])
        vc.settings_file().write_text("garbage")
        self.assertFalse(vc.load_settings()["speak_replies"])

    def test_not_set_up(self):
        self.assertFalse(vc.installed())
        self.assertFalse(vc.start_helper())
        with self.assertRaises(vc.VoiceError):
            vc.speak("hi")

    def test_against_real_helper(self):
        vc.BASE = "http://127.0.0.1:39111"
        token = h.load_or_create_token(vc.token_file())
        engine = make_engine()
        server = h.serve(engine, token, 39111)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            self.assertTrue(vc.available())
            vc.speak("Hello.")
            vc.stop_speaking()
            vc.start_listening()
            self.assertEqual(vc.stop_listening(), "hello jazai")
            vc.token_file().write_text("x" * 40)
            with self.assertRaises(vc.VoiceError):
                vc.speak("nope")
        finally:
            server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()
