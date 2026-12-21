import json
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "voice"))
import jazai_voice_helper as h  # noqa: E402


class FakeAudio:
    def __init__(self):
        self.played, self.rec_started = [], False

    def play(self, samples, rate, stop_event):
        self.played.append(len(samples))

    def stop(self):
        pass

    def start_recording(self, rate, seconds):
        self.rec_started = True

    def stop_recording(self):
        return [0.0] * 16000


class FakeTTS:
    def create(self, text, voice):
        return [0.0] * 100, 24000


class FakeSTT:
    def transcribe(self, data):
        return [" hello jazai "], None


def make_engine():
    return h.VoiceEngine(FakeTTS, FakeSTT, FakeAudio())


class Cleanup(unittest.TestCase):
    def test_clean(self):
        out = h.clean_for_speech("# Hi\n**bold** `x` [site](http://a.b) see https://c.d\n```py\nprint(1)\n```")
        self.assertNotIn("print", out)
        self.assertNotIn("http", out)
        self.assertIn("bold", out)
        self.assertIn("site", out)

    def test_split(self):
        text = "One. Two! " + "word " * 100
        chunks = h.split_sentences(text, 100)
        self.assertTrue(all(len(c) <= 100 for c in chunks))
        self.assertGreater(len(chunks), 2)


class Engine(unittest.TestCase):
    def test_speak_and_record(self):
        e = make_engine()
        self.assertEqual(e.speak("Hello there. How are you?"), 1)
        e.start_recording()
        with self.assertRaises(RuntimeError):
            e.start_recording()
        self.assertEqual(e.stop_recording(), "hello jazai")
        self.assertEqual(e.stop_recording(), "")

    def test_stop_prevents_speech(self):
        e = make_engine()
        e.audio.play = lambda s, r, ev: e.stop_speaking()
        self.assertEqual(e.speak("One. Two. Three."), 1)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = make_engine()
        cls.token = "t" * 40
        cls.port = 39110
        cls.server = h.serve(cls.engine, cls.token, cls.port)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, method="GET", body=None, headers=None, token=True):
        head = {"Host": "127.0.0.1:%d" % self.port}
        if token:
            head["X-JazAI-Token"] = self.token
        head.update(headers or {})
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=data, method=method, headers=head)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read() or b"{}")

    def test_health_open(self):
        self.assertEqual(self.call("/health", token=False)[0], 200)

    def test_token_required(self):
        self.assertEqual(self.call("/status", token=False)[0], 401)
        self.assertEqual(self.call("/status", headers={"X-JazAI-Token": "wrong"})[0], 401)
        self.assertEqual(self.call("/status")[0], 200)

    def test_origin_refused(self):
        self.assertEqual(self.call("/status", headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.call("/health", token=False, headers={"Origin": "http://evil.example"})[0], 403)

    def test_host_refused(self):
        self.assertEqual(self.call("/status", headers={"Host": "evil.example"})[0], 403)

    def test_speak_and_record_flow(self):
        self.assertEqual(self.call("/speak", "POST", {"text": "Hello."})[0], 200)
        time.sleep(0.2)
        self.assertEqual(self.engine.audio.played and 1, 1)
        self.assertEqual(self.call("/speak", "POST", {"text": ""})[0], 400)
        self.assertEqual(self.call("/record/start", "POST", {})[0], 200)
        self.assertEqual(self.call("/record/start", "POST", {})[0], 409)
        self.assertEqual(self.call("/record/stop", "POST", {})[1]["text"], "hello jazai")
        self.assertEqual(self.call("/stop", "POST", {})[0], 200)

    def test_big_body_and_unknown(self):
        self.assertEqual(self.call("/speak", "POST", {"text": "x" * 20000})[0], 413)
        self.assertEqual(self.call("/nope", "POST", {})[0], 404)


class Token(unittest.TestCase):
    def test_token_persisted(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c" / "voice.token"
            a = h.load_or_create_token(p)
            self.assertGreaterEqual(len(a), 32)
            self.assertEqual(a, h.load_or_create_token(p))


if __name__ == "__main__":
    unittest.main()
