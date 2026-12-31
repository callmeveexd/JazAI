"""JazAI voice helper: speaks for JazAI and listens when you hold the talk button.

Runs as its own small program in its own Python 3.12/3.13 environment, because the
speech library does not support Python 3.14 yet. JazAI talks to it over localhost.

Everything stays on this computer:
  hearing:  faster-whisper (MIT), base.en
  speaking: Kokoro-82M through kokoro-onnx (code MIT, model Apache-2.0)

Safety rules:
  * Listens only on 127.0.0.1 and only answers requests that carry the secret
    token in %LOCALAPPDATA%\\JazAI\\config\\voice.token.
  * Requests from web pages (they carry an Origin header) or with an unexpected
    Host header are refused, so a website cannot make it speak or listen.
  * The microphone is only open between "start" and "stop", for at most 30 seconds.
  * Nothing is recorded to disk.
"""
import argparse
import base64
import binascii
import errno
import hashlib
import http.client
import json
import os
import re
import secrets
import socketserver
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 3910
MAX_RECORD_SECONDS = 30
MAX_BODY_BYTES = 16 * 1024
MAX_AUDIO_BODY_BYTES = 2_500_000    # 30 s of 16 kHz 16-bit sound as base64, for /transcribe
MAX_TEXT_CHARS = 4000
DEFAULT_VOICE = "bf_emma"
RECORD_RATE = 16000
PORT_IN_USE = 3     # exit code: another voice helper (or program) already has the port

# Stock Kokoro voices that speak English: (id, name, accent, gender). The first one is the default.
VOICES = (
    ("bf_emma", "Emma", "British", "woman"), ("bf_alice", "Alice", "British", "woman"),
    ("bf_isabella", "Isabella", "British", "woman"), ("bf_lily", "Lily", "British", "woman"),
    ("bm_daniel", "Daniel", "British", "man"), ("bm_fable", "Fable", "British", "man"),
    ("bm_george", "George", "British", "man"), ("bm_lewis", "Lewis", "British", "man"),
    ("af_alloy", "Alloy", "American", "woman"), ("af_aoede", "Aoede", "American", "woman"),
    ("af_bella", "Bella", "American", "woman"), ("af_heart", "Heart", "American", "woman"),
    ("af_jessica", "Jessica", "American", "woman"), ("af_kore", "Kore", "American", "woman"),
    ("af_nicole", "Nicole", "American", "woman"), ("af_nova", "Nova", "American", "woman"),
    ("af_river", "River", "American", "woman"), ("af_sarah", "Sarah", "American", "woman"),
    ("af_sky", "Sky", "American", "woman"), ("am_adam", "Adam", "American", "man"),
    ("am_echo", "Echo", "American", "man"), ("am_eric", "Eric", "American", "man"),
    ("am_fenrir", "Fenrir", "American", "man"), ("am_liam", "Liam", "American", "man"),
    ("am_michael", "Michael", "American", "man"), ("am_onyx", "Onyx", "American", "man"),
    ("am_puck", "Puck", "American", "man"), ("am_santa", "Santa", "American", "man"),
)
VOICE_IDS = frozenset(entry[0] for entry in VOICES)


def valid_voice(voice):
    return isinstance(voice, str) and voice in VOICE_IDS

