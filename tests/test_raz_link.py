"""The open line between the PC and a Raz: finding, proving, jobs, held memories and each device's own choices."""
import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "raz"))

import aiohttp  # noqa: E402

from app.core import companion, companion_discovery, helper_link, subtasks  # noqa: E402
from jazai_raz import brain, config, find_pc, held, link, purpose  # noqa: E402


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def until(check, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.03)
    return False


class Pc(companion.Backend):
    def __init__(self):
        self.memories, self.keep = [], True

    def ask(self, text):
        return "pc: " + text

    def keep_memories(self, items, device):
        if self.keep:
            self.memories.append((device, [i["text"] for i in items]))
        return self.keep


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        for patch in (mock.patch.dict(os.environ, {"JAZAI_RAZ_DATA": tmp.name + "/raz", "LOCALAPPDATA": tmp.name + "/pc"}),
                      mock.patch.object(link, "RETRY", (0.1,))):
            patch.start()
            self.addCleanup(patch.stop)
        self.pc, self.port, self.token = Pc(), free_port(), "t" * 40
        self.server = self.start_pc(self.port)

    def start_pc(self, port, token="t" * 40):
        server = companion.CompanionServer(self.pc, settings={"devices": {"a": {"name": "Raz", "hash": companion.hash_token(token)}},
                                                              "network": False}, save=lambda s: None, port=port)
        self.assertTrue(server.start(), server.error)
        self.addCleanup(server.stop)
        return server

    def raz(self, uses, answer="from raz", look=None, **settings):
        s = config.load()
        s.update({"uses": uses, "pc_token": self.token, "pc_host": "127.0.0.1", "pc_port": self.port, "name": "Shelf"}, **settings)
        config.save(s)
        self.posts = []

        def post(address, json, timeout):
            self.posts.append(json)
            if isinstance(answer, threading.Event):
                answer.wait(20)
            return mock.Mock(raise_for_status=lambda: None, json=lambda: {"message": {"content": answer if isinstance(answer, str) else "late"}})

        async def nobody():
            return []

        self.mind = brain.Brain(post=post)
        line = link.Line(self.mind, look=look or nobody, memory_every=0.1)
        loop = asyncio.new_event_loop()
        thread = threading.Thread(target=loop.run_forever, daemon=True)
        thread.start()
        task = asyncio.run_coroutine_threadsafe(line.run(), loop)

        def stop():
            task.cancel()
            time.sleep(0.1)
            loop.call_soon_threadsafe(loop.stop)
            thread.join(5)

        self.addCleanup(stop)
        return line


class Jobs(Base):
    def test_a_sub_task_runs_on_raz(self):
        self.raz(["jobs"])
        self.assertTrue(until(self.server.helpers.ready))
        self.assertEqual(self.server.helpers.names(), ["Shelf"])
        self.assertEqual(self.server.run_job("be brief", "say hi", 10), "from raz")
        self.assertEqual([m["content"] for m in self.posts[0]["messages"]], ["be brief", "say hi"])

    def test_a_whole_split_job_is_done_by_raz_and_none_of_it_here(self):
        self.raz(["jobs"], answer="1. one\n2. two")
        self.assertTrue(until(self.server.helpers.ready))
        local = mock.Mock()
        steps, answer = subtasks.run("job", helper_link.either(lambda: self.server, local))
        self.assertEqual((steps, answer), (["one", "two"], "1. one\n2. two"))
        local.assert_not_called()

    def test_long_answers_come_through_whole(self):
        self.raz(["jobs"], answer="\u00e9" * 30000)
        self.assertTrue(until(self.server.helpers.ready))
        self.assertEqual(len(self.server.run_job("i", "r", 10)), 30000)

    def test_a_raz_without_that_purpose_gets_no_work(self):
        line = self.raz(["home"])
        self.assertTrue(until(lambda: line.connected and self.server.helpers.names()))
        self.assertFalse(self.server.helpers.ready())
        with self.assertRaises(helper_link.NoHelper):
            self.server.run_job("i", "r", 5)
        self.assertEqual(self.posts, [])

    def test_when_raz_drops_out_the_pc_does_it(self):
        busy = threading.Event()
        self.addCleanup(busy.set)
        line = self.raz(["jobs"], answer=busy)
        self.assertTrue(until(self.server.helpers.ready))
        notes, got = [], []
        ask = helper_link.either(lambda: self.server, lambda i, r: "pc did " + r, note=notes.append)
        worker = threading.Thread(target=lambda: got.append(ask("i", "r")))
        worker.start()
        self.assertTrue(until(lambda: self.posts))
        self.server._loop.call_soon_threadsafe(lambda: [asyncio.ensure_future(ws.close()) for ws in list(self.server._sockets)])
        worker.join(10)
        self.assertEqual(got, ["pc did r"])
        self.assertIn("This PC carries on", notes[0])
        self.assertIsNotNone(line)

    def test_a_board_cannot_pass_for_a_raz(self):
        async def board():
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect("ws://127.0.0.1:%d/ws" % self.port) as ws:
                    await ws.send_json({"type": "hello", "token": self.token})
                    await ws.receive()
                    await ws.receive()
                    await ws.send_json({"type": "memories", "id": "1", "items": [{"text": "x"}]})
                    await ws.send_json({"type": "job_done", "id": "1", "text": "x"})
                    await ws.send_json({"type": "ping"})
                    return (await ws.receive_json())["type"]

        self.assertEqual(asyncio.run(board()), "pong")
        self.assertEqual(self.pc.memories, [])

    def test_new_choices_reach_the_pc_without_a_restart(self):
        with mock.patch.object(link.asyncio, "sleep", side_effect=self.quick_sleep):
            self.raz(["home"])
            self.assertTrue(until(self.server.helpers.names))
            s = config.load()
            s["uses"] = ["jobs"]
            config.save(s)
            self.assertTrue(until(self.server.helpers.ready))

    real_sleep = staticmethod(asyncio.sleep)

    async def quick_sleep(self, seconds, *rest):
        await self.real_sleep(min(seconds, 0.1))


