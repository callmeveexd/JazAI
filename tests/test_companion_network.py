import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import companion as c  # noqa: E402
from app.core import companion_net as net  # noqa: E402
from app.core import companion_ui as ui  # noqa: E402

try:
    import aiohttp
    HAVE_AIOHTTP = True
except ImportError:
    HAVE_AIOHTTP = False


class Voice(unittest.TestCase):
    def test_spoken_phrases(self):
        yes = {
            "hey jaz open settings": "settings", "Hey Jazz, open the settings.": "settings", "open settings": "settings",
            "hey jaz settings": "settings", "Friday show settings please": "settings", "ok jas open the device settings": "settings",
            "hey jaz close settings": "close", "hey jaz go back": "close", "hey friday done": "close", "close settings": "close",
        }
        for text, action in yes.items():
            got = ui.parse(text, ["Friday"])
            self.assertIsNotNone(got, text)
            self.assertEqual(got["action"], action, text)

    def test_everything_else_goes_to_the_assistant(self):
        for text in ("", "settings", "go back", "done", "what are my settings", "open settings and delete everything",
                     "how do I open the settings on my phone", "open the settings app", "hey jaz what time is it",
                     "hey jaz open settings " + "now " * 10, "jazz up my playlist", "open notepad", "close the door"):
            self.assertIsNone(ui.parse(text, ["Friday"]), text)

    def test_only_fixed_words_come_out(self):
        got = ui.parse("hey jaz open settings", [])
        self.assertEqual(set(got), {"action", "reply"})
        self.assertIn(got["action"], ("settings", "close"))


class Net(unittest.TestCase):
    def test_ports(self):
        for good in (1024, 3920, "3921", 65535, " 8080 "):
            self.assertIsNotNone(net.valid_port(good), good)
        for bad in (0, 80, 1023, 65536, -1, "abc", None, 3.5, "", "1e3"):
            self.assertIsNone(net.valid_port(bad), bad)

    def test_classify_and_describe(self):
        self.assertEqual(net.classify("192.168.137.1"), "hotspot")
        self.assertEqual(net.classify("192.168.1.20"), "lan")
        self.assertEqual(net.classify("10.0.0.5"), "lan")
        self.assertEqual(net.classify("100.101.102.103"), "tailnet")
        self.assertEqual(net.classify("8.8.8.8"), "other")
        self.assertEqual(net.classify("127.0.0.1"), "other")
        self.assertEqual(net.classify("not an address"), "other")
        rows = net.describe_addresses(["100.64.0.2", "192.168.137.1", "192.168.1.9"])
        self.assertEqual([a for a, _ in rows], ["192.168.1.9", "192.168.137.1", "100.64.0.2"])

    def test_local_addresses_filters(self):
        fake = lambda host, port, family: [(2, 1, 6, "", ("192.168.1.9", 0)), (2, 1, 6, "", ("127.0.0.1", 0)),
                                           (2, 1, 6, "", ("169.254.3.3", 0)), (2, 1, 6, "", ("192.168.1.9", 0))]
        found = net.local_addresses(resolver=fake, hostname=lambda: "pc")
        self.assertIn("192.168.1.9", found)
        self.assertEqual(found.count("192.168.1.9"), 1)
        self.assertNotIn("127.0.0.1", found)
        self.assertNotIn("169.254.3.3", found)

    def test_local_addresses_survives_errors(self):
        def boom(*a, **k):
            raise OSError("no network")
        self.assertIsInstance(net.local_addresses(resolver=boom, hostname=lambda: "pc"), list)

    def test_tailscale_status(self):
        good = json.dumps({"BackendState": "Running", "Self": {"DNSName": "pc.tail1234.ts.net.", "TailscaleIPs": ["100.1.2.3", "fd7a::1"]}})
        run = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=good, stderr="")
        status = net.tailscale_status(run=run, exe="tailscale")
        self.assertTrue(status["installed"] and status["running"])
        self.assertEqual(status["name"], "pc.tail1234.ts.net")
        self.assertEqual(status["ips"], ["100.1.2.3"])
        stopped = json.dumps({"BackendState": "Stopped"})
        status = net.tailscale_status(run=lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=stopped, stderr=""), exe="tailscale")
        self.assertFalse(status["running"])
        self.assertIn("not connected", status["note"])
        status = net.tailscale_status(run=lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="garbage", stderr=""), exe="tailscale")
        self.assertTrue(status["installed"] and not status["running"])
        def timeout(*a, **k):
            raise subprocess.TimeoutExpired("x", 1)
        self.assertFalse(net.tailscale_status(run=timeout, exe="tailscale")["running"])
        self.assertFalse(net.tailscale_status(exe=None)["installed"])

    def test_tailscale_names_outside_the_windows_code_page(self):
        # On Windows the default is cp1252, where byte 0x9D (in a curly quote) cannot be decoded; subprocess then fails with IndexError
        code = "import sys; sys.stdout.buffer.write('{\"BackendState\": \"Running\", \"Peer\": \"Vee\u201d\"}'.encode('utf-8'))"

        def run(cmd, **k):
            k.pop("creationflags", None)
            if k.pop("text", False):
                k.setdefault("encoding", "cp1252")
            try:
                return subprocess.run([sys.executable, "-c", code], **k)
            except UnicodeDecodeError:
                raise IndexError("list index out of range")
        self.assertTrue(net.tailscale_status(run=run, exe="tailscale", timeout=30)["running"])

    def test_the_only_program_it_runs_is_a_local_status_query(self):
        seen = []
        net.tailscale_status(run=lambda cmd, **k: seen.append(cmd) or subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr=""), exe="/x/tailscale")
        self.assertEqual(seen, [["/x/tailscale", "status", "--json"]])

    def test_funnel_commands_are_text_only(self):
        cmds = net.funnel_commands(3921)
        self.assertEqual(cmds["on"], "tailscale funnel --bg 3921")
        self.assertEqual(cmds["off"], "tailscale funnel reset")


