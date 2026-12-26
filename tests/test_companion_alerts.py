import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import companion as c

try:
    import aiohttp
    HAVE_AIOHTTP = True
except ImportError:
    HAVE_AIOHTTP = False


class Backend(c.Backend):
    def ask(self, text):
        return "You are welcome."

    def transcribe(self, pcm):
        return "thanks"


def run(coro):
    return asyncio.run(coro)


class Thanks(unittest.TestCase):
    def test_rule(self):
        for yes in ("thanks", "Thank you so much", "ok thx", "Cheers!", "that was a good job", "Well done"):
            self.assertTrue(c.THANKS.search(yes), yes)
        for no in ("what is thanksgiving", "tell me about banks", "thinking", "", "no thank-you card"):
            self.assertFalse(c.THANKS.search(no), no)


@unittest.skipUnless(HAVE_AIOHTTP, "aiohttp is not installed")
class Alerts(unittest.TestCase):
    def setUp(self):
        self.server = c.CompanionServer(Backend(), {"enabled": True, "network": False, "devices": {}},
                                        save=lambda s: None, port=0)
        self.assertTrue(self.server.start())
        self.url = "http://127.0.0.1:%d/ws" % self.server._runner.addresses[0][1]

    def tearDown(self):
        self.server.stop()

    async def collect(self, ws, until, limit=40):
        got = []
        for _ in range(limit):
            msg = await asyncio.wait_for(ws.receive(), 10)
            if msg.type.name == "TEXT":
                got.append(json.loads(msg.data))
            elif msg.type.name == "BINARY":
                got.append(b"audio")
            else:
                break
            if isinstance(got[-1], dict) and until(got[-1]):
                break
        return got

    async def paired(self, session):
        ws = await session.ws_connect(self.url)
        await ws.send_str(json.dumps({"type": "hello", "code": "482913", "device": "board"}))
        await self.collect(ws, lambda m: m["type"] == "pairing")
        await asyncio.to_thread(self.server.submit_code, "482913")
        await self.collect(ws, lambda m: m["type"] == "state")
        return ws

    def test_no_devices_means_nothing_to_send(self):
        self.assertFalse(self.server.alert("Take the bins out"))

    def test_alert_reaches_a_paired_device_and_is_tidied(self):
        async def go():
            async with aiohttp.ClientSession() as s:
                ws = await self.paired(s)
                self.assertTrue(await asyncio.to_thread(self.server.alert, "  Take\nthe   bins out  " + "x" * 200))
                got = await self.collect(ws, lambda m: m["type"] == "alert")
                await ws.close()
                return got
        got = run(go())
        self.assertEqual(got[-1]["type"], "alert")
        self.assertLessEqual(len(got[-1]["text"]), c.ALERT_CHARS)
        self.assertNotIn("\n", got[-1]["text"])
        self.assertTrue(got[-1]["text"].startswith("Take the bins out"))

    def test_a_device_that_left_is_not_sent_to(self):
        async def go():
            async with aiohttp.ClientSession() as s:
                ws = await self.paired(s)
                await ws.close()
                await asyncio.sleep(0.3)
        run(go())
        self.assertFalse(self.server.alert("anyone there"))

    def test_saying_thanks_makes_the_device_smile(self):
        async def go():
            async with aiohttp.ClientSession() as s:
                ws = await self.paired(s)
                await ws.send_str(json.dumps({"type": "say", "text": "thanks a lot"}))
                got = await self.collect(ws, lambda m: m["type"] == "happy", 60)
                await ws.send_str(json.dumps({"type": "say", "text": "what time is it"}))
                more = await self.collect(ws, lambda m: m["type"] == "state" and m["value"] == "idle", 60)
                await ws.close()
                return got, more
        got, more = run(go())
        self.assertEqual(got[-1]["type"], "happy")
        self.assertNotIn("happy", [m["type"] for m in more if isinstance(m, dict)])


if __name__ == "__main__":
    unittest.main()
