import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import companion as c

try:
    import aiohttp  # noqa: F401
    HAVE_AIOHTTP = True
except ImportError:
    HAVE_AIOHTTP = False


class FakeBackend(c.Backend):
    def __init__(self):
        self.asked, self.heard = [], []
        self.silent = False

    def assistant_name(self):
        return "Friday"

    def transcribe(self, pcm):
        self.heard.append(len(pcm))
        return "what time is it"

    def ask(self, text):
        self.asked.append(text)
        return "It is noon. Lunch time."

    def synthesize(self, text):
        return None if self.silent else (24000, b"\x01\x00" * 1000)


class Split(unittest.TestCase):
    def test_pieces(self):
        pieces = c.split_for_speech("One. Two! " + "word " * 120, 100)
        self.assertTrue(all(len(p) <= 100 for p in pieces))
        self.assertEqual(c.split_for_speech("  "), [])

    def test_code_format(self):
        self.assertTrue(c.valid_code("012345"))
        for bad in ("12345", "1234567", "12345a", "", None, 123456, "１２３４５６ "):
            self.assertFalse(c.valid_code(bad), bad)


class Desk(unittest.TestCase):
    def test_single_use_and_expiry(self):
        now = [1000.0]
        desk = c.PairingDesk(clock=lambda: now[0])
        desk.expect("123456")
        self.assertTrue(desk.take("123456"))
        self.assertFalse(desk.take("123456"))
        desk.expect("111111")
        now[0] += c.CODE_LIFETIME + 1
        self.assertFalse(desk.take("111111"))

    def test_bounded(self):
        desk = c.PairingDesk()
        for i in range(20):
            desk.expect("%06d" % i)
        self.assertLessEqual(len(desk._expected), 5)


class Settings(unittest.TestCase):
    def test_round_trip_and_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["LOCALAPPDATA"] = d
            self.assertEqual(c.load_settings(), {"enabled": False, "network": False, "devices": {}, "raz_jobs": True, "port": 3920, "remote": False, "remote_port": 3921})
            c.save_settings({"enabled": True, "network": True, "devices": {"a": {"name": "n", "hash": "h"}}})
            self.assertEqual(c.load_settings()["devices"]["a"]["hash"], "h")
            c.settings_file().write_text("garbage")
            self.assertFalse(c.load_settings()["enabled"])


def run(coro):
    return asyncio.run(coro)