class Settings(unittest.TestCase):
    def test_new_settings_round_trip_and_bad_values(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["LOCALAPPDATA"] = d
            os.environ["XDG_DATA_HOME"] = d
            s = c.load_settings()
            self.assertEqual((s["port"], s["remote"], s["remote_port"]), (3920, False, 3921))
            c.save_settings({"enabled": True, "network": True, "devices": {}, "port": 4000, "remote": True, "remote_port": 4001})
            s = c.load_settings()
            self.assertEqual((s["port"], s["remote"], s["remote_port"]), (4000, True, 4001))
            c.settings_file().write_text(json.dumps({"port": 80, "remote_port": "x", "remote": "yes"}))
            s = c.load_settings()
            self.assertEqual((s["port"], s["remote_port"]), (3920, 3921))
            c.settings_file().write_text(json.dumps({"port": 5000, "remote_port": 5000}))
            s = c.load_settings()
            self.assertNotEqual(s["port"], s["remote_port"])
            c.save_settings({"port": 99, "remote_port": 70000})          # garbage is not written
            self.assertEqual((c.load_settings()["port"], c.load_settings()["remote_port"]), (3920, 3921))

    def test_saving_old_style_settings_keeps_working(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["LOCALAPPDATA"] = d
            os.environ["XDG_DATA_HOME"] = d
            c.save_settings({"enabled": True, "network": False, "devices": {"a": {"name": "n", "hash": "h"}}})
            self.assertEqual(c.load_settings()["devices"]["a"]["hash"], "h")
            self.assertEqual(c.load_settings()["port"], 3920)


class Guard(unittest.TestCase):
    def test_locks_after_repeated_failures_then_opens(self):
        now = [1000.0]
        guard = c.RemoteGuard(clock=lambda: now[0])
        for _ in range(c.REMOTE_MAX_FAILS - 1):
            guard.fail()
        self.assertFalse(guard.locked())
        guard.fail()
        self.assertTrue(guard.locked())
        now[0] += c.REMOTE_LOCK - 1
        self.assertTrue(guard.locked())
        now[0] += 2
        self.assertFalse(guard.locked())

    def test_slow_failures_do_not_add_up(self):
        now = [0.0]
        guard = c.RemoteGuard(clock=lambda: now[0])
        for _ in range(20):
            guard.fail()
            now[0] += c.REMOTE_FAIL_WINDOW + 1
        self.assertFalse(guard.locked())


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Backend(c.Backend):
    def __init__(self, heard="what time is it"):
        self.asked, self.heard_text = [], heard

    def assistant_name(self):
        return "Friday"

    def transcribe(self, pcm):
        return self.heard_text

    def ask(self, text):
        self.asked.append(text)
        return "It is noon."

    def synthesize(self, text):
        return (24000, b"\x01\x00" * 500)


def run(coro):
    return asyncio.run(coro)


async def collect(ws, until, limit=60):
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


@unittest.skipUnless(HAVE_AIOHTTP, "needs aiohttp")
class Server(unittest.TestCase):
    def start(self, **settings):
        base = {"enabled": True, "network": False, "devices": {}, "port": 3920, "remote": False, "remote_port": 3921}
        base.update(settings)
        self.backend = Backend()
        self.server = c.CompanionServer(self.backend, base, save=lambda s: None, port=0, remote_port=0)
        self.assertTrue(self.server.start())
        self.addCleanup(self.server.stop)
        self.url = "http://127.0.0.1:%d/ws" % self.server._runner.addresses[0][1]
        if self.server._remote_runner is not None:
            self.remote_url = "http://127.0.0.1:%d/ws" % self.server._remote_runner.addresses[0][1]

    async def pair(self, session, code="482913"):
        ws = await session.ws_connect(self.url)
        await ws.send_str(json.dumps({"type": "hello", "code": code, "device": "board"}))
        await collect(ws, lambda m: m["type"] == "pairing")
        await asyncio.to_thread(self.server.submit_code, code)
        got = await collect(ws, lambda m: m["type"] == "state")
        token = [m for m in got if isinstance(m, dict) and m["type"] == "welcome"][0]["token"]
        return ws, token

    def test_voice_phrase_opens_settings_without_the_ai(self):
        self.start()

        async def go():
            async with aiohttp.ClientSession() as s:
                ws, _ = await self.pair(s)
                await ws.send_str(json.dumps({"type": "say", "text": "hey jaz open settings"}))
                got = await collect(ws, lambda m: m["type"] == "state" and m["value"] == "idle" and True, 30)
                got += await collect(ws, lambda m: m["type"] == "state" and m["value"] == "idle", 30) if not any(
                    isinstance(m, dict) and m["type"] == "ui" for m in got) else []
                await ws.close()
                return got
        got = run(go())
        kinds = [m["type"] for m in got if isinstance(m, dict)]
        self.assertIn("ui", kinds)
        ui_msg = [m for m in got if isinstance(m, dict) and m["type"] == "ui"][0]
        self.assertEqual(ui_msg, {"type": "ui", "action": "settings"})
        self.assertEqual(self.backend.asked, [])

    def test_spoken_request_through_the_microphone_path(self):
        self.start()
        self.backend.heard_text = "Hey Jaz, close settings"

        async def go():
            async with aiohttp.ClientSession() as s:
                ws, _ = await self.pair(s)
                await ws.send_str(json.dumps({"type": "listen_start"}))
                await collect(ws, lambda m: m["type"] == "state" and m["value"] == "listening")
                await ws.send_bytes(b"\x00\x01" * 16000)
                await ws.send_str(json.dumps({"type": "listen_end"}))
                got = await collect(ws, lambda m: m["type"] == "ui", 40)
                await ws.close()
                return got
        got = run(go())
        self.assertEqual(got[-1], {"type": "ui", "action": "close"})
        self.assertEqual(self.backend.asked, [])

    def test_other_requests_still_go_to_the_assistant(self):
        self.start()

        async def go():
            async with aiohttp.ClientSession() as s:
                ws, _ = await self.pair(s)
                await ws.send_str(json.dumps({"type": "say", "text": "what are my settings"}))
                got = await collect(ws, lambda m: m["type"] == "reply", 30)
                await ws.close()
                return got
        got = run(go())
        self.assertNotIn("ui", [m["type"] for m in got if isinstance(m, dict)])
        self.assertEqual(self.backend.asked, ["what are my settings"])

    def test_remote_listener_is_off_by_default(self):
        self.start()
        self.assertIsNone(self.server.remote_bound)
        self.assertIsNone(self.server._remote_runner)

    def test_the_port_comes_from_settings(self):
        port = free_port()
        server = c.CompanionServer(Backend(), {"enabled": True, "network": False, "devices": {}, "port": port}, save=lambda s: None)
        self.assertTrue(server.start())
        try:
            self.assertEqual(server.bound, ("127.0.0.1", port))
        finally:
            server.stop()

    def test_a_tunnel_pointed_at_the_local_port_is_refused(self):
        self.start()

        async def go():
            async with aiohttp.ClientSession() as s:
                results = []
                for header in ("X-Forwarded-For", "Forwarded", "X-Real-Ip", "Via", "Tailscale-Funnel-Request"):
                    try:
                        await s.ws_connect(self.url, headers={header: "1.2.3.4"})
                        results.append(200)
                    except aiohttp.WSServerHandshakeError as error:
                        results.append(error.status)
                return results
        self.assertEqual(run(go()), [403] * 5)

    def test_remote_needs_a_token_and_never_pairs(self):
        self.start(remote=True)
        self.assertIsNotNone(self.server.remote_bound)

        async def go():
            async with aiohttp.ClientSession() as s:
                ws, token = await self.pair(s)               # paired on the local port
                await ws.close()
                # a new pairing over the internet is refused
                bad = await s.ws_connect(self.remote_url)
                await bad.send_str(json.dumps({"type": "hello", "code": "111111", "device": "stranger"}))
                refused = await collect(bad, lambda m: False, 5)
                # a paired board's token works
                good = await s.ws_connect(self.remote_url)
                await good.send_str(json.dumps({"type": "hello", "token": token, "device": "board"}))
                welcome = await collect(good, lambda m: m["type"] == "state", 5)
                await good.close()
                return refused, welcome
        refused, welcome = run(go())
        self.assertEqual(refused[0]["type"], "error")
        self.assertIn("Not paired", refused[0]["message"])
        self.assertEqual([m["type"] for m in welcome if isinstance(m, dict)][0], "welcome")
        self.assertEqual(len(self.server.settings["devices"]), 1)         # the stranger was not added

    def test_remote_locks_after_wrong_tokens(self):
        self.start(remote=True)

        async def go():
            async with aiohttp.ClientSession() as s:
                for _ in range(c.REMOTE_MAX_FAILS):
                    ws = await s.ws_connect(self.remote_url)
                    await ws.send_str(json.dumps({"type": "hello", "token": "wrong", "device": "x"}))
                    await collect(ws, lambda m: False, 5)
                try:
                    await s.ws_connect(self.remote_url)
                    return 200
                except aiohttp.WSServerHandshakeError as error:
                    return error.status
        self.assertEqual(run(go()), 403)

    def test_web_pages_are_refused_on_the_remote_port_too(self):
        self.start(remote=True)

        async def go():
            async with aiohttp.ClientSession() as s:
                try:
                    await s.ws_connect(self.remote_url, headers={"Origin": "https://evil.example"})
                    return 200
                except aiohttp.WSServerHandshakeError as error:
                    return error.status
        self.assertEqual(run(go()), 403)

    def test_remote_listener_only_listens_on_this_computer(self):
        self.start(remote=True, network=True)
        self.assertEqual(self.server.remote_bound[0], "127.0.0.1")
        self.assertEqual(self.server.bound[0], "0.0.0.0")


if __name__ == "__main__":
    unittest.main()
