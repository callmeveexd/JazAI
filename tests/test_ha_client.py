"""The Home Assistant integration's link to JazAI, tried against the real companion server."""
import asyncio
import importlib
import sys
import types
import unittest
from pathlib import Path

import aiohttp

from app.core import companion

folder = Path(__file__).resolve().parents[1] / "home-assistant" / "custom_components" / "jazai"
package = types.ModuleType("jazai_ha")
package.__path__ = [str(folder)]                # without running the integration, which needs Home Assistant
sys.modules["jazai_ha"] = package
client = importlib.import_module("jazai_ha.client")


class Backend(companion.Backend):
    def ask(self, text):
        return "heard " + text

    def synthesize(self, text):
        return None


class HomeAssistantLinkTests(unittest.TestCase):
    def test_pair_ask_and_forget(self):
        desk = companion.PairingDesk()
        server = companion.CompanionServer(Backend(), {"devices": {}, "remote": False, "lan": False}, desk,
                                           save=lambda s: None, port=0)
        self.assertTrue(server.start(), server.error)
        self.addCleanup(server.stop)
        port = server.bound[1]
        if not port:
            port = server._runner.addresses[0][1]

        async def run():
            async with aiohttp.ClientSession() as session:
                await client.check(session, "127.0.0.1", port)
                desk.expect("123456")
                token = await client.pair(session, "127.0.0.1", port, "123456")
                self.assertEqual(await client.ask(session, "127.0.0.1", port, token, "hello"), "heard hello")
                server.forget_devices()
                with self.assertRaises(client.NotPaired):
                    await client.ask(session, "127.0.0.1", port, token, "hello")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
