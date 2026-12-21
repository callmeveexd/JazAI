"""Tests for the helper endpoints the companion link uses (/transcribe and /synthesize)."""
import base64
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
import jazai_voice_helper as h  # noqa: E402
from app.core import voice_client as vc  # noqa: E402


class FakeAudio:
    def play(self, *a): pass
    def stop(self): pass
    def start_recording(self, *a): pass
    def stop_recording(self): return [0.0] * 16000


class FakeTTS:
    def create(self, text, voice):
        return [0.5, -0.5, 2.0, -2.0] * 25, 24000


class FakeSTT:
    heard = []

    def transcribe(self, data):
        FakeSTT.heard.append(len(data))
        return [" what time is it "], None


class Conversions(unittest.TestCase):
    def test_pcm_round_trip_and_clipping(self):
        pcm = h.to_pcm16([0.0, 0.5, -0.5, 3.0, -3.0])
        self.assertEqual(len(pcm), 10)
        back = list(h.from_pcm16(pcm))
        self.assertAlmostEqual(back[1], 0.5, places=3)
        self.assertAlmostEqual(back[3], 1.0, places=3)
        self.assertAlmostEqual(back[4], -1.0, places=3)

    def test_odd_byte_count_is_ignored(self):
        self.assertEqual(len(list(h.from_pcm16(b"\x00\x00\x01"))), 1)


class Engine(unittest.TestCase):
    def test_synthesize_does_not_play(self):
        audio = FakeAudio()
        played = []
        audio.play = lambda *a: played.append(1)
        engine = h.VoiceEngine(FakeTTS, FakeSTT, audio)
        rate, pcm = engine.synthesize("Hello there. How are you?")
        self.assertEqual(rate, 24000)
        self.assertEqual(len(pcm) % 2, 0)
        self.assertGreater(len(pcm), 0)
        self.assertEqual(played, [])
        self.assertIsNone(engine.synthesize("   "))


class Endpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = h.VoiceEngine(FakeTTS, FakeSTT, FakeAudio())
        cls.token = "t" * 40
        cls.port = 39111
        cls.server = h.serve(cls.engine, cls.token, cls.port)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close()

    def call(self, path, body):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=json.dumps(body).encode(), method="POST",
                                     headers={"Host": "127.0.0.1:%d" % self.port, "X-JazAI-Token": self.token})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read() or b"{}")

    def test_transcribe(self):
        pcm = b"\x00\x00" * 16000
        status, data = self.call("/transcribe", {"pcm": base64.b64encode(pcm).decode()})
        self.assertEqual((status, data["text"]), (200, "what time is it"))
        self.assertEqual(self.call("/transcribe", {"pcm": "!!not base64!!"})[0], 400)
        self.assertEqual(self.call("/transcribe", {})[0], 400)

    def test_transcribe_allows_audio_sized_bodies_but_others_stay_small(self):
        big = base64.b64encode(b"\x00\x00" * 480000).decode()          # 30 s
        self.assertEqual(self.call("/transcribe", {"pcm": big})[0], 200)
        too_big = base64.b64encode(b"\x00" * 4000000).decode()
        try:
            self.assertEqual(self.call("/transcribe", {"pcm": too_big})[0], 413)
        except (urllib.error.URLError, ConnectionError, OSError):
            pass        # the helper may hang up before reading an oversized body; that is also a refusal
        self.assertEqual(self.call("/speak", {"text": "x" * 20000})[0], 413)

    def test_synthesize(self):
        status, data = self.call("/synthesize", {"text": "Hello there."})
        self.assertEqual((status, data["rate"]), (200, 24000))
        self.assertGreater(len(base64.b64decode(data["pcm"])), 0)
        self.assertEqual(self.call("/synthesize", {"text": ""})[0], 400)

    def test_client_functions(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["LOCALAPPDATA"] = d
            (Path(d) / "JazAI" / "config").mkdir(parents=True)
            (Path(d) / "JazAI" / "config" / "voice.token").write_text(self.token)
            old = vc.BASE
            vc.BASE = "http://127.0.0.1:%d" % self.port
            try:
                self.assertEqual(vc.transcribe_pcm(b"\x00\x00" * 16000), "what time is it")
                rate, pcm = vc.synthesize("Hello there.")
                self.assertEqual(rate, 24000)
                self.assertGreater(len(pcm), 0)
            finally:
                vc.BASE = old


if __name__ == "__main__":
    unittest.main()