@unittest.skipUnless(HAVE_AIOHTTP, "needs aiohttp (pip install -r requirements.txt)")
class Server(unittest.TestCase):
    def setUp(self):
        self.backend = FakeBackend()
        self.saved = []
        self.server = c.CompanionServer(self.backend, {"enabled": True, "network": False, "devices": {}},
                                        save=lambda s: self.saved.append(json.dumps(s)), port=0)
        self.assertTrue(self.server.start())
        self.port = self.server._runner.addresses[0][1]
        self.url = "http://127.0.0.1:%d/ws" % self.port

    def tearDown(self):
        self.server.stop()

    async def collect(self, ws, until, limit=40):
        got = []
        for _ in range(limit):
            msg = await asyncio.wait_for(ws.receive(), 10)
            if msg.type.name == "BINARY":
                got.append(msg.data)
            elif msg.type.name == "TEXT":
                got.append(json.loads(msg.data))
            else:
                got.append(msg.type.name)
                break
            if isinstance(got[-1], dict) and until(got[-1]):
                break
        return got

    async def pair(self, session, code="482913", name="board"):
        """Device-first pairing: the device shows `code`, then the user types it into JazAI."""
        ws = await session.ws_connect(self.url)
        await ws.send_str(json.dumps({"type": "hello", "code": code, "device": name}))
        waiting = await self.collect(ws, lambda m: m["type"] == "pairing")
        self.assertEqual(waiting[0]["state"], "waiting")
        result = await asyncio.to_thread(self.server.submit_code, code)
        welcome = await self.collect(ws, lambda m: m["type"] == "state")
        return ws, result, welcome

    def test_binds_to_this_computer_by_default(self):
        self.assertEqual(self.server.bound[0], "127.0.0.1")

    def test_device_shows_code_user_types_it(self):
        async def go():
            async with aiohttp.ClientSession() as s:
                ws, result, welcome = await self.pair(s)
                await ws.close()
                return result, welcome
        result, welcome = run(go())
        self.assertEqual(result["status"], "paired")
        self.assertEqual(result["device"], "board")
        welcome = [m for m in welcome if m["type"] == "welcome"][0]
        self.assertEqual(welcome["name"], "Friday")
        self.assertEqual(len(self.server.settings["devices"]), 1)
        self.assertNotIn(welcome["token"], self.saved[0])           # only the hash is stored

    def test_user_types_code_first_then_device_connects(self):
        self.assertEqual(self.server.submit_code("246810"), {"status": "waiting"})

        async def go():
            async with aiohttp.ClientSession() as s:
                async with s.ws_connect(self.url) as ws:
                    await ws.send_str(json.dumps({"type": "hello", "code": "246810", "device": "sim"}))
                    return await self.collect(ws, lambda m: m["type"] == "state")
        got = run(go())
        self.assertEqual(got[0]["type"], "welcome")
        self.assertIn("token", got[0])

    def test_wrong_code_does_not_pair(self):
        self.assertEqual(self.server.submit_code("12345")["status"], "invalid")
        self.assertEqual(self.server.submit_code("abcdef")["status"], "invalid")

        async def go():
            async with aiohttp.ClientSession() as s:
                async with s.ws_connect(self.url) as ws:
                    await ws.send_str(json.dumps({"type": "hello", "code": "111111", "device": "a"}))
                    await self.collect(ws, lambda m: m["type"] == "pairing")
                    return await asyncio.to_thread(self.server.submit_code, "222222")
        self.assertEqual(run(go())["status"], "waiting")      # typed code matched nothing; the device is not paired
        self.assertEqual(self.server.settings["devices"], {})

    def test_token_reconnect_and_say(self):
        async def go():
            async with aiohttp.ClientSession() as s:
                ws, _, welcome = await self.pair(s)
                token = [m for m in welcome if m["type"] == "welcome"][0]["token"]
                await ws.close()
                async with s.ws_connect(self.url) as ws2:
                    await ws2.send_str(json.dumps({"type": "hello", "token": token}))
                    first = await self.collect(ws2, lambda m: m["type"] == "state")
                    await ws2.send_str(json.dumps({"type": "say", "text": "hello there"}))
                    rest = await self.collect(ws2, lambda m: m["type"] == "speak_end", 60)
                    return first, rest
        first, rest = run(go())
        self.assertEqual(first[0]["type"], "welcome")
        self.assertNotIn("token", first[0])
        kinds = [m["type"] if isinstance(m, dict) else "audio" for m in rest]
        self.assertEqual(self.backend.asked, ["hello there"])
        for kind in ("transcript", "reply", "speak_start", "audio", "speak_end"):
            self.assertIn(kind, kinds)
        self.assertLess(kinds.index("speak_start"), kinds.index("audio"))
        self.assertLess(kinds.index("audio"), kinds.index("speak_end"))
        self.assertEqual([m for m in rest if isinstance(m, dict) and m["type"] == "speak_start"][0]["rate"], 24000)

    def test_listening_flow_transcribes_and_answers(self):
        self.backend.silent = True

        async def go():
            async with aiohttp.ClientSession() as s:
                ws, _, _ = await self.pair(s)
                await ws.send_str(json.dumps({"type": "listen_start"}))
                await ws.send_bytes(b"\x00\x00" * 16000)
                await ws.send_str(json.dumps({"type": "listen_end"}))
                got = await self.collect(ws, lambda m: m["type"] == "reply", 20)
                await ws.close()
                return got
        got = run(go())
        self.assertEqual(self.backend.heard, [32000])
        self.assertEqual(self.backend.asked, ["what time is it"])
        self.assertEqual([m for m in got if isinstance(m, dict) and m["type"] == "transcript"][0]["text"], "what time is it")

    def test_refusals(self):
        async def attempt(first, headers=None):
            async with aiohttp.ClientSession() as s:
                try:
                    async with s.ws_connect(self.url, headers=headers or {}) as ws:
                        if first is not None:
                            await ws.send_str(first)
                        msg = await asyncio.wait_for(ws.receive(), 10)
                        msg2 = await asyncio.wait_for(ws.receive(), 10)
                        return msg.data, msg2.type.name
                except aiohttp.WSServerHandshakeError as error:
                    return "handshake", error.status
        self.assertEqual(run(attempt(json.dumps({"type": "hello", "code": "123"})))[1], "CLOSE")      # not 6 digits
        self.assertEqual(run(attempt(json.dumps({"type": "hello", "token": "nope"})))[1], "CLOSE")
        self.assertEqual(run(attempt(json.dumps({"type": "say", "text": "x"})))[1], "CLOSE")
        self.assertEqual(run(attempt("not json"))[1], "CLOSE")
        self.assertEqual(run(attempt(None, {"Origin": "http://evil.example"})), ("handshake", 403))
        self.assertEqual(self.backend.asked, [])

    def test_only_a_few_devices_can_wait_to_pair(self):
        async def go():
            async with aiohttp.ClientSession() as s:
                sockets = []
                for i in range(c.MAX_PENDING):
                    ws = await s.ws_connect(self.url)
                    await ws.send_str(json.dumps({"type": "hello", "code": "10000%d" % i}))
                    await self.collect(ws, lambda m: m["type"] == "pairing")
                    sockets.append(ws)
                extra = await s.ws_connect(self.url)
                await extra.send_str(json.dumps({"type": "hello", "code": "999999"}))
                msg = await asyncio.wait_for(extra.receive(), 10)
                for ws in sockets:
                    await ws.close()
                return json.loads(msg.data)["type"]
        self.assertEqual(run(go()), "error")

    def test_device_that_gives_up_stops_waiting(self):
        async def go():
            async with aiohttp.ClientSession() as s:
                ws = await s.ws_connect(self.url)
                await ws.send_str(json.dumps({"type": "hello", "code": "135791"}))
                await self.collect(ws, lambda m: m["type"] == "pairing")
                await ws.close()
                for _ in range(50):
                    await asyncio.sleep(0.05)
                    if not self.server._pending:
                        return True
                return False
        self.assertTrue(run(go()))

    def test_pairing_wait_times_out(self):
        old = c.PAIR_WAIT
        c.PAIR_WAIT = 0.3
        try:
            async def go():
                async with aiohttp.ClientSession() as s:
                    ws = await s.ws_connect(self.url)
                    await ws.send_str(json.dumps({"type": "hello", "code": "555555"}))
                    return await self.collect(ws, lambda m: m["type"] == "error")
            got = run(go())
            self.assertEqual(got[-1 if got[-1] != "CLOSE" else -2]["type"], "error")
        finally:
            c.PAIR_WAIT = old

    def test_forget_devices(self):
        self.server.settings["devices"] = {"a": {"name": "x", "hash": "h"}}
        self.server.forget_devices()
        self.assertEqual(self.server.settings["devices"], {})

    def test_hello_timeout(self):
        old = c.HELLO_TIMEOUT
        c.HELLO_TIMEOUT = 0.3
        try:
            async def go():
                async with aiohttp.ClientSession() as s:
                    async with s.ws_connect(self.url) as ws:
                        msg = await asyncio.wait_for(ws.receive(), 5)
                        return msg.type.name
            self.assertIn(run(go()), ("CLOSE", "CLOSED"))
        finally:
            c.HELLO_TIMEOUT = old


class AppBackendTests(unittest.TestCase):
    def test_passes_through_and_survives_a_broken_name(self):
        class Voice:
            @staticmethod
            def transcribe_pcm(pcm): return "heard %d" % len(pcm)
            @staticmethod
            def synthesize(text): return (24000, b"ab")
        backend = c.AppBackend(lambda t: "re:" + t, lambda: 1 / 0, Voice)
        self.assertEqual(backend.assistant_name(), "JazAI")
        self.assertEqual(backend.ask("x"), "re:x")
        self.assertEqual(backend.transcribe(b"abcd"), "heard 4")
        self.assertEqual(backend.synthesize("x"), (24000, b"ab"))
        self.assertEqual(c.AppBackend(None, lambda: "Friday", Voice).assistant_name(), "Friday")


if __name__ == "__main__":
    unittest.main()
