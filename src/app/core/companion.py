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
import concurrent.futures
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path

from app.core import companion_net, companion_ui, companion_discovery, helper_link, safe_files
from app.core import platform_support as plat

PORT = 3920
REMOTE_PORT = 3921                  # a second listener, only with "internet path" on: the Tailscale Funnel points here
REMOTE_MAX_FAILS = 5                # this many wrong or missing tokens from the internet in REMOTE_FAIL_WINDOW seconds ...
REMOTE_FAIL_WINDOW = 600.0
REMOTE_LOCK = 900.0                 # ... shut the internet path for this many seconds
PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded", "X-Real-Ip", "Via", "Tailscale-Funnel-Request")
HELLO_TIMEOUT = 10.0
CODE_LIFETIME = 300.0
PAIR_WAIT = 300.0
MAX_PENDING = 3
MAX_TEXT_MESSAGE = 8 * 1024
MAX_AUDIO_BYTES = 16000 * 2 * 30          # 30 seconds of 16 kHz 16-bit mono
MAX_SAY_CHARS = 1000
SPEECH_PIECE = 280
MAX_FRAME_TEXT = 8000                     # a board drops the link when one message is longer than its 9000 byte buffer
MAX_CONNECTIONS = 100                     # per listener, paired or not (the loop used on Windows can watch 512 sockets)
CLOSE_WAIT = 1.0                          # how long stop() waits for the devices to say goodbye
ALERT_CHARS = 80
THANKS = re.compile(r"\b(thanks|thank you|thank u|thx|cheers|nice work|well done|good job|great job)\b", re.I)


# ---------------------------------------------------------------- settings
def local_dir() -> Path:
    base = str(plat.local_base())
    return Path(base) / "JazAI"


def settings_file() -> Path:
    return local_dir() / "config" / "companion.json"


_file_lock = threading.Lock()           # the window and the server thread both use the file


def _patiently(action, tries=8, pause=0.05):
    """Windows refuses to open or replace a file while a virus scanner has it open; that passes in a moment."""
    for left in reversed(range(tries)):
        try:
            return action()
        except PermissionError:
            if not left:
                raise
            time.sleep(pause)


def load_settings() -> dict:
    out = {"enabled": False, "network": False, "devices": {}, "raz_jobs": True, "port": PORT, "remote": False, "remote_port": REMOTE_PORT}
    try:
        with _file_lock:
            text = _patiently(lambda: settings_file().read_text(encoding="utf-8-sig"))
        data = json.loads(text)
        out["enabled"] = bool(data.get("enabled", False))
        out["network"] = bool(data.get("network", False))
        out["raz_jobs"] = bool(data.get("raz_jobs", True))
        out["port"] = companion_net.valid_port(data.get("port", PORT)) or PORT
        out["remote_port"] = companion_net.valid_port(data.get("remote_port", REMOTE_PORT)) or REMOTE_PORT
        if out["remote_port"] == out["port"]:
            out["remote_port"] = REMOTE_PORT if out["port"] != REMOTE_PORT else PORT
        out["remote"] = bool(data.get("remote", False))
        devices = data.get("devices", {})
        if isinstance(devices, dict):
            out["devices"] = {str(k)[:40]: {"name": str(v.get("name", ""))[:40], "hash": str(v.get("hash", ""))}
                              for k, v in devices.items() if isinstance(v, dict) and v.get("hash")}
    except FileNotFoundError:
        pass
    except OSError as error:                # it is there but cannot be read now: saving must not wipe the pairings
        out["unreadable"] = str(error)
    except (ValueError, AttributeError, TypeError):
        safe_files.keep_damaged(settings_file())
    return out


def save_settings(settings: dict) -> None:
    if settings.get("unreadable"):
        raise OSError("the settings file could not be read (%s)" % settings["unreadable"])
    path = settings_file()
    text = json.dumps({"enabled": bool(settings.get("enabled")),
                       "network": bool(settings.get("network")),
                       "raz_jobs": bool(settings.get("raz_jobs", True)),
                       "port": companion_net.valid_port(settings.get("port", PORT)) or PORT,
                       "remote": bool(settings.get("remote")),
                       "remote_port": companion_net.valid_port(settings.get("remote_port", REMOTE_PORT)) or REMOTE_PORT,
                       "devices": settings.get("devices", {})}, indent=4)

    def write():
        with open(temporary, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())         # so a power cut cannot leave an empty file and lose the pairings

    with _file_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        _patiently(write)
        _patiently(lambda: temporary.replace(path))


