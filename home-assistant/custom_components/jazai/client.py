"""Talk to JazAI on the PC over its companion link (the same link the round face devices use)."""

from __future__ import annotations

import asyncio
import json

import aiohttp

from .const import DEVICE_NAME

PAIR_TIMEOUT = 300
ANSWER_TIMEOUT = 120
CONNECT_TIMEOUT = 10


class JazAIError(Exception):
    """JazAI could not be reached or did not answer."""


class TooSlow(JazAIError):
    """JazAI is there but did not answer in time."""


class NotPaired(JazAIError):
    """JazAI no longer accepts this token."""


def url(host: str, port: int, path: str) -> str:
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{port}/{path}"


async def check(session: aiohttp.ClientSession, host: str, port: int) -> None:
    """Is a JazAI companion link listening there?"""
    try:
        async with asyncio.timeout(CONNECT_TIMEOUT):
            async with session.get(url(host, port, ""), allow_redirects=False) as response:
                data = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as error:
        raise JazAIError(str(error)) from error
    if not isinstance(data, dict) or data.get("jazai") != "companion":
        raise JazAIError("Something else is listening there.")


async def _next(ws: aiohttp.ClientWebSocketResponse) -> dict:
    """The next JSON message. Sound is skipped: Home Assistant makes its own."""
    while True:
        message = await ws.receive()
        if message.type is aiohttp.WSMsgType.BINARY:
            continue
        if message.type is not aiohttp.WSMsgType.TEXT:
            raise JazAIError("JazAI closed the connection.")
        try:
            data = json.loads(message.data)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data


def _refused(data: dict) -> JazAIError:
    text = str(data.get("message") or "JazAI refused the request.")
    return NotPaired(text) if text.startswith("Not paired") else JazAIError(text)


async def pair(session: aiohttp.ClientSession, host: str, port: int, code: str) -> str:
    """Wait until the code is typed into JazAI; returns the token to keep."""
    try:
        async with asyncio.timeout(PAIR_TIMEOUT + CONNECT_TIMEOUT):
            async with session.ws_connect(url(host, port, "ws")) as ws:
                await ws.send_json({"type": "hello", "code": code, "device": DEVICE_NAME})
                while True:
                    data = await _next(ws)
                    if data.get("type") == "welcome" and data.get("token"):
                        return str(data["token"])
                    if data.get("type") == "error":
                        raise _refused(data)
    except (aiohttp.ClientError, TimeoutError, OSError) as error:
        raise JazAIError(str(error) or "Timed out.") from error


async def ask(session: aiohttp.ClientSession, host: str, port: int, token: str, text: str) -> str:
    """Send one request and return JazAI's written answer."""
    try:
        async with asyncio.timeout(CONNECT_TIMEOUT):  # a PC that is off must not look like a slow answer
            ws = await session.ws_connect(url(host, port, "ws"))
    except (aiohttp.ClientError, OSError) as error:  # OSError includes TimeoutError
        raise JazAIError(str(error) or "JazAI could not be reached.") from error
    try:
        async with ws, asyncio.timeout(ANSWER_TIMEOUT):
            await ws.send_json({"type": "hello", "token": token})
            sent = False
            while True:
                data = await _next(ws)
                kind = data.get("type")
                if kind == "welcome" and not sent:
                    sent = True
                    await ws.send_json({"type": "say", "text": text[:1000]})
                elif kind == "reply":
                    answer = str(data.get("text") or "")
                    await ws.send_json({"type": "stop"})  # no need to make the sound
                    return answer
                elif kind == "error":
                    raise _refused(data)
    except TimeoutError as error:
        raise TooSlow("JazAI took too long.") from error
    except (aiohttp.ClientError, OSError) as error:
        raise JazAIError(str(error) or "The connection to JazAI broke.") from error
