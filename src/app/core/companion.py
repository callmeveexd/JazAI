"""Companion link: lets a small device (an ESP32 board, or the simulator) be JazAI's face.

The device connects to JazAI on this PC over a WebSocket. The PC does the listening
(speech to text), thinking (the normal chat, commands and memory) and speaking
(text to speech). The device only sends microphone sound and plays the sound it gets back.
The message format is written down in docs/companion.md.

Safety:
  * Off by default. When on, it listens on this computer only, unless "allow devices
    on my network" is also ticked.
  * A device must pair once: it shows a 6-digit code on its own screen and you type that
    code into JazAI Settings (within 5 minutes). It then gets a long secret token; only a
    hash of the token is kept here. At most 3 devices can wait to pair at once.
  * Web pages cannot connect (requests carrying an Origin header are refused).
  * A device that does not say hello within 10 seconds is dropped. Messages and
    sound clips have size limits.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

PORT = 3920
HELLO_TIMEOUT = 10.0
CODE_LIFETIME = 300.0
PAIR_WAIT = 300.0
MAX_PENDING = 3
MAX_TEXT_MESSAGE = 8 * 1024
MAX_AUDIO_BYTES = 16000 * 2 * 30          # 30 seconds of 16 kHz 16-bit mono
MAX_SAY_CHARS = 1000
SPEECH_PIECE = 280


# ---------------------------------------------------------------- settings
def local_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "JazAI"


def settings_file() -> Path:
    return local_dir() / "config" / "companion.json"


def load_settings() -> dict:
    out = {"enabled": False, "network": False, "devices": {}}
    try:
        data = json.loads(settings_file().read_text(encoding="utf-8-sig"))
        out["enabled"] = bool(data.get("enabled", False))
        out["network"] = bool(data.get("network", False))
        devices = data.get("devices", {})
        if isinstance(devices, dict):
            out["devices"] = {str(k)[:40]: {"name": str(v.get("name", ""))[:40], "hash": str(v.get("hash", ""))}
                              for k, v in devices.items() if isinstance(v, dict) and v.get("hash")}
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return out


def save_settings(settings: dict) -> None:
    path = settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"enabled": bool(settings.get("enabled")),
                                     "network": bool(settings.get("network")),
                                     "devices": settings.get("devices", {})}, indent=4), encoding="utf-8")
    temporary.replace(path)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def split_for_speech(text: str, limit: int = SPEECH_PIECE) -> list:
    """Cut a reply into sentence-sized pieces so the device hears the first one early."""
    text = re.sub(r"\s+", " ", text or "").strip()
    pieces, current = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            pieces.append(sentence[:cut]); sentence = sentence[cut:].strip()
        if current and len(current) + len(sentence) + 1 > limit:
            pieces.append(current); current = sentence
        else:
            current = (current + " " + sentence).strip()
    if current:
        pieces.append(current)
    return pieces


# ---------------------------------------------------------------- pairing
def valid_code(code) -> bool:
    return isinstance(code, str) and len(code) == 6 and code.isdigit()


class PairingDesk:
    """Remembers a code typed into JazAI before the device has asked to pair."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self._expected = {}
        self._lock = threading.Lock()

    def expect(self, code):
        with self._lock:
            now = self._clock()
            self._expected = {c: t for c, t in self._expected.items() if t > now}
            if len(self._expected) >= 5:
                self._expected.pop(next(iter(self._expected)))
            self._expected[code] = now + CODE_LIFETIME

    def take(self, code) -> bool:
        with self._lock:
            expires = self._expected.pop(code, None)
            return expires is not None and self._clock() < expires


# ---------------------------------------------------------------- server
class Backend:
    """What the server needs from the rest of JazAI. The app supplies the real one."""

    def assistant_name(self) -> str:
        return "JazAI"

    def transcribe(self, pcm16: bytes) -> str:
        raise NotImplementedError

    def ask(self, text: str) -> str:
        raise NotImplementedError

    def synthesize(self, text: str):
        """Return (sample_rate, pcm16 bytes) or None when speech is not available."""
        return None