def clock_fields(now: float | None = None) -> dict:
    """The PC's time for the device's clock: seconds since 1970 (UTC) and how far local time is from UTC, in seconds."""
    now = time.time() if now is None else now
    return {"now": int(now), "utc_offset": int(time.localtime(now).tm_gmtoff or 0)}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def fit_frame(text: str) -> str:
    """The start of `text` that fits in one message to a board (letters outside ASCII take 6 or 12 bytes each)."""
    text = str(text or "")[:MAX_FRAME_TEXT]
    while len(json.dumps(text)) > MAX_FRAME_TEXT:
        text = text[:len(text) * 3 // 4]
    return text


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
    return isinstance(code, str) and len(code) == 6 and code.isascii() and code.isdigit()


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

    role = "pc"                     # a Raz looking for your PC must not pick another Raz

    def assistant_name(self) -> str:
        return "JazAI"

    def transcribe(self, pcm16: bytes) -> str:
        raise NotImplementedError

    def ask(self, text: str) -> str:
        raise NotImplementedError

    def synthesize(self, text: str):
        """Return (sample_rate, pcm16 bytes) or None when speech is not available."""
        return None

    def keep_memories(self, items, device):
        """What you told a Raz while this PC was off: [{"text", "when"}]. True once they are stored."""
        return False


def new_loop():
    """On Windows the default (Proactor) loop closes a listening socket for good when one accept fails, for example
    WinError 64 when a board loses Wi-Fi while it connects, and stops reading UDP after an error. This one goes on."""
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop()
    return asyncio.new_event_loop()


async def in_thread(function, *args):
    """Like loop.run_in_executor, but on a daemon thread: Python waits for executor threads when it exits, and a
    request that nobody answers any more would keep a closed JazAI running for minutes."""
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def finish(result, error):
        if future.done():
            return
        if error is not None:
            future.set_exception(error)
        else:
            future.set_result(result)

    def work():
        result = error = None
        try:
            result = function(*args)
        except Exception as problem:
            error = problem
        try:
            loop.call_soon_threadsafe(finish, result, error)
        except RuntimeError:                # the link was switched off in the meantime
            pass

    threading.Thread(target=work, name="companion-work", daemon=True).start()
    return await future


def _quietly(task):
    """A device that leaves while we send to it is normal: look at the error so that it is not reported as forgotten."""
    if not task.cancelled():
        task.exception()


def _limit_connections(server):
    original = server.connection_made

    def connection_made(handler, transport):
        original(handler, transport)
        if len(server.connections) > MAX_CONNECTIONS:
            transport.abort()

    server.connection_made = connection_made


class RemoteGuard:
    """The internet-facing listener shuts itself for a while after too many wrong or missing tokens."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self._fails = []
        self._locked_until = 0.0

    def fail(self):
        now = self._clock()
        self._fails = [t for t in self._fails if now - t < REMOTE_FAIL_WINDOW] + [now]
        if len(self._fails) >= REMOTE_MAX_FAILS:
            self._locked_until = now + REMOTE_LOCK
            self._fails = []

    def locked(self) -> bool:
        return self._clock() < self._locked_until


class CompanionServer:
    def __init__(self, backend, settings=None, desk=None, save=save_settings, port=None, remote_port=None, clock=time.time):
        self.backend = backend
        self.settings = settings if settings is not None else load_settings()
        self.desk = desk or PairingDesk()
        self._pending = {}
        self._save = save
        self.settings.setdefault("port", PORT)
        self.port = port if port is not None else (companion_net.valid_port(self.settings.get("port")) or PORT)
        self.remote_port = remote_port if remote_port is not None else (
            companion_net.valid_port(self.settings.get("remote_port")) or REMOTE_PORT)
        self.remote_bound = None
        self._remote_runner = None
        self._guard = RemoteGuard(clock=clock)
        self._loop = None
        self._thread = None
        self._runner = None
        self._ready = threading.Event()
        self.error = None
        self.bound = None
        self.connections = 0
        self.discovery_port = companion_discovery.DISCOVERY_PORT   # UDP: boards on this network ask where JazAI is
        self.discovery_bound = None
        self.discovery_error = None
        self._discovery = None
        self.helpers = helper_link.Helpers()       # paired Raz devices that take sub tasks
        self._live = {}                    # connected, paired devices: connection -> its send function
        self._sockets = set()              # every open connection, paired or not
        self._serving = None

    # -- lifecycle
    def start(self, wait=5.0):
        if self._thread and self._thread.is_alive():
            return True
        self._ready.clear()
        self.error = None
        try:
            from aiohttp import web  # noqa: F401  (the first import can take seconds: do it before the clock starts)
        except ImportError as error:
            self.error = str(error)
            return False
        self._loop = new_loop()
        self._thread = threading.Thread(target=self._run, args=(self._loop,), name="companion-server", daemon=True)
        self._thread.start()
        if not self._ready.wait(wait):
            self.error = "it took too long to start"
            self._ask_to_stop(self._loop)
        return self.error is None and self.bound is not None

    def _ask_to_stop(self, loop):
        closing = self._shutdown()
        try:
            asyncio.run_coroutine_threadsafe(closing, loop)
        except RuntimeError:                # it has stopped already
            closing.close()

    def stop(self):
        loop, thread = self._loop, self._thread
        if thread and thread.is_alive():
            self._ask_to_stop(loop)
            thread.join(5)
        self._thread = self._loop = None
        self.bound = None
        self.remote_bound = None

    def _run(self, loop):
        asyncio.set_event_loop(loop)
        try:
            # _serve runs inside the running loop, so "ready" is only reported once submit_code can reach it.
            self._serving = loop.create_task(self._serve())
            loop.run_forever()
        except Exception as error:
            self.error = str(error)
            self._ready.set()
        finally:
            try:
                left = asyncio.all_tasks(loop)
                for task in left:
                    task.add_done_callback(_quietly)
                    task.cancel()
                if left:
                    loop.run_until_complete(asyncio.wait(left, timeout=CLOSE_WAIT))
                loop.run_until_complete(asyncio.sleep(0))       # lets the closed connections finish closing
            except Exception:
                pass
            finally:
                loop.close()

    async def _serve(self):
        from aiohttp import web

        async def remote_handler(request):
            return await self._handle(request, True)

        app = web.Application()
        app.router.add_get("/ws", self._handle)
        app.router.add_get("/", self._info)
        self._runner = web.AppRunner(app, access_log=None, shutdown_timeout=CLOSE_WAIT)
        try:
            await self._runner.setup()
            _limit_connections(self._runner.server)
            host = "0.0.0.0" if self.settings.get("network") else "127.0.0.1"
            site = web.TCPSite(self._runner, host, self.port)
            await site.start()
            self.bound = (host, self.port)
            if self.settings.get("network"):
                try:      # a board with a typed address does not need this, so a busy port must not stop the link
                    self._discovery, _ = await companion_discovery.start(lambda: self.port, self.discovery_port)
                    self.discovery_bound = self._discovery.get_extra_info("sockname")[1]
                except Exception as error:
                    self.discovery_error = str(error)
            if self.settings.get("remote"):
                # The internet path: a second listener on this computer only. A Tailscale Funnel (which you start
                # yourself) forwards to it, so everything that arrives here came from the internet and is held to
                # the stricter rules in _handle: a token from an already paired device, never a new pairing.
                remote_app = web.Application()
                remote_app.router.add_get("/ws", remote_handler)
                remote_app.router.add_get("/", self._info)
                self._remote_runner = web.AppRunner(remote_app, access_log=None, shutdown_timeout=CLOSE_WAIT)
                await self._remote_runner.setup()
                _limit_connections(self._remote_runner.server)
                await web.TCPSite(self._remote_runner, "127.0.0.1", self.remote_port).start()
                self.remote_bound = ("127.0.0.1", self.remote_port)
        except Exception as error:
            self.error = str(error)
            self.bound = None
            await self._close_everything()          # give back the port that was taken before the other one failed
            asyncio.get_running_loop().stop()
        self._ready.set()

    async def _shutdown(self):
        if self._serving is not None:
            await asyncio.wait([self._serving])
        try:
            await self._close_everything()
        finally:
            asyncio.get_running_loop().stop()

    async def _close_everything(self):
        if self._discovery is not None:
            self._discovery.close()
            self._discovery = None
            self.discovery_bound = None
        runners = [runner for runner in (self._remote_runner, self._runner) if runner]
        for runner in runners:                      # nobody new ...
            for site in list(runner.sites):
                await site.stop()
        goodbyes = [asyncio.ensure_future(ws.close(code=1001)) for ws in list(self._sockets) if not ws.closed]
        if goodbyes:                                # ... and tell the devices; one that is out of reach does not answer
            _, late = await asyncio.wait(goodbyes, timeout=CLOSE_WAIT)
            for task in goodbyes:
                task.add_done_callback(_quietly)
            for task in late:
                task.cancel()
        left = [handler.transport for runner in runners for handler in (runner.server.connections if runner.server else ())]
        for runner in runners:
            await runner.cleanup()
        for transport in left:
            if transport is not None:               # a device that does not read would keep its connection, and the port, open
                transport.abort()
        self._remote_runner = self._runner = None

    async def _info(self, request):
        from aiohttp import web
        return web.json_response({"jazai": "companion", "protocol": 1, "role": getattr(self.backend, "role", "pc")})

    # -- pairing helpers (called from the app)
    def forget_devices(self):
        self.settings["devices"] = {}
        self._save(self.settings)

    def _token_ok(self, token):
        if not isinstance(token, str) or not token:
            return False
        try:
            digest = hash_token(token)
        except UnicodeEncodeError:
            return False
        return self._known(digest) or self._paired_by_the_imager(digest)

    def _paired_by_the_imager(self, digest):
        """The JazAI Imager pairs a Raz by adding it to the settings file while JazAI may be running."""
        if self._save is not save_settings:
            return False
        saved = load_settings()
        if saved.get("unreadable"):
            return False
        for key, info in saved["devices"].items():
            if secrets.compare_digest(info["hash"], digest):
                self.settings["devices"][key] = info
                return True
        return False

    def _known(self, digest):
        return any(secrets.compare_digest(info["hash"], digest) for info in self.settings["devices"].values())

    def _issue_token(self, name):
        token = secrets.token_urlsafe(32)
        self.settings["devices"][secrets.token_hex(4)] = {"name": name, "hash": hash_token(token)}
        try:
            if self._save is save_settings:         # only the devices are ours to change: the rest may be newer in the file
                saved = load_settings()
                self._save(dict(saved, devices={**saved["devices"], **self.settings["devices"]}))
            else:
                self._save(self.settings)
        except OSError as error:                    # paired until JazAI restarts, better than a device that waits for ever
            print("The new companion device could not be saved:", error)
        return token

    def submit_code(self, code, timeout=5.0):
        """Called from the app when the user types the code shown on a device.
        Returns {"status": "paired", "device", "address"} | {"status": "waiting"} | {"status": "invalid"}."""
        if not valid_code(code):
            return {"status": "invalid"}
        loop = self._loop
        if loop is None or not loop.is_running():
            return {"status": "off"}
        submitting = self._submit(code)
        try:
            answer = asyncio.run_coroutine_threadsafe(submitting, loop)
        except RuntimeError:                        # the link stopped at this very moment
            submitting.close()
            return {"status": "off"}
        try:
            return answer.result(timeout)
        except (concurrent.futures.TimeoutError, concurrent.futures.CancelledError):
            answer.cancel()
            return {"status": "off"}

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
    async def _handle(self, request, remote=False):
        from aiohttp import web
        if request.headers.get("Origin") is not None:
            return web.Response(status=403, text="web pages are not allowed")
        if not remote and any(name in request.headers for name in PROXY_HEADERS):
            return web.Response(status=403, text="this address is not for tunnels; use the remote port")
        if remote and (not self.settings.get("remote") or self._guard.locked()):
            return web.Response(status=403, text="remote connections are off")
        ws = web.WebSocketResponse(max_msg_size=MAX_AUDIO_BYTES + 1024, heartbeat=20)
        await ws.prepare(request)
        self._sockets.add(ws)
        try:
            return await self._talk(ws, request, remote)
        except ConnectionError:                     # the device left while we were sending to it
            return ws
        finally:
            self._sockets.discard(ws)

    async def _talk(self, ws, request, remote):
        from aiohttp import WSMsgType
        state = {"audio": bytearray(), "listening": False, "task": None, "cancel": False, "speaking": False}

        async def send(kind, **fields):
            if not ws.closed:
                await ws.send_str(json.dumps(dict(fields, type=kind)))

        # hello
        for turn in range(2):
            try:
                first = await asyncio.wait_for(ws.receive(), HELLO_TIMEOUT)
            except asyncio.TimeoutError:
                await ws.close(code=4001, message=b"no hello")
                return ws
            hello = None
            if first.type == WSMsgType.TEXT and len(first.data) <= MAX_TEXT_MESSAGE:
                try:
                    hello = json.loads(first.data)
                except (ValueError, RecursionError):
                    hello = None
            if turn or remote or not isinstance(hello, dict) or hello.get("type") != "prove":
                break
            # A Raz that found this PC by asking the network checks that it is the one it is paired with, before it
            # sends its token. The answer says nothing to anybody who does not hold a token.
            here = request.transport.get_extra_info("sockname") if request.transport else None
            hashes = [info["hash"] for info in load_settings()["devices"].values()] if self._save is save_settings else []
            hashes = list(dict.fromkeys(hashes + [info["hash"] for info in self.settings["devices"].values()]))
            await send("proof", macs=[helper_link.proof(h, hello.get("nonce"), here[0] if here else "") for h in hashes[:50]])
        if not isinstance(hello, dict) or hello.get("type") != "hello":
            await send("error", message="Say hello first.")
            await ws.close(code=4002)
            return ws
        state["paired"] = False
        pairing_task = None

        def leave():
            self._live.pop(ws, None)
            self.helpers.leave(ws)
            if state.pop("counted", False):
                self.connections = max(0, self.connections - 1)

        async def welcome(token=None):
            state["hash"] = hash_token(token or hello["token"])
            state["paired"] = True
            state["counted"] = True
            self.connections += 1
            self._live[ws] = send
            fields = {"name": self.backend.assistant_name(), "protocol": 1, **clock_fields()}
            if token:
                fields["token"] = token
            try:
                await send("welcome", **fields)
                await send("state", value="idle")
            except BaseException:                   # it left before we could answer
                leave()
                raise

        async def refuse():
            await send("error", message="Not paired. Pair this device in JazAI Settings > Internet Access > Companion.")
            await ws.close(code=4003)

        if hello.get("token"):
            if not self._token_ok(hello.get("token")):
                if remote:
                    self._guard.fail()
                await refuse()
                return ws
            await welcome()
            if not remote:
                self.helpers.join(ws, hello, send)
        elif remote:
            self._guard.fail()                  # nobody pairs over the internet: pairing is done on your own network
            await refuse()
            return ws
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
                pairing_task.add_done_callback(_quietly)

        async def speak(text):
            await send("reply", text=fit_frame(text))
            if state["cancel"]:
                return
            await send("state", value="speaking")
            started = False
            state["speaking"] = True
            try:
                for piece in split_for_speech(text):
                    if state["cancel"]:
                        break
                    audio = await in_thread(self._safe_synth, piece)
                    if not audio or state["cancel"]:
                        continue
                    rate, pcm = audio
                    if not started:
                        started = True
                        await send("speak_start", rate=rate)
                    for i in range(0, len(pcm), 8192):
                        if state["cancel"] or ws.closed:
                            break
                        await ws.send_bytes(pcm[i:i + 8192])
            finally:
                state["speaking"] = False
                if started:
                    await send("speak_end")

        async def respond(text):
            text = (text or "").strip()[:MAX_SAY_CHARS]
            if not text:
                await send("state", value="idle")
                return
            await send("transcript", text=fit_frame(text))
            command = companion_ui.parse(text, [self.backend.assistant_name()])
            if command:                          # "hey jaz open settings": the device's own screen, no AI involved
                await send("ui", action=command["action"])
                await speak(command["reply"])
                await send("state", value="idle")
                return
            await send("state", value="thinking")
            try:
                answer = await in_thread(self.backend.ask, text)
            except Exception as error:
                answer = "Sorry, something went wrong: %s" % error
            await speak(answer)
            await send("state", value="idle")
            if THANKS.search(text):
                await send("happy")             # a plain rule on what the person said, never on the model's answer

        async def hear(pcm):
            await send("state", value="thinking")
            try:
                text = await in_thread(self.backend.transcribe, bytes(pcm))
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
            old = state["task"]
            if old and not old.done():
                if not (state["cancel"] and state["speaking"]):
                    coro.close()
                    return False
                old.cancel()                    # speech you interrupted: do not wait until its next sentence is made
            state["cancel"] = False             # here and not later, or an interruption in the meantime would be forgotten
            state["task"] = asyncio.ensure_future(coro)
            state["task"].add_done_callback(_quietly)
            return True

        try:
            async for message in ws:
                if not state["paired"]:
                    if message.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                        break
                    continue
                if not self._known(state["hash"]):          # "Forget all devices" was pressed
                    leave()
                    await refuse()
                    break
                if message.type == WSMsgType.BINARY:
                    if state["listening"]:
                        if len(state["audio"]) + len(message.data) > MAX_AUDIO_BYTES:
                            state["listening"] = False
                            await send("error", message="That was too long (30 seconds at most).")
                            await send("state", value="idle")
                        else:
                            state["audio"].extend(message.data)
                elif message.type == WSMsgType.TEXT:
                    if len(message.data) > (helper_link.MAX_MESSAGE if self.helpers.knows(ws) else MAX_TEXT_MESSAGE):
                        continue
                    try:
                        data = json.loads(message.data)
                    except (ValueError, RecursionError):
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
                        elif not state["task"] or state["task"].done():
                            await send("state", value="idle")       # it was cut off: the device is "thinking" about nothing
                    elif kind == "say":
                        text = data.get("text")
                        if isinstance(text, str) and text.strip():
                            if not run(respond(text)):
                                await send("error", message="Still busy with the last request.")
                    elif kind == "stop":
                        state["cancel"] = True
                        await send("state", value="idle")
                    elif kind in ("job_done", "job_failed"):
                        self.helpers.finished(ws, data)
                    elif kind == "memories" and self.helpers.knows(ws):
                        asyncio.ensure_future(self._keep_memories(send, data, self.helpers.name(ws))).add_done_callback(_quietly)
                    elif kind == "ping":
                        await send("pong", **clock_fields())
                elif message.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                    break
        finally:
            state["cancel"] = True
            for task in (state["task"], pairing_task):
                if task and not task.done():
                    task.cancel()
            self._pending.pop(state.get("pending_key"), None)
            leave()
        return ws

    async def _keep_memories(self, send, data, device):
        items = helper_link.clean_memories(data.get("items"))
        try:
            kept = bool(items) and await in_thread(self.backend.keep_memories, items, device)
        except Exception as error:
            print("Memories from %s were not stored:" % device, error)
            kept = False
        await send("memories_kept" if kept else "memories_held", id=str(data.get("id") or "")[:40])

    # -- work for a paired Raz (called from the app, never from the server's own thread)
    def run_job(self, instructions, request, timeout=helper_link.JOB_TIMEOUT):
        """One model call on a paired Raz. Raises helper_link.NoHelper when none can do it: use this PC instead."""
        loop = self._loop
        if loop is None or not loop.is_running() or not self.helpers.ready():
            raise helper_link.NoHelper("no Raz is connected")
        working = self.helpers.run(instructions, request)
        try:
            future = asyncio.run_coroutine_threadsafe(working, loop)
        except RuntimeError:
            working.close()
            raise helper_link.NoHelper("the companion link stopped") from None
        try:
            return future.result(timeout)
        except (concurrent.futures.TimeoutError, concurrent.futures.CancelledError):
            future.cancel()
            raise helper_link.NoHelper("Raz took too long") from None

    # -- messages the app pushes to every connected device
    def broadcast(self, kind, **fields):
        """Send one message to every paired device. Safe to call from any thread; returns at once."""
        loop = self._loop
        if loop is None or not loop.is_running() or not self._live:
            return False
        sending = self._broadcast(kind, fields)
        try:
            asyncio.run_coroutine_threadsafe(sending, loop)
        except RuntimeError:                        # the link stopped at this very moment
            sending.close()
            return False
        return True

    async def _broadcast(self, kind, fields):
        for send in list(self._live.values()):
            try:
                await send(kind, **fields)
            except Exception:
                pass

    def alert(self, text):
        """A reminder is due: the devices ring a bell and show the text."""
        text = " ".join(str(text or "").split())[:ALERT_CHARS]
        return self.broadcast("alert", text=text)

    def _safe_synth(self, text):
        try:
            return self.backend.synthesize(text)
        except Exception:
            return None


class AppBackend(Backend):
    """Connects the companion server to JazAI: `ask(text)` runs the normal chat and
    commands, `voice` is app.core.voice_client (hearing and speaking)."""

    def __init__(self, ask, name, voice, keep_memories=None):
        self._keep = keep_memories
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

    def keep_memories(self, items, device):
        return bool(self._keep and self._keep(items, device))
