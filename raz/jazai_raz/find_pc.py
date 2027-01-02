"""Finds JazAI on the network, over Wi-Fi, a router, a cable straight into the PC, or USB-C: whatever Raz is connected to.

It asks every network it is on with the same question the boards use (docs/companion.md, "Finding JazAI")."""
from __future__ import annotations

import asyncio
import json
import secrets
import socket
import subprocess
import time

import aiohttp

from app.core import companion_discovery, helper_link
from app.core.companion import hash_token
from jazai_raz import pclink


def networks(run=subprocess.run):
    """(this Pi's addresses, the address that reaches everybody on each network)."""
    own, everybody = set(), []
    try:
        listing = json.loads(run(["ip", "-j", "-4", "address"], capture_output=True, text=True, timeout=5).stdout or "[]")
        for card in listing:
            for entry in card.get("addr_info", []):
                own.add(entry.get("local"))
                if entry.get("broadcast"):
                    everybody.append(entry["broadcast"])
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return own, everybody or ["255.255.255.255"]


def _ask(targets, port, wait):
    found = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for target in targets:
            try:
                s.sendto(companion_discovery.REQUEST, (target, port))
            except OSError:
                pass
        end = time.monotonic() + wait
        while (left := end - time.monotonic()) > 0:
            s.settimeout(left)
            try:
                data, sender = s.recvfrom(64)
            except OSError:
                break
            words = data.split()
            if len(words) == 3 and words[:2] == [b"JAZAI-HERE", b"1"] and words[2].isdigit() and 0 < int(words[2]) < 65536:
                if companion_discovery.local_source(sender[0]) and (sender[0], int(words[2])) not in found:
                    found.append((sender[0], int(words[2])))
    return found


async def is_pc(host, port) -> bool:
    """A Raz answers the question too (its boards need that), so look at what it says it is."""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=pclink.CONNECT_TIMEOUT)) as session:
            async with session.get(pclink.url(host, port).replace("ws://", "http://").removesuffix("/ws") + "/") as answer:
                data = await answer.json(content_type=None)
                return data.get("jazai") == "companion" and data.get("role", "pc") == "pc"
    except (OSError, asyncio.TimeoutError, aiohttp.ClientError, ValueError, AttributeError):
        return False


async def look(wait=1.5, port=companion_discovery.DISCOVERY_PORT, where=networks) -> list:
    """[(address, port)] of every JazAI PC that answers."""
    own, targets = await asyncio.to_thread(where)
    answers = await asyncio.to_thread(_ask, targets, port, wait)
    return [(host, p) for host, p in answers if host not in own and await is_pc(host, p)]


async def knows_us(host, port, token) -> bool:
    """Whether this is the PC Raz is paired with. Asked before the token is sent to an address that was only found."""
    nonce = secrets.token_hex(16)
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
            async with session.ws_connect(pclink.url(host, port)) as ws:
                await ws.send_str(json.dumps({"type": "prove", "nonce": nonce}))
                data = json.loads((await ws.receive(timeout=5)).data)
        macs = data.get("macs") if data.get("type") == "proof" else None
        mine = helper_link.proof(hash_token(token), nonce, host)
        return isinstance(macs, list) and any(isinstance(m, str) and secrets.compare_digest(m.encode(), mine.encode()) for m in macs)
    except (OSError, asyncio.TimeoutError, aiohttp.ClientError, ValueError, TypeError, AttributeError):
        return False
