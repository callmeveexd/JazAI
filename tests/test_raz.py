import asyncio
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "raz"))

from app.core import companion  # noqa: E402
from jazai_raz import brain, config, pclink, web  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakePc(companion.Backend):
    def __init__(self):
        self.asked = []

    def transcribe(self, pcm16):
        return "what time is it"

    def ask(self, text):
        self.asked.append(text)
        return "Answer to %s. A second sentence." % text

    def synthesize(self, text):
        return 24000, b"\1\2" * 100


class WithAPc(unittest.TestCase):
    def setUp(self):
        self.pc = FakePc()
        self.port = free_port()
        self.server = companion.CompanionServer(self.pc, settings={"devices": {}, "network": False}, save=lambda s: None, port=self.port)
        self.assertTrue(self.server.start(), self.server.error)
        self.addCleanup(self.server.stop)

    def pair(self):
        typed = lambda code: threading.Timer(0.3, self.server.submit_code, (code,)).start()
        return asyncio.run(pclink.pair("127.0.0.1", self.port, typed))

    def settings(self, token):
        return lambda: {"pc_host": "127.0.0.1", "pc_port": self.port, "pc_token": token, "model": "m"}

    def test_pairs_like_a_board_and_gets_answers_and_speech(self):
        token = self.pair()
        mind = brain.Brain(load=self.settings(token))
        reply = mind.ask("hello")
        self.assertEqual(reply, "Answer to hello. A second sentence.")
        self.assertEqual(mind.last_source, "pc")
        rate, sound = mind.synthesize("Answer to hello.")
        self.assertEqual(rate, 24000)
        self.assertGreater(len(sound), 0)
        self.assertIsNone(mind.synthesize("A second sentence."))

    def test_voice_goes_to_the_pc_once(self):
        mind = brain.Brain(load=self.settings(self.pair()))
        heard = mind.transcribe(b"\0\0" * 16000)
        self.assertEqual(heard, "what time is it")
        self.assertIn("what time is it", mind.ask(heard))
        self.assertEqual(self.pc.asked, ["what time is it"])

    def test_pc_off_uses_the_pi_and_keeps_the_talk(self):
        sent = []

        def post(address, json, timeout):
            sent.append(json)
            return mock.Mock(raise_for_status=lambda: None, json=lambda: {"message": {"content": "from the pi"}})

        token = self.pair()
        self.server.stop()
        mind = brain.Brain(load=self.settings(token), post=post)
        self.assertEqual(mind.ask("one"), "from the pi")
        mind.ask("two")
        self.assertEqual((mind.last_source, sent[0]["model"], len(sent[1]["messages"])), ("pi", "m", 4))
        with self.assertRaisesRegex(RuntimeError, "PC to be on"):
            mind.transcribe(b"\0\0" * 16000)

    def test_a_half_done_request_is_not_asked_again_on_the_pi(self):
        link = mock.Mock(say=mock.Mock(side_effect=pclink.PcError("cut off")))
        post = mock.Mock()
        mind = brain.Brain(load=self.settings("t"), link=mock.Mock(say=link.say), post=post)
        with self.assertRaises(pclink.PcError):
            mind.ask("open notepad")
        post.assert_not_called()

    def test_a_wrong_token_counts_as_no_pc(self):
        with self.assertRaises(pclink.PcOffline):
            pclink.say("127.0.0.1", self.port, "wrong", "hi")
        self.assertEqual(self.pc.asked, [])


class HangsUp(unittest.TestCase):
    def test_a_pc_that_hangs_up_before_the_question_counts_as_off(self):
        ws = mock.MagicMock()

        async def nothing(*args, **kwargs):
            return None

        async def closed():
            return mock.Mock(type=pclink.aiohttp.WSMsgType.CLOSED)

        ws.send_str, ws.receive = nothing, closed
        session = mock.MagicMock()
        session.__aenter__.return_value = session
        session.ws_connect.return_value.__aenter__.return_value = ws
        with mock.patch.object(pclink.aiohttp, "ClientSession", return_value=session):
            with self.assertRaises(pclink.PcOffline):
                pclink.say("127.0.0.1", 3920, "token", "hi")


class Settings(unittest.TestCase):
    def test_model_follows_the_memory(self):
        self.assertEqual((config.default_model(3.7), config.default_model(7.8)), ("qwen3.5:0.8b", "qwen3.5:2b"))

    def test_key_is_made_once_and_the_file_is_private(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"JAZAI_RAZ_DATA": tmp}):
            key = config.web_key(config.load())
            self.assertEqual(config.web_key(config.load()), key)
            if sys.platform != "win32":
                self.assertEqual(config.config_file().stat().st_mode & 0o777, 0o600)

    def test_address_only(self):
        for bad in ("a/b", "x@y", "", "h?x", "a b"):
            with self.assertRaises(ValueError):
                pclink.url(bad, 3920)


class WebPage(unittest.TestCase):
    def setUp(self):
        mind = mock.Mock(last_source="pi")
        mind.ask = lambda text: "you said " + text
        load = lambda: {"web_key": "secret-key", "pc_token": "", "model": "m"}
        self.page = web.Page(mind, None, load=load)
        self.port = free_port()
        self.loop = asyncio.new_event_loop()
        thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        thread.start()
        self.task = asyncio.run_coroutine_threadsafe(web.serve(self.page, self.port, "127.0.0.1"), self.loop)
        self.url = "http://127.0.0.1:%d" % self.port
        self.web = requests.Session()
        self.web.trust_env = False
        for _ in range(100):
            try:
                self.web.get(self.url, timeout=1)
                break
            except requests.ConnectionError:
                threading.Event().wait(0.05)

        def stop():
            self.task.cancel()
            self.loop.call_soon_threadsafe(self.loop.stop)
            thread.join(5)

        self.addCleanup(stop)

    def post(self, path, body, **headers):
        return self.web.post(self.url + path, json=body, headers=headers, timeout=10)

    def test_locked_until_the_key_is_given(self):
        self.assertEqual(self.post("/api/ask", {"text": "hi"}).status_code, 401)
        self.assertEqual(self.post("/login", {"key": "nope"}).status_code, 401)
        self.assertEqual(self.post("/login", {"key": "secret-key"}).status_code, 200)
        self.assertEqual(self.post("/api/ask", {"text": "hi"}).json(), {"reply": "you said hi", "source": "pi"})
        self.assertEqual(self.web.get(self.url + "/api/status", timeout=10).json()["pc"], "none")

    def test_other_web_pages_are_refused(self):
        self.post("/login", {"key": "secret-key"})
        self.assertEqual(self.post("/api/ask", {"text": "hi"}, Origin="http://evil.example").status_code, 403)
        self.assertEqual(self.web.post(self.url + "/api/ask", data={"text": "hi"}, timeout=10).status_code, 403)
        self.assertEqual(self.web.get(self.url, headers={"Host": "evil.example"}, timeout=10).status_code, 421)

    def test_five_wrong_keys_lock_the_address(self):
        for _ in range(5):
            self.post("/login", {"key": "x"})
        self.assertEqual(self.post("/login", {"key": "secret-key"}).status_code, 429)


if __name__ == "__main__":
    unittest.main()
