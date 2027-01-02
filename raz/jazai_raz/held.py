"""What you told Raz while the PC was off, kept on the card until the PC has stored it. Only your own words, never answers."""
from __future__ import annotations

import json
import os
import threading
import time

from app.core import helper_link
from jazai_raz import config

KEEP = 500
_lock = threading.Lock()


def _file():
    return config.data_dir() / "held-memories.json"


def _read():
    try:
        items = json.loads(_file().read_text(encoding="utf-8"))
        return [i for i in items if isinstance(i, dict) and isinstance(i.get("text"), str)] if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def _write(items):
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(".tmp")
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        json.dump(items, file)
    os.replace(temporary, path)


def add(text):
    text = str(text or "").strip()[:helper_link.MAX_MEMORY_CHARS]
    if text:
        with _lock:
            _write((_read() + [{"text": text, "when": int(time.time())}])[-KEEP:])


def some():
    with _lock:
        return _read()[:helper_link.MAX_MEMORIES]


def count():
    with _lock:
        return len(_read())


def done(items):
    """These are in the PC's memory now."""
    with _lock:
        left = _read()
        for item in items:
            if item in left:
                left.remove(item)
        _write(left)


def clear():
    with _lock:
        _file().unlink(missing_ok=True)