class Memories(Base):
    def test_held_until_the_pc_has_them(self):
        self.pc.keep = False
        self.server.stop()
        line = self.raz(["home", "memory"])
        self.assertEqual(self.mind.ask("I moved to Oslo"), "from raz")
        self.assertEqual(held.count(), 1)
        self.server = self.start_pc(self.port)
        self.assertTrue(until(lambda: line.connected))
        time.sleep(0.4)
        self.assertEqual(held.count(), 1)                # conversation saving is off on the PC
        self.pc.keep = True
        self.assertTrue(until(lambda: held.count() == 0))
        self.assertEqual(self.pc.memories, [("Shelf", ["I moved to Oslo"])])

    def test_nothing_is_kept_without_that_purpose(self):
        self.server.stop()
        self.raz(["home"])
        self.mind.ask("a secret")
        self.assertEqual(held.count(), 0)

    def test_without_home_base_raz_does_not_answer_alone(self):
        self.server.stop()
        self.raz(["jobs"])
        with self.assertRaisesRegex(RuntimeError, "switched off"):
            self.mind.ask("hello")

    def test_only_believable_times_and_texts(self):
        now = 1767312000.0
        items = [{"text": " a ", "when": now - 50}, {"text": "b", "when": 5}, {"text": "c", "when": now + 9999},
                 {"text": "d", "when": float("nan")}, {"text": "e", "when": True}, {"text": ""}, {"text": 5}, "x", None]
        self.assertEqual([(m["text"], m["when"]) for m in helper_link.clean_memories(items, now)],
                         [("a", now - 50), ("b", now), ("c", now), ("d", now), ("e", now)])
        self.assertEqual(helper_link.clean_memories("no"), [])


class Finding(Base):
    def test_it_follows_the_pc_to_a_new_address(self):
        other = free_port()
        self.start_pc(other)

        async def look():
            return [("127.0.0.1", other)]

        line = self.raz(["jobs"], look=look, pc_port=free_port())
        self.assertTrue(until(lambda: line.connected))
        self.assertEqual(config.load()["pc_port"], other)

    def test_a_stranger_never_gets_the_token(self):
        stranger = free_port()
        other = self.start_pc(stranger, token="z" * 40)

        async def look():
            return [("127.0.0.1", stranger)]

        seen = []
        other._token_ok = lambda token: seen.append(token) or False
        line = self.raz(["jobs"], look=look, pc_port=free_port())
        time.sleep(0.8)
        self.assertFalse(line.connected)
        self.assertEqual(seen, [])

    def test_a_proof_is_only_good_for_the_address_it_came_from(self):
        h = companion.hash_token("t")
        self.assertNotEqual(helper_link.proof(h, "n", "192.168.1.2"), helper_link.proof(h, "n", "192.168.1.3"))
        self.assertEqual(helper_link.proof(h, "n", "::ffff:192.168.1.2"), helper_link.proof(h, "n", "192.168.1.2"))

    def test_the_network_question_finds_a_pc_and_not_another_raz(self):
        udp = free_port(socket.SOCK_DGRAM)
        self.server.stop()
        self.server = companion.CompanionServer(self.pc, settings={"devices": {}, "network": True}, save=lambda s: None, port=self.port)
        self.server.discovery_port = udp
        self.assertTrue(self.server.start(), self.server.error)
        self.addCleanup(self.server.stop)
        here = lambda: (set(), ["127.0.0.1"])
        self.assertEqual(asyncio.run(find_pc.look(0.5, udp, here)), [("127.0.0.1", self.port)])
        self.pc.role = "raz"
        self.assertEqual(asyncio.run(find_pc.look(0.5, udp, here)), [])

    def test_every_network_is_asked(self):
        out = json.dumps([{"addr_info": [{"local": "127.0.0.1"}]},
                          {"addr_info": [{"local": "192.168.1.9", "broadcast": "192.168.1.255"}]},
                          {"addr_info": [{"local": "169.254.3.4", "broadcast": "169.254.255.255"}]}])
        own, everybody = find_pc.networks(lambda *a, **k: mock.Mock(stdout=out))
        self.assertIn("169.254.3.4", own)
        self.assertEqual(everybody, ["192.168.1.255", "169.254.255.255"])

    def test_an_unpaired_raz_shows_a_code_and_pairs(self):
        self.server.settings["devices"] = {}

        async def look():
            return [("127.0.0.1", self.port)]

        line = self.raz(["jobs"], look=look, pc_token="", pc_host="")
        self.assertTrue(until(lambda: line.code))
        self.assertTrue(until(lambda: self.server.submit_code(line.code)["status"] == "paired"))
        self.assertTrue(until(self.server.helpers.ready))

    def test_a_pairing_made_by_the_imager_works_while_jazai_runs(self):
        server = companion.CompanionServer(self.pc, settings=companion.load_settings(), port=free_port())
        self.assertFalse(server._token_ok("i" * 40))
        saved = companion.load_settings()
        saved["devices"]["new"] = {"name": "Card", "hash": companion.hash_token("i" * 40)}
        companion.save_settings(saved)
        self.assertTrue(server._token_ok("i" * 40))
        server._issue_token("board")
        self.assertEqual(len(companion.load_settings()["devices"]), 2)


