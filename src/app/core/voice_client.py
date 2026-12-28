"""JazAI side of voice: talks to the voice helper running on this computer.

The helper (voice/jazai_voice_helper.py) runs in its own Python environment at
%LOCALAPPDATA%\\JazAI\\voice\\venv. Every request carries the secret token kept in
%LOCALAPPDATA%\\JazAI\\config\\voice.token. If voice is not set up, every call here
fails quietly and JazAI keeps working as a text assistant.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import requests

PORT = 3910
BASE = "http://127.0.0.1:%d" % PORT
_TIMEOUT = 5
DEFAULT_VOICE = "bf_emma"
MODEL_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
PORT_IN_USE = 3     # exit code of a helper that found another one on the port

# Same list as voice/jazai_voice_helper.py (a test keeps them equal). Stock Kokoro voices that speak English: (id, name, accent, gender). The first one is the default.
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


def voice_label(voice):
    for vid, name, accent, gender in VOICES:
        if vid == voice:
            return "%s - %s, %s%s" % (name, accent, gender, " (default)" if vid == DEFAULT_VOICE else "")
    return str(voice)


class VoiceError(Exception):
    pass


def local_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "JazAI"


def token_file() -> Path:
    return local_dir() / "config" / "voice.token"


def settings_file() -> Path:
    return local_dir() / "config" / "voice.json"


def voice_python() -> Path:
    return local_dir() / "voice" / "venv" / "Scripts" / "pythonw.exe"


def helper_script() -> Path:
    # <repo or install root>/src/app/core/voice_client.py -> <root>/voice/jazai_voice_helper.py
    return Path(__file__).resolve().parents[3] / "voice" / "jazai_voice_helper.py"


def load_settings() -> dict:
    try:
        data = json.loads(settings_file().read_text(encoding="utf-8-sig"))
        voice = data.get("voice")
        return {"speak_replies": bool(data.get("speak_replies", False)),
                "voice": voice if valid_voice(voice) else DEFAULT_VOICE}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"speak_replies": False, "voice": DEFAULT_VOICE}


def save_settings(settings: dict) -> None:
    """Saves the keys you pass and keeps the others (speak_replies, voice)."""
    merged = load_settings()
    if "speak_replies" in settings:
        merged["speak_replies"] = bool(settings["speak_replies"])
    if "voice" in settings:
        merged["voice"] = settings["voice"] if valid_voice(settings["voice"]) else DEFAULT_VOICE
    path = settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(merged, indent=4), encoding="utf-8")
    for left in range(4, -1, -1):
        try:
            temporary.replace(path)
            break
        except PermissionError:   # a virus scanner can hold the file for a moment
            if not left:
                raise
            time.sleep(0.05)


def installed() -> bool:
    return voice_python().is_file() and helper_script().is_file()


def models_ready() -> bool:
    """True when the speaking files were downloaded (setup can stop before that)."""
    folder = local_dir() / "voice" / "models"
    return all((folder / name).is_file() for name in MODEL_FILES)


def _headers() -> dict:
    try:
        token = token_file().read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        raise VoiceError("Voice has not been set up yet.")
    return {"X-JazAI-Token": token}


def _http(method: str, url: str, **options):
    """A request that never goes through the PC's proxy: the helper is on this computer, and the
    token and the sound must stay here."""
    with requests.Session() as session:
        session.trust_env = False
        return session.request(method, url, **options)


def _call(method: str, path: str, body: dict | None = None, timeout: float = _TIMEOUT, restart: bool = False) -> dict:
    """`restart`: if the helper is gone (it crashed, or belonged to a JazAI window that was closed), start it again."""
    # UTF-8, not \uXXXX: a long reply in another alphabet must stay under the helper's size limit
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8", "replace")
    while True:
        headers = dict(_headers(), **{"Content-Type": "application/json"})
        try:
            response = _http(method, BASE + path, data=data, headers=headers, timeout=timeout)
            break
        except requests.ConnectionError:
            if not (restart and _started and start_helper(_register)):
                raise VoiceError("The voice helper is not running.")
            restart = False
        except requests.RequestException:
            raise VoiceError("The voice helper is not running.")
    try:
        data = response.json()
    except ValueError:
        data = {}
    if not response.ok:
        raise VoiceError(data.get("error") or "Voice helper error %d" % response.status_code)
    return data


def available() -> bool:
    try:
        response = _http("GET", BASE + "/health", timeout=1.5)
        # another program could be using this port: never send it the token
        return response.ok and response.headers.get("Server", "").startswith("JazAIVoice")
    except requests.RequestException:
        return False


_start_lock = threading.Lock()
_started = False
_register = None


def start_helper(register=None, wait: float = 60.0) -> bool:
    """Start the helper if voice is installed and it is not already running.
    `register(process)` lets the app remember it so it can be stopped on exit."""
    global _started, _register
    with _start_lock:
        _register = register
        ok = _start_helper(register, wait)
        _started = _started or ok
        return ok


def _start_helper(register, wait) -> bool:
    if available():
        return True
    if not installed():
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        process = subprocess.Popen([str(voice_python()), str(helper_script()), "--parent", str(os.getpid()),
                                    "--voice", load_settings()["voice"]], creationflags=flags, cwd=str(local_dir()))
    except OSError:
        return False
    if register:
        register(process)
    started = time.monotonic()
    deadline = started + wait
    while time.monotonic() < deadline:
        ended = process.poll()
        if available():
            return True
        if ended == PORT_IN_USE:   # another window may be starting its helper at this moment
            deadline = min(deadline, started + 20)
        elif ended is not None:    # it failed to start: waiting longer does not help
            return False
        time.sleep(0.5)
    return False


def speak(text: str, voice: str | None = None) -> None:
    body = {"text": text[:4000]}
    if voice:
        body["voice"] = voice
    _call("POST", "/speak", body, restart=True)


def set_voice(voice: str) -> None:
    """Switch the running helper to another voice (also used for the companion device)."""
    _call("POST", "/voice", {"voice": voice})


def stop_speaking() -> None:
    _call("POST", "/stop", {})


def start_listening() -> None:
    # opening a Bluetooth microphone can take several seconds
    _call("POST", "/record/start", {}, timeout=15, restart=True)


def stop_listening() -> str:
    # transcription of up to 30 s of audio on CPU can take a few seconds
    return _call("POST", "/record/stop", {}, timeout=60).get("text", "")


def transcribe_pcm(pcm: bytes) -> str:
    """Speech to text for sound that came from elsewhere (16 kHz, 16-bit, mono)."""
    data = _call("POST", "/transcribe", {"pcm": base64.b64encode(pcm).decode("ascii")}, timeout=60)
    return data.get("text", "")


def synthesize(text: str):
    """Text to speech without playing it. Returns (sample_rate, 16-bit sound bytes) or None."""
    data = _call("POST", "/synthesize", {"text": text[:4000]}, timeout=120)
    if not data.get("pcm"):
        return None
    return int(data.get("rate", 24000)), base64.b64decode(data["pcm"])
