"""The line from the Pi to JazAI on your PC. Raz pairs with the PC the same way a companion board does (a 6-digit code
you type into JazAI), then borrows the PC's bigger model, memory and voice whenever the PC is on.

The PC needs: Settings > Companion on, with "Allow devices on my network". Nothing else changes on the PC.
The link is not encrypted (the same as for the boards): use it on your own network."""
from __future__ import annotations

import asyncio
import json
import secrets
from dataclasses import dataclass

import aiohttp

CONNECT_TIMEOUT = 4.0
ANSWER_TIMEOUT = 320.0
PAIR_TIMEOUT = 310.0
MAX_AUDIO = 16000 * 2 * 600


class PcOffline(Exception):
    """The PC could not be reached and nothing was sent to it, so Raz may answer by itself."""


class PcError(Exception):
    """Something was sent but no complete answer came back. It must not be asked again elsewhere: the PC may have acted."""


@dataclass
class Exchange:
    transcript: str = ""
    reply: str = ""
    rate: int = 0
    audio: bytes = b""


def url(host, port):
    if not host or any(c in host for c in "/?#@ \\"):
        raise ValueError("Give the PC's name or address only, for example 192.168.1.20")
    return "ws://%s:%d/ws" % ("[%s]" % host if ":" in host else host, port)


async def _message(ws, timeout):
    message = await asyncio.wait_for(ws.receive(), timeout)
    if message.type == aiohttp.WSMsgType.TEXT:
        data = json.loads(message.data)
        return data if isinstance(data, dict) else {}
    if message.type == aiohttp.WSMsgType.BINARY:
        return message.data
    raise PcError("the PC closed the connection")


async def pair(host, port, show_code, device="JazAI Raz"):
    """Shows a code and waits for the person to type it into JazAI on the PC. Returns the token."""
    code = "%06d" % secrets.randbelow(1000000)
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(url(host, port), timeout=aiohttp.ClientWSTimeout(ws_close=CONNECT_TIMEOUT)) as ws:
            await ws.send_str(json.dumps({"type": "hello", "code": code, "device": device}))
            show_code(code)
            while True:
                data = await _message(ws, PAIR_TIMEOUT)
                if isinstance(data, dict) and data.get("type") == "welcome" and data.get("token"):
                    return str(data["token"])
                if isinstance(data, dict) and data.get("type") == "error":
                    raise PcError(str(data.get("message")))


async def _exchange(host, port, token, text=None, pcm=None):
    sent = False
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, connect=CONNECT_TIMEOUT)) as session:
            async with session.ws_connect(url(host, port), max_msg_size=1 << 20) as ws:
                await ws.send_str(json.dumps({"type": "hello", "token": token}))
                while True:                                   # welcome, then the first "idle"
                    data = await _message(ws, CONNECT_TIMEOUT)
                    if isinstance(data, dict) and data.get("type") == "error":
                        raise PcOffline(str(data.get("message")))
                    if isinstance(data, dict) and data.get("type") == "state" and data.get("value") == "idle":
                        break
                sent = True
                if pcm is None:
                    await ws.send_str(json.dumps({"type": "say", "text": text}))
                else:
                    await ws.send_str(json.dumps({"type": "listen_start"}))
                    for i in range(0, len(pcm), 8192):
                        await ws.send_bytes(pcm[i:i + 8192])
                    await ws.send_str(json.dumps({"type": "listen_end"}))
                out, audio, answered = Exchange(), bytearray(), False
                while True:
                    data = await _message(ws, ANSWER_TIMEOUT)
                    if isinstance(data, bytes):
                        if len(audio) + len(data) <= MAX_AUDIO:
                            audio.extend(data)
                        continue
                    kind = data.get("type")
                    if kind == "transcript":
                        out.transcript = str(data.get("text") or "")
                        if pcm is not None and not out.transcript:
                            return out
                    elif kind == "reply":
                        out.reply, answered = str(data.get("text") or ""), True
                    elif kind == "speak_start":
                        out.rate = int(data.get("rate") or 0)
                    elif kind == "error":
                        raise PcError(str(data.get("message")))
                    elif kind == "state" and data.get("value") == "idle" and answered:
                        out.audio = bytes(audio)
                        return out
    except PcOffline:
        raise
    except PcError as error:
        if sent:
            raise
        raise PcOffline(str(error)) from error      # it hung up before anything was asked
    except (OSError, asyncio.TimeoutError, aiohttp.ClientError, ValueError, TypeError) as error:
        kind = PcError if sent else PcOffline
        raise kind(str(error) or type(error).__name__) from error


def say(host, port, token, text) -> Exchange:
    return asyncio.run(_exchange(host, port, token, text=text))


def hear(host, port, token, pcm) -> Exchange:
    return asyncio.run(_exchange(host, port, token, pcm=pcm))


async def reachable(host, port) -> bool:
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=CONNECT_TIMEOUT)) as session:
            async with session.get(url(host, port).replace("ws://", "http://").removesuffix("/ws") + "/") as answer:
                return (await answer.json(content_type=None)).get("jazai") == "companion"
    except (OSError, asyncio.TimeoutError, aiohttp.ClientError, ValueError, AttributeError):
        return False