class Choices(unittest.TestCase):
    def test_what_does_not_work_yet_cannot_be_chosen(self):
        self.assertEqual(purpose.working(purpose.USES, ["face", "memory", "jobs", "nonsense"]), ["jobs", "memory"])
        self.assertFalse(purpose.available("companion"))
        self.assertTrue(purpose.available("everything"))
        self.assertEqual(purpose.purpose_of(["memory", "home"]), "home")
        self.assertEqual(purpose.purpose_of(["memory"]), "custom")

    def test_the_cards_choices(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"JAZAI_RAZ_DATA": tmp}):
            s = config.take_setup({"v": 1, "name": "Shelf\n", "uses": ["jobs", "x"], "links": ["usb"], "model": "a b; rm", "pc_token": "k" * 43})
            self.assertEqual((s["name"], s["uses"], s["links"], s["pc_token"]), ("Shelf", ["jobs"], ["usb"], "k" * 43))
            self.assertNotEqual(s["model"], "a b; rm")
            self.assertEqual(config.load()["uses"], ["jobs"])
            for bad in ([], {}, {"v": 2}):
                with self.assertRaises(ValueError):
                    config.take_setup(bad)

    def test_an_old_raz_keeps_doing_what_it_did(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"JAZAI_RAZ_DATA": tmp}):
            Path(tmp, "raz.json").write_text('{"pc_token": "abc", "web_key": "k"}')
            self.assertEqual(config.load()["uses"], ["home"])


class InTheApp(unittest.TestCase):
    def test_sub_tasks_go_to_raz_only_when_allowed_and_connected(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from app.ui.chat_app import JazAIWindow
        except ImportError:
            self.skipTest("PySide6 is not installed")
        helpers = mock.Mock(ready=lambda: True)
        server = mock.Mock(helpers=helpers, settings={"raz_jobs": True})
        self.assertIs(JazAIWindow.raz_for_jobs(mock.Mock(companion_server=server)), server)
        server.settings["raz_jobs"] = False
        self.assertIsNone(JazAIWindow.raz_for_jobs(mock.Mock(companion_server=server)))
        server.settings["raz_jobs"], helpers.ready = True, lambda: False
        self.assertIsNone(JazAIWindow.raz_for_jobs(mock.Mock(companion_server=server)))
        self.assertIsNone(JazAIWindow.raz_for_jobs(mock.Mock(companion_server=None)))

    def test_memories_from_raz_are_dated_and_respect_the_lock(self):
        try:
            from app.core.engine import JazAIEngine
        except ImportError:
            self.skipTest("the memory client is not installed")
        engine = object.__new__(JazAIEngine)
        engine.memory, engine.bank_id, engine.initialize_memory_bank = mock.Mock(), "b", lambda: None
        engine.observation_enabled = False
        items = [{"text": "I moved to Oslo", "when": 1767312000.0}]
        self.assertFalse(engine.remember_from(items, "Shelf"))
        engine.memory.retain.assert_not_called()
        engine.observation_enabled = True
        self.assertTrue(engine.remember_from(items, "Shelf"))
        sent = engine.memory.retain.call_args.kwargs
        self.assertIn("said on the shelf: I moved to Oslo", sent["content"])
        self.assertEqual(sent["timestamp"].timestamp(), 1767312000.0)
        engine.memory.retain.side_effect = OSError("down")
        self.assertFalse(engine.remember_from(items, "Shelf"))


if __name__ == "__main__":
    unittest.main()
