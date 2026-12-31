"""Raz's settings, in a file only its own user can read (it holds the key to the web page and the token for the PC)."""
from __future__ import annotations

import json
import os
import secrets
import threading
from pathlib import Path

_lock = threading.Lock()


def data_dir() -> Path:
    return Path(os.environ.get("JAZAI_RAZ_DATA") or Path.home() / ".local" / "share" / "jazai-raz")


def config_file() -> Path:
    return data_dir() / "raz.json"


def memory_gb(meminfo="/proc/meminfo") -> float:
    try:
        for line in Path(meminfo).read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / 1024 / 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


def default_model(gb=None) -> str:
    """A "4 GB" Pi shows about 3.7 GB and an "8 GB" one about 7.8."""
    gb = memory_gb() if gb is None else gb
    return "qwen3.5:2b" if gb >= 6 else "qwen3.5:0.8b"


def load() -> dict:
    out = {"web_port": 3930, "board_port": 3920, "model": default_model(), "pc_host": "", "pc_port": 3920, "pc_token": "", "web_key": ""}
    try:
        data = json.loads(config_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return out
    except (OSError, ValueError) as error:
        raise SystemExit("Cannot read %s (%s). Fix or remove it." % (config_file(), error))
    for key, value in out.items():
        if isinstance(data.get(key), type(value)):
            out[key] = data[key]
    return out


def save(settings: dict) -> None:
    with _lock:
        path = config_file()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_suffix(".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(settings, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)


def web_key(settings: dict) -> str:
    """Made once, on first use."""
    if not settings.get("web_key"):
        settings["web_key"] = secrets.token_urlsafe(12)
        save(settings)
    return settings["web_key"]