MODEL_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
MODEL_FILES = {
    "kokoro-v1.0.onnx": ("beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a", 325505369),
    "voices-v1.0.bin": ("bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28214398),
}


# ---------------------------------------------------------------- sound conversion
def to_pcm16(samples):
    """Float samples (-1..1) to little-endian 16-bit sound bytes."""
    try:
        import numpy
        return (numpy.clip(numpy.asarray(samples, dtype="float32"), -1.0, 1.0) * 32767).astype("<i2").tobytes()
    except ImportError:
        import array
        out = array.array("h", (int(max(-1.0, min(1.0, float(s))) * 32767) for s in samples))
        if sys.byteorder == "big":
            out.byteswap()
        return out.tobytes()


def from_pcm16(data):
    """Little-endian 16-bit sound bytes to float samples (-1..1)."""
    data = bytes(data[: len(data) // 2 * 2])
    try:
        import numpy
        return numpy.frombuffer(data, dtype="<i2").astype("float32") / 32768.0
    except ImportError:
        import array
        out = array.array("h")
        out.frombytes(data)
        if sys.byteorder == "big":
            out.byteswap()
        return [s / 32768.0 for s in out]


# ---------------------------------------------------------------- paths and token
def local_dir():
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        home = Path.home()
        if sys.platform.startswith("win"):
            base = str(home / "AppData" / "Local")
        elif sys.platform == "darwin":
            base = str(home / "Library" / "Application Support")
        else:
            xdg = os.environ.get("XDG_DATA_HOME", "")
            base = xdg if xdg and os.path.isabs(xdg) else str(home / ".local" / "share")
    return Path(base) / "JazAI"


def token_file():
    return local_dir() / "config" / "voice.token"


def models_dir():
    return local_dir() / "voice" / "models"


def replace_file(source, target, tries=15):
    """Move a finished file into place. A virus scanner can hold it for a moment on Windows."""
    for left in range(tries - 1, -1, -1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.2)


def load_or_create_token(path=None):
    path = Path(path) if path else token_file()
    try:
        value = path.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{32,}", value):   # a file damaged by a power cut is made again
            return value
    except (OSError, ValueError):
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(32)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(value, encoding="utf-8")
    replace_file(temporary, path)
    return value


# ---------------------------------------------------------------- text helpers
def clean_for_speech(text):
    """Remove markdown that sounds wrong when read aloud."""
    text = text.encode("utf-8", "replace").decode("utf-8")   # half an emoji cannot be spoken
    text = re.sub(r"```.*?```", " (code omitted) ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"[*_#>|~]+", " ", text)
    text = re.sub(r"^\s*[-+]\s+", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text, limit=300):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks, current = [], ""
    for part in parts:
        if not part:
            continue
        while len(part) > limit:
            cut = part.rfind(",", 0, limit)
            if cut <= 40:
                cut = part.rfind(" ", 0, limit)   # no comma: at least do not cut a word in two
            cut = cut + 1 if cut > 40 else limit
            chunks.append(part[:cut].strip())
            part = part[cut:].strip()
        if current and len(current) + len(part) + 1 > limit:
            chunks.append(current)
            current = part
        else:
            current = (current + " " + part).strip()
    if current:
        chunks.append(current)
    return chunks


# ---------------------------------------------------------------- engine
class VoiceEngine:
    """Speaking and listening. The speech models and audio device are passed in
    so they can be replaced in tests."""

    def __init__(self, tts_factory, stt_factory, audio, voice=DEFAULT_VOICE):
        self._tts_factory = tts_factory
        self._stt_factory = stt_factory
        self.audio = audio
        self.voice = voice
        self._tts = None
        self._stt = None
        self._tts_lock = threading.Lock()      # separate, so speaking does not wait for the hearing model
        self._stt_lock = threading.Lock()
        self._record_lock = threading.Lock()
        self._stop = threading.Event()
        self._stop_count = 0
        self._speak_lock = threading.Lock()
        self.speaking = False
        self.recording = False
        self._record_timer = None
        self._recorded = None                  # sound kept when the time limit closed the microphone

    def _tts_engine(self):
        with self._tts_lock:
            if self._tts is None:
                self._tts = self._tts_factory()
            return self._tts

    def _stt_engine(self):
        with self._stt_lock:
            if self._stt is None:
                self._stt = self._stt_factory()
            return self._stt

    def warm_up(self):
        self._tts_engine()
        self._stt_engine()

    @staticmethod
    def _create(engine, chunk, voice):
        """Speech for one piece of text, or None when it has nothing to say (such as "---")."""
        try:
            return engine.create(chunk, voice)
        except ValueError:
            return None

    def speak(self, text, voice=None):
        asked = self._stop_count
        text = clean_for_speech(text)[:MAX_TEXT_CHARS]
        if not text:
            return 0
        voice = voice if valid_voice(voice) else self.voice
        spoken = 0
        with self._speak_lock:
            self._stop.clear()
            if asked != self._stop_count:      # stopped while it waited for its turn
                return 0
            self.speaking = True
            try:
                engine = self._tts_engine()
                for chunk in split_sentences(text):
                    if self._stop.is_set():
                        break
                    made = self._create(engine, chunk, voice)
                    if self._stop.is_set():
                        break
                    if made is None:
                        continue
                    samples, rate = made
                    self.audio.play(samples, rate, self._stop)
                    spoken += 1
            finally:
                self.speaking = False
        return spoken

    def synthesize(self, text):
        """Make speech without playing it (for the companion device). Returns (rate, 16-bit sound) or None."""
        text = clean_for_speech(text)[:MAX_TEXT_CHARS]
        if not text:
            return None
        parts, rate = [], 24000
        with self._speak_lock:
            engine = self._tts_engine()
            for chunk in split_sentences(text):
                made = self._create(engine, chunk, self.voice)
                if made is not None:
                    rate = made[1]
                    parts.append(to_pcm16(made[0]))
        return rate, b"".join(parts)

    def transcribe_pcm16(self, data):
        return self.transcribe(from_pcm16(data))

    def set_voice(self, voice):
        if not valid_voice(voice):
            raise ValueError("unknown voice")
        self.voice = voice

    def stop_speaking(self):
        self._stop_count += 1
        self._stop.set()
        self.audio.stop()

    def start_recording(self):
        with self._record_lock:
            if self.recording:
                raise RuntimeError("Already listening.")
            self.stop_speaking()
            self._recorded = None
            self.audio.start_recording(RECORD_RATE, MAX_RECORD_SECONDS)
            self.recording = True
            # "stop" never comes if JazAI was closed or crashed: do not leave the microphone open
            timer = threading.Timer(MAX_RECORD_SECONDS, lambda: self._time_is_up(timer))
            timer.daemon = True
            self._record_timer = timer
            timer.start()

    def _time_is_up(self, timer):
        with self._record_lock:
            if self.recording and self._record_timer is timer:
                self.recording = False
                self._recorded = self.audio.stop_recording()

    def stop_recording(self):
        with self._record_lock:
            if self.recording:
                self.recording = False
                self._record_timer.cancel()
                data = self.audio.stop_recording()
            else:
                data, self._recorded = self._recorded, None
        return self.transcribe(data)

    def transcribe(self, data):
        if data is None or len(data) < RECORD_RATE // 2:  # under half a second
            return ""
        segments, _info = self._stt_engine().transcribe(data)
        return " ".join(part.strip() for part in segments).strip()


# ---------------------------------------------------------------- real engines
def use_plain_espeak_path():
    """Let espeak find its data when the user name has letters outside plain English.

    espeak opens its files with the old Windows calls, which misread a path such as
    C:\\Users\\Jos\u00e9, and then it ends the whole program. A path relative to the current
    folder has no such letters in it.
    """
    try:
        from phonemizer.backend.espeak.api import EspeakAPI
        original = EspeakAPI._data_path_argument
    except (ImportError, AttributeError):   # another version: leave it alone
        return

    def data_path_argument(*args, **kwargs):
        path = original(*args, **kwargs)
        if path.isascii():
            return path
        folder, name = os.path.split(path.decode("utf-8"))
        if not name.isascii():
            return path
        os.chdir(folder)
        return name.encode("ascii")

    EspeakAPI._data_path_argument = staticmethod(data_path_argument)


class KokoroTTS:
    def __init__(self, folder):
        from kokoro_onnx import Kokoro
        use_plain_espeak_path()
        self._kokoro = Kokoro(str(folder / "kokoro-v1.0.onnx"), str(folder / "voices-v1.0.bin"))
        self._kokoro.create("Ready.", voice=DEFAULT_VOICE, lang="en-us")  # warm up

    def create(self, text, voice):
        return self._kokoro.create(text, voice=voice, lang="en-us")


class WhisperSTT:
    def __init__(self):
        from faster_whisper import WhisperModel
        threads = min(6, os.cpu_count() or 4)
        options = {"device": "cpu", "compute_type": "int8", "cpu_threads": threads}
        try:   # the copy on this computer, without asking the internet at every start
            self._model = WhisperModel("base.en", local_files_only=True, **options)
        except Exception:   # not downloaded yet, or only partly
            self._model = WhisperModel("base.en", **options)

    def transcribe(self, data):
        segments, info = self._model.transcribe(data, beam_size=1, language="en")
        return [s.text for s in segments], info


class SoundDeviceAudio:
    def __init__(self):
        import numpy
        import sounddevice
        self.np = numpy
        self.sd = sounddevice
        self._chunks = []
        self._stream = None
        self._frames = 0
        self._limit = 0
        self._lock = threading.Lock()
        self._play_lock = threading.Lock()     # held while a sound is playing
        self._open_lock = threading.Lock()
        self._open_streams = 0

    def _open(self, opener):
        """Open a sound stream. The list of devices is read once, when the helper starts, so after a
        headset was plugged in or out opening can fail: read the list again and try once more."""
        with self._open_lock:
            try:
                opened = opener()
            except Exception:
                if self._open_streams:         # reading the list again would cut off the other stream
                    raise
                try:
                    self.sd._terminate()
                except Exception:
                    pass
                self.sd._initialize()
                opened = opener()
            self._open_streams += 1
            return opened

    def _closed(self):
        with self._open_lock:
            self._open_streams -= 1

    def _still_playing(self):
        try:
            return self.sd.get_stream().active
        except Exception:
            return False

    def _silence(self):
        """Drop the sound that is still waiting; a normal stop plays it first."""
        try:
            self.sd.get_stream().abort()
        except Exception:
            pass

    def play(self, samples, rate, stop_event):
        # Only this thread closes the stream. Closing it from two threads locks up or crashes PortAudio.
        with self._play_lock:
            self._open(lambda: self.sd.play(samples, rate))
            try:
                stop_event.wait(timeout=len(samples) / rate + 0.3)
                deadline = time.monotonic() + 3      # an unplugged device may never report the end
                while not stop_event.is_set() and self._still_playing() and time.monotonic() < deadline:
                    stop_event.wait(0.05)
            finally:
                if stop_event.is_set():
                    self._silence()
                self.sd.stop()
                self._closed()

    def stop(self):
        """Wait until the sound is off. The caller has already set the stop event."""
        if self._play_lock.acquire(timeout=3):
            self._play_lock.release()

    def start_recording(self, rate, max_seconds):
        with self._lock:
            self._chunks = []
            self._frames = 0
        self._limit = int(rate * max_seconds)

        def callback(indata, frames, _time, _status):
            with self._lock:
                if self._frames < self._limit:
                    self._chunks.append(indata[:, 0].copy())
                    self._frames += frames

        def opener():
            stream = self.sd.InputStream(samplerate=rate, channels=1, dtype="float32", callback=callback)
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            return stream

        self._stream = self._open(opener)

    def stop_recording(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
                self._closed()
        with self._lock:
            chunks, self._chunks = self._chunks, []
        if not chunks:
            return self.np.zeros(0, dtype="float32")
        return self.np.concatenate(chunks)


class NoAudio:
    """Used when this computer's sound cannot be opened. The companion device still works."""

    def __init__(self, reason):
        self.reason = "Sound is not available on this computer: %s" % reason

    def play(self, samples, rate, stop_event):
        raise RuntimeError(self.reason)

    def stop(self):
        pass

    def start_recording(self, rate, max_seconds):
        raise RuntimeError(self.reason)

    def stop_recording(self):
        return None


def open_audio():
    try:
        return SoundDeviceAudio()
    except Exception as error:
        return NoAudio(error)


# ---------------------------------------------------------------- web server
def make_handler(engine, token, port):
    allowed_hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class Handler(BaseHTTPRequestHandler):
        server_version = "JazAIVoice"

        def log_message(self, *args):
            pass

        def _send(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self, needs_token=True):
            if self.headers.get("Host", "") not in allowed_hosts:
                self._send(403, {"error": "bad host"})
                return False
            if self.headers.get("Origin") is not None:
                self._send(403, {"error": "web pages are not allowed"})
                return False
            if needs_token and not secrets.compare_digest(
                    self.headers.get("X-JazAI-Token", "").encode("utf-8", "replace"), token.encode("utf-8")):
                self._send(401, {"error": "bad token"})
                return False
            return True

        def do_GET(self):
            if self.path == "/health":
                if self._allowed(needs_token=False):
                    self._send(200, {"ok": True})
            elif self.path == "/status":
                if self._allowed():
                    self._send(200, {"speaking": engine.speaking, "recording": engine.recording})
            elif self.path == "/voices":
                if self._allowed():
                    self._send(200, {"current": engine.voice, "voices": [
                        {"id": v[0], "name": v[1], "accent": v[2], "gender": v[3]} for v in VOICES]})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._allowed():
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            limit = MAX_AUDIO_BODY_BYTES if self.path == "/transcribe" else MAX_BODY_BYTES
            if length < 0 or length > limit:
                self._send(413, {"error": "body too large"})
                return
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                self._send(400, {"error": "bad json"})
                return
            try:
                if self.path == "/speak":
                    text = payload.get("text")
                    if not isinstance(text, str) or not text.strip():
                        self._send(400, {"error": "text is required"})
                        return
                    voice = payload.get("voice")
                    if voice is not None and not valid_voice(voice):
                        self._send(400, {"error": "unknown voice"})
                        return
                    threading.Thread(target=self._speak_safely, args=(text, voice), daemon=True).start()
                    self._send(200, {"started": True})
                elif self.path == "/transcribe":
                    try:
                        pcm = base64.b64decode(payload.get("pcm") or "", validate=True)
                    except (binascii.Error, ValueError, TypeError):
                        pcm = b""
                    if not pcm:
                        self._send(400, {"error": "pcm (base64 16-bit 16 kHz sound) is required"})
                        return
                    self._send(200, {"text": engine.transcribe_pcm16(pcm)})
                elif self.path == "/synthesize":
                    text = payload.get("text")
                    if not isinstance(text, str) or not text.strip():
                        self._send(400, {"error": "text is required"})
                        return
                    made = engine.synthesize(text)
                    if made is None:
                        self._send(200, {"rate": 24000, "pcm": ""})
                    else:
                        self._send(200, {"rate": made[0], "pcm": base64.b64encode(made[1]).decode("ascii")})
                elif self.path == "/voice":
                    voice = payload.get("voice")
                    if not valid_voice(voice):
                        self._send(400, {"error": "unknown voice"})
                        return
                    engine.set_voice(voice)
                    self._send(200, {"voice": voice})
                elif self.path == "/stop":
                    engine.stop_speaking()
                    self._send(200, {"stopped": True})
                elif self.path == "/record/start":
                    engine.start_recording()
                    self._send(200, {"listening": True})
                elif self.path == "/record/stop":
                    self._send(200, {"text": engine.stop_recording()})
                else:
                    self._send(404, {"error": "not found"})
            except RuntimeError as error:
                self._send(409, {"error": str(error)})
            except Exception as error:  # keep the helper alive
                self._send(500, {"error": "%s: %s" % (type(error).__name__, error)})

        @staticmethod
        def _speak_safely(text, voice=None):
            try:
                engine.speak(text, voice)
            except Exception as error:
                print("Could not speak:", error, file=sys.stderr)

    return Handler


class VoiceServer(ThreadingHTTPServer):
    # On Windows "reuse" lets two helpers share the port, and requests then reach either of them.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        # HTTPServer also looks up this computer's name, which can take many seconds and is not used
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def serve(engine, token, port=PORT):
    server = VoiceServer(("127.0.0.1", port), make_handler(engine, token, port))
    return server


# ---------------------------------------------------------------- setup and main
def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def use_system_certificates():
    """Check secure connections with the operating system instead of Python's own list.

    Python only sees root certificates that Windows has already stored, so on a new PC a
    download can fail with CERTIFICATE_VERIFY_FAILED. Checking stays fully on either way.
    """
    try:
        import truststore
        truststore.inject_into_ssl()
        return True
    except Exception:   # not installed or not supported: keep Python's normal checking
        return False


def download_file(url, part, size):
    """Download to `part`. Raises OSError when the connection drops or the disk is full."""
    got = 0
    try:
        with urllib.request.urlopen(url, timeout=60) as response, open(part, "wb") as out:
            while True:
                block = response.read(1 << 20)
                if not block:
                    break
                out.write(block)
                got += len(block)
    except http.client.HTTPException as error:
        raise OSError("the connection was lost (%s)" % type(error).__name__)
    if got < size:
        raise OSError("the connection was lost after %d of %d MB" % (got >> 20, size >> 20))


def download_models(folder, tries=3):
    folder.mkdir(parents=True, exist_ok=True)
    for name, (digest, size) in MODEL_FILES.items():
        target = folder / name
        if target.is_file() and sha256_file(target) == digest:
            continue
        print("Downloading %s ..." % name, flush=True)
        part = target.with_suffix(target.suffix + ".part")
        for left in range(tries - 1, -1, -1):
            try:
                download_file(MODEL_BASE + name, part, size)
                break
            except OSError as error:
                part.unlink(missing_ok=True)
                if not left or error.errno == errno.ENOSPC:
                    raise SystemExit("Could not download %s: %s" % (name, error))
                print("  %s. Trying again ..." % error, flush=True)
                time.sleep(2)
        if sha256_file(part) != digest:
            part.unlink(missing_ok=True)
            raise SystemExit("%s did not match its pinned checksum and was deleted." % name)
        replace_file(part, target)
    print("Speech models are ready.")


def exit_with_parent(pid):
    """End this helper when JazAI is gone, also when JazAI crashed and could not stop it."""
    def watch():
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel32.WaitForSingleObject.restype = wintypes.DWORD
            handle = kernel32.OpenProcess(0x00100000, False, pid)     # SYNCHRONIZE
            if not handle:
                if ctypes.get_last_error() != 87:     # 87: no such process. Otherwise it cannot be watched
                    return
            elif kernel32.WaitForSingleObject(handle, 0xFFFFFFFF) != 0:
                return
        else:
            while True:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                except OSError:
                    pass
                time.sleep(1)
        os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def main(argv=None):
    parser = argparse.ArgumentParser(description="JazAI voice helper")
    parser.add_argument("--setup", action="store_true", help="download the speech models and exit")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    parser.add_argument("--parent", type=int, help="end when this process ends")
    args = parser.parse_args(argv)

    use_system_certificates()
    folder = models_dir()
    if args.setup:
        download_models(folder)
        WhisperSTT()  # fetches the hearing model once
        print("Hearing model is ready.")
        return 0

    engine = VoiceEngine(lambda: KokoroTTS(folder), WhisperSTT, open_audio(),
                         args.voice if valid_voice(args.voice) else DEFAULT_VOICE)
    try:   # take the port first: a second helper must not replace the token or load the models
        server = serve(engine, "", args.port)
    except OSError as error:
        print("Could not use port %d: %s" % (args.port, error), file=sys.stderr)
        return PORT_IN_USE
    server.RequestHandlerClass = make_handler(engine, load_or_create_token(), args.port)
    if args.parent:
        exit_with_parent(args.parent)
    threading.Thread(target=engine.warm_up, daemon=True).start()
    print("JazAI voice helper listening on 127.0.0.1:%d" % args.port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