class CompanionServer:
    def __init__(self, backend, settings=None, desk=None, save=save_settings, port=PORT):
        self.backend = backend
        self.settings = settings if settings is not None else load_settings()
        self.desk = desk or PairingDesk()
        self._pending = {}
        self._save = save
        self.port = port
        self._loop = None
        self._thread = None
        self._runner = None
        self._ready = threading.Event()
        self.error = None
        self.bound = None
        self.connections = 0

    # -- lifecycle
    def start(self, wait=5.0):
        if self._thread and self._thread.is_alive():
            return True
        self._ready.clear()
        self.error = None
        self._thread = threading.Thread(target=self._run, name="companion-server", daemon=True)
        self._thread.start()
        self._ready.wait(wait)
        return self.error is None and self.bound is not None

    def stop(self):
        loop, thread = self._loop, self._thread
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(self._shutdown(), loop)
        if thread:
            thread.join(5)
        self._thread = self._loop = None
        self.bound = None

    def _run(self):
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            # _serve runs inside the running loop, so "ready" is only reported once submit_code can reach it.
            loop.create_task(self._serve())
            loop.run_forever()
        except Exception as error:
            self.error = str(error)
            self._ready.set()
        finally:
            try:
                loop.close()
            except Exception:
                pass

    async def _serve(self):
        from aiohttp import web
        app = web.Application()
        app.router.add_get("/ws", self._handle)
        app.router.add_get("/", self._info)
        self._runner = web.AppRunner(app, access_log=None)
        try:
            await self._runner.setup()
            host = "0.0.0.0" if self.settings.get("network") else "127.0.0.1"
            site = web.TCPSite(self._runner, host, self.port)
            await site.start()
            self.bound = (host, self.port)
        except Exception as error:
            self.error = str(error)
            self._loop.stop()
        self._ready.set()

    async def _shutdown(self):
        if self._runner:
            await self._runner.cleanup()
        self._loop.stop()

    async def _info(self, request):
        from aiohttp import web
        return web.json_response({"jazai": "companion", "protocol": 1})

    # -- pairing helpers (called from the app)
    def forget_devices(self):
        self.settings["devices"] = {}
        self._save(self.settings)

    def _token_ok(self, token):
        if not isinstance(token, str) or not token:
            return False
        digest = hash_token(token)
        return any(secrets.compare_digest(info["hash"], digest) for info in self.settings["devices"].values())

    def _issue_token(self, name):
        token = secrets.token_urlsafe(32)
        self.settings["devices"][secrets.token_hex(4)] = {"name": name, "hash": hash_token(token)}
        self._save(self.settings)
        return token

    def submit_code(self, code, timeout=5.0):
        """Called from the app when the user types the code shown on a device.
        Returns {"status": "paired", "device", "address"} | {"status": "waiting"} | {"status": "invalid"}."""
        if not valid_code(code):
            return {"status": "invalid"}
        loop = self._loop
        if loop is None or not loop.is_running():
            return {"status": "off"}
        return asyncio.run_coroutine_threadsafe(self._submit(code), loop).result(timeout)

    async def _submit(self, code):
        for entry in self._pending.values():
            if secrets.compare_digest(entry["code"], code) and not entry["future"].done():
                entry["future"].set_result(True)
                return {"status": "paired", "device": entry["name"], "address": entry["address"]}
        self.desk.expect(code)
        return {"status": "waiting"}

    def _start_pairing(self, hello, address):
        """The device sent the code it shows on its screen. Returns None (refuse), ("ready", name) when the
        code was already typed into JazAI, or ("wait", entry) to wait for the user to type it."""
        code = hello.get("code")
        name = str(hello.get("device") or "device")[:40]
        if not valid_code(code) or len(self._pending) >= MAX_PENDING:
            return None
        if self.desk.take(code):
            return "ready", name
        entry = {"code": code, "name": name, "address": address, "key": secrets.token_hex(4),
                 "future": asyncio.get_running_loop().create_future()}
        self._pending[entry["key"]] = entry
        return "wait", entry

    # -- one connection
    async def _handle(self, request):
        from aiohttp import web, WSMsgType
        if request.headers.get("Origin") is not None:
            return web.Response(status=403, text="web pages are not allowed")
        ws = web.WebSocketResponse(max_msg_size=MAX_AUDIO_BYTES + 1024, heartbeat=20)
        await ws.prepare(request)
        loop = asyncio.get_running_loop()
        state = {"audio": bytearray(), "listening": False, "task": None, "cancel": False}

        async def send(kind, **fields):
            if not ws.closed:
                await ws.send_str(json.dumps(dict(fields, type=kind)))

        # hello
        try:
            first = await asyncio.wait_for(ws.receive(), HELLO_TIMEOUT)
        except asyncio.TimeoutError:
            await ws.close(code=4001, message=b"no hello")
            return ws
        hello = None
        if first.type == WSMsgType.TEXT and len(first.data) <= MAX_TEXT_MESSAGE:
            try:
                hello = json.loads(first.data)
            except ValueError:
                hello = None
        if not isinstance(hello, dict) or hello.get("type") != "hello":
            await send("error", message="Say hello first.")
            await ws.close(code=4002)
            return ws
        state["paired"] = False
        pairing_task = None

        async def welcome(token=None):
            state["paired"] = True
            state["counted"] = True
            self.connections += 1
            fields = {"name": self.backend.assistant_name(), "protocol": 1}
            if token:
                fields["token"] = token
            await send("welcome", **fields)
            await send("state", value="idle")

        async def refuse():
            await send("error", message="Not paired. Pair this device in JazAI Settings > Companion.")
            await ws.close(code=4003)

        if hello.get("token"):
            if not self._token_ok(hello.get("token")):
                await refuse()
                return ws
            await welcome()
        else:
            started = self._start_pairing(hello, request.remote or "")
            if started is None:
                await refuse()
                return ws
            kind, value = started
            if kind == "ready":
                await welcome(self._issue_token(value))
            else:
                entry = value
                state["pending_key"] = entry["key"]
                await send("pairing", state="waiting")

                async def wait_for_the_user():
                    try:
                        await asyncio.wait_for(asyncio.shield(entry["future"]), PAIR_WAIT)
                    except (asyncio.TimeoutError, asyncio.CancelledError):
                        self._pending.pop(entry["key"], None)
                        if not ws.closed:
                            await refuse()
                        return
                    self._pending.pop(entry["key"], None)
                    await welcome(self._issue_token(entry["name"]))

                pairing_task = asyncio.ensure_future(wait_for_the_user())

        async def speak(text):
            await send("reply", text=text)
            if state["cancel"]:
                return
            await send("state", value="speaking")
            started = False
            for piece in split_for_speech(text):
                if state["cancel"]:
                    break
                audio = await loop.run_in_executor(None, self._safe_synth, piece)
                if not audio or state["cancel"]:
                    continue
                rate, pcm = audio
                if not started:
                    await send("speak_start", rate=rate)
                    started = True
                for i in range(0, len(pcm), 8192):
                    if state["cancel"] or ws.closed:
                        break
                    await ws.send_bytes(pcm[i:i + 8192])
            if started:
                await send("speak_end")

        async def respond(text):
            state["cancel"] = False
            text = (text or "").strip()[:MAX_SAY_CHARS]
            if not text:
                await send("state", value="idle")
                return
            await send("transcript", text=text)
            await send("state", value="thinking")
            try:
                answer = await loop.run_in_executor(None, self.backend.ask, text)
            except Exception as error:
                answer = "Sorry, something went wrong: %s" % error
            await speak(answer)
            await send("state", value="idle")

        async def hear(pcm):
            await send("state", value="thinking")
            try:
                text = await loop.run_in_executor(None, self.backend.transcribe, bytes(pcm))
            except Exception as error:
                await send("error", message="Could not hear that: %s" % error)
                await send("state", value="idle")
                return
            if not text.strip():
                await send("transcript", text="")
                await send("state", value="idle")
                return
            await respond(text)

        def run(coro):
            if state["task"] and not state["task"].done():
                return False
            state["task"] = asyncio.ensure_future(coro)
            return True

        try:
            async for message in ws:
                if not state["paired"]:
                    if message.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                        break
                    continue
                if message.type == WSMsgType.BINARY:
                    if state["listening"]:
                        if len(state["audio"]) + len(message.data) > MAX_AUDIO_BYTES:
                            state["listening"] = False
                            await send("error", message="That was too long (30 seconds at most).")
                        else:
                            state["audio"].extend(message.data)
                elif message.type == WSMsgType.TEXT:
                    if len(message.data) > MAX_TEXT_MESSAGE:
                        continue
                    try:
                        data = json.loads(message.data)
                    except ValueError:
                        continue
                    kind = data.get("type") if isinstance(data, dict) else None
                    if kind == "listen_start":
                        state["cancel"] = True          # interrupt speech
                        state["audio"] = bytearray()
                        state["listening"] = True
                        await send("state", value="listening")
                    elif kind == "listen_end":
                        if state["listening"]:
                            state["listening"] = False
                            pcm = bytes(state["audio"])
                            state["audio"] = bytearray()
                            if len(pcm) < 16000:         # under half a second
                                await send("state", value="idle")
                            elif not run(hear(pcm)):
                                await send("error", message="Still busy with the last request.")
                    elif kind == "say":
                        text = data.get("text")
                        if isinstance(text, str) and text.strip():
                            if not run(respond(text)):
                                await send("error", message="Still busy with the last request.")
                    elif kind == "stop":
                        state["cancel"] = True
                        await send("state", value="idle")
                    elif kind == "ping":
                        await send("pong")
                elif message.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                    break
        finally:
            state["cancel"] = True
            for task in (state["task"], pairing_task):
                if task and not task.done():
                    task.cancel()
            self._pending.pop(state.get("pending_key"), None)
            if state.get("counted"):
                self.connections = max(0, self.connections - 1)
        return ws

    def _safe_synth(self, text):
        try:
            return self.backend.synthesize(text)
        except Exception:
            return None


class AppBackend(Backend):
    """Connects the companion server to JazAI: `ask(text)` runs the normal chat and
    commands, `voice` is app.core.voice_client (hearing and speaking)."""

    def __init__(self, ask, name, voice):
        self._ask = ask
        self._name = name
        self._voice = voice

    def assistant_name(self):
        try:
            return str(self._name())[:40] or "JazAI"
        except Exception:
            return "JazAI"

    def transcribe(self, pcm16):
        return self._voice.transcribe_pcm(pcm16)

    def ask(self, text):
        return self._ask(text)

    def synthesize(self, text):
        return self._voice.synthesize(text)
