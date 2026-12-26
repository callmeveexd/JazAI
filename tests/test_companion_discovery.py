import asyncio
import socket
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import companion as c  # noqa: E402
from app.core import companion_discovery as d  # noqa: E402

import importlib.util  # noqa: E402

HAVE_AIOHTTP = importlib.util.find_spec("aiohttp") is not None


class Rules(unittest.TestCase):
    def test_only_the_exact_question_is_answered(self):
        self.assertEqual(d.answer_for(b"JAZAI-DISCOVER 1", 3920), b"JAZAI-HERE 1 3920")
        self.assertEqual(d.answer_for(b"JAZAI-DISCOVER 1", 4001), b"JAZAI-HERE 1 4001")
        for bad in (b"", b"JAZAI-DISCOVER 2", b"jazai-discover 1", b"JAZAI-DISCOVER 1\n", b"JAZAI-DISCOVER 1 ", b"hello", b"x" * 500):
            self.assertIsNone(d.answer_for(bad, 3920), bad)

    def test_the_answer_is_not_bigger_than_the_question(self):
        self.assertLessEqual(len(d.answer_for(d.REQUEST, 65535)), len(d.REQUEST) + 2)

    def test_only_the_local_network_gets_answers(self):
        for good in ("192.168.1.5", "10.1.2.3", "172.16.0.9", "169.254.3.4", "127.0.0.1", "::ffff:192.168.1.5", "fe80::1"):
            self.assertTrue(d.local_source(good), good)
        for bad in ("8.8.8.8", "100.101.102.103", "93.184.216.34", "2001:4860:4860::8888", "nonsense", ""):
            self.assertFalse(d.local_source(bad), bad)

    def test_answers_are_rate_limited(self):
        now = [0.0]
        sent = []

        class T:
            def sendto(self, data, addr):
                sent.append((data, addr))
        r = d.Responder(lambda: 3920, clock=lambda: now[0])
        r.connection_made(T())
        for i in range(50):
            r.datagram_received(d.REQUEST, ("192.168.1.%d" % (i % 200 + 1), 5000))
        self.assertEqual(len(sent), d.MAX_ANSWERS)
        now[0] = d.WINDOW + 1                            # the window passes: answering resumes
        r.datagram_received(d.REQUEST, ("192.168.1.9", 5000))
        self.assertEqual(len(sent), d.MAX_ANSWERS + 1)

    def test_the_internet_is_never_answered(self):
        sent = []

        class T:
            def sendto(self, data, addr):
                sent.append(addr)
        r = d.Responder(lambda: 3920)
        r.connection_made(T())
        r.datagram_received(d.REQUEST, ("8.8.8.8", 5000))
        r.datagram_received(b"junk", ("192.168.1.2", 5000))
        r.datagram_received(b"", None)                   # what Python on Windows hands over after an answer to a board that left
        self.assertEqual(sent, [])


class Asking(unittest.TestCase):
    def test_a_closed_port_counts_as_no_answer_on_windows_too(self):
        class Reset(socket.socket):
            def recvfrom(self, *args):
                raise ConnectionResetError(10054, "forcibly closed")
        with unittest.mock.patch.object(socket, "socket", Reset):
            self.assertIsNone(ask(9))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def ask(port, payload=d.REQUEST, wait=1.0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(wait)
    try:
        s.sendto(payload, ("127.0.0.1", port))
        return s.recvfrom(100)[0]
    except (socket.timeout, ConnectionResetError):       # Windows reports a port where nobody listens as a reset connection
        return None
    finally:
        s.close()


class Live(unittest.TestCase):
    def test_a_real_datagram_gets_an_answer(self):
        async def go():
            transport, protocol = await d.start(lambda: 3920, bind_port=0, host="127.0.0.1")
            port = transport.get_extra_info("sockname")[1]
            loop = asyncio.get_running_loop()
            good = await loop.run_in_executor(None, ask, port)
            junk = await loop.run_in_executor(None, ask, port, b"hello", 0.4)
            transport.close()
            return good, junk, protocol.answered
        good, junk, answered = asyncio.run(go())
        self.assertEqual(good, b"JAZAI-HERE 1 3920")
        self.assertIsNone(junk)
        self.assertEqual(answered, 1)


class Backend(c.Backend):
    def assistant_name(self):
        return "Jaz"


@unittest.skipUnless(HAVE_AIOHTTP, "needs aiohttp")
class WithTheServer(unittest.TestCase):
    def make(self, network, discovery_port=0, port=None):
        port = port or free_port()
        server = c.CompanionServer(Backend(), {"enabled": True, "network": network, "devices": {}, "port": 3920},
                                   save=lambda s: None, port=port, remote_port=0)
        server.discovery_port = discovery_port
        self.assertTrue(server.start())
        self.addCleanup(server.stop)
        return server

    def test_answers_only_when_devices_on_the_network_are_allowed(self):
        on = self.make(True)
        self.assertIsNotNone(on.discovery_bound)
        self.assertEqual(ask(on.discovery_bound), ("JAZAI-HERE 1 %d" % on.port).encode())
        off = self.make(False)
        self.assertIsNone(off.discovery_bound)

    def test_it_follows_the_port_setting(self):
        port = free_port()
        s = self.make(True, port=port)
        self.assertEqual(ask(s.discovery_bound), ("JAZAI-HERE 1 %d" % port).encode())

    def test_a_busy_discovery_port_does_not_stop_the_link(self):
        blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        blocker.bind(("0.0.0.0", 0))
        self.addCleanup(blocker.close)
        server = self.make(True, discovery_port=blocker.getsockname()[1])
        self.assertIsNotNone(server.bound)
        self.assertIsNone(server.discovery_bound)
        self.assertTrue(server.discovery_error)

    def test_stopping_frees_the_discovery_port(self):
        s = self.make(True)
        port = s.discovery_bound
        s.stop()
        self.assertIsNone(s.discovery_bound)
        self.assertIsNone(ask(port, wait=0.4))


if __name__ == "__main__":
    unittest.main()
