"""Lets a JazAI board find this computer on the local network by itself.

The board broadcasts the text ``JAZAI-DISCOVER 1`` (UDP, port 3922). When the companion link is on and
"Allow devices on my network" is ticked, JazAI answers ``JAZAI-HERE 1 <port>`` to the sender. The sender's own
address is the address of this computer, so nobody has to type an IP address into the board.

Safety:
  * Only runs when the companion link is on AND "Allow devices on my network" is ticked (same switch as the link).
  * The answer holds only the port number: no name, no secret. The question must match exactly.
  * Only answers computers on the local network (private or link-local addresses; loopback for tests), never the internet.
  * At most 20 answers per 10 seconds in total, and the answer is only two bytes longer than the question at most (nothing to amplify).
  * Finding JazAI is not pairing: a board still has to show its 6-digit code and you still type it into JazAI.
"""
from __future__ import annotations

import asyncio
import ipaddress
import time

DISCOVERY_PORT = 3922
REQUEST = b"JAZAI-DISCOVER 1"
MAX_ANSWERS = 20
WINDOW = 10.0


def answer_for(data: bytes, port: int):
    """The bytes to send back for this datagram, or None when it is not a question we answer."""
    if data != REQUEST:
        return None
    return ("JAZAI-HERE 1 %d" % int(port)).encode("ascii")


def local_source(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_link_local or ip.is_loopback


class Responder(asyncio.DatagramProtocol):
    def __init__(self, port_getter, clock=time.monotonic):
        self._port = port_getter
        self._clock = clock
        self._sent = []
        self.transport = None
        self.answered = 0

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        reply = answer_for(data, self._port())
        if reply is None or not local_source(addr[0]):
            return
        now = self._clock()
        self._sent = [t for t in self._sent if now - t < WINDOW]
        if len(self._sent) >= MAX_ANSWERS:
            return
        self._sent.append(now)
        self.answered += 1
        self.transport.sendto(reply, addr)


async def start(port_getter, bind_port=DISCOVERY_PORT, host="0.0.0.0"):
    """Start answering. Returns the transport (close() it to stop) and the protocol."""
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.create_datagram_endpoint(
        lambda: Responder(port_getter), local_addr=(host, bind_port), reuse_port=None, allow_broadcast=True)
    return transport, protocol
